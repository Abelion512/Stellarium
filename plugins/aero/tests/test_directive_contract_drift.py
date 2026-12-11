"""Contract-drift guard for the aero ui directive.

Three eval runs added a new card kind in aero-baseline.js but left
docs/directive-contract.json (and the twelve-kinds pin in test_directive_contract.py)
untouched, so the only failure they saw was a bare `assertEqual(set, expected)` with no
hint about what to do. This guard reports the drift by name and tells you the exact
files to update.

Kinds are read from executable code, not raw text: comments are dropped, plain string
literals are single tokens, and a template-literal `${...}` expression is scanned as
code because it runs. Both quote styles count.

Run: python -m unittest plugins.aero.tests.test_directive_contract_drift -v
"""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PLUGIN = ROOT / "plugins" / "aero"
CONTRACT = PLUGIN / "docs" / "directive-contract.json"
SOURCE = PLUGIN / "desktop" / "src" / "aero-baseline.js"

KIND_NAME_RE = re.compile(r"[a-z][a-z0-9_-]*")

FIX = (
    "Fix: add the kind to {contract} with an `attrs` list and a one-line "
    "`description`, and extend the expected set in "
    "plugins/aero/tests/test_directive_contract.py so the pin matches the code."
)


def _quoted(source, start, quote):
    """Read a '...' or "..." literal; return its value and the index after it."""
    index = start + 1
    buf = []
    while index < len(source) and source[index] != quote:
        if source[index] == "\\" and index + 1 < len(source):
            buf.append(source[index + 1])
            index += 2
            continue
        buf.append(source[index])
        index += 1
    return "".join(buf), index + 1


def _skip_comment(source, index):
    if source.startswith("//", index):
        newline = source.find("\n", index)
        return len(source) if newline < 0 else newline + 1
    end = source.find("*/", index + 2)
    return len(source) if end < 0 else end + 2


def _skip_template(source, index):
    """Index just past the backtick that closes the template starting at index."""
    index += 1
    while index < len(source):
        char = source[index]
        if char == "\\":
            index += 2
            continue
        if char == "`":
            return index + 1
        if source.startswith("${", index):
            index = _skip_interpolation(source, index + 2)
            continue
        index += 1
    return len(source)


def _skip_interpolation(source, index):
    """Index just past the `}` closing an interpolation whose body starts at index.

    Braces inside strings, comments and nested templates are skipped, so
    `${kind === 'x' ? 'a{b}' : 'c'}` still closes at its own brace.
    """
    depth = 0
    while index < len(source):
        char = source[index]
        if char == "/" and source.startswith(("//", "/*"), index):
            index = _skip_comment(source, index)
            continue
        if char in "'\"":
            _, index = _quoted(source, index, char)
            continue
        if char == "`":
            index = _skip_template(source, index)
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            if depth == 0:
                return index + 1
            depth -= 1
        index += 1
    return len(source)


def _template(source, start, tokens):
    """Read a `...` template; literal chunks are strings, ${...} bodies are code."""
    index = start + 1
    buf = []
    while index < len(source):
        char = source[index]
        if char == "\\" and index + 1 < len(source):
            buf.append(source[index + 1])
            index += 2
            continue
        if char == "`":
            tokens.append(("string", "".join(buf)))
            return index + 1
        if source.startswith("${", index):
            tokens.append(("string", "".join(buf)))
            buf = []
            end = _skip_interpolation(source, index + 2)
            tokens.extend(_tokens(source[index + 2 : end - 1]))
            index = end
            continue
        buf.append(char)
        index += 1
    tokens.append(("string", "".join(buf)))
    return len(source)


def _tokens(source):
    tokens = []
    index = 0
    while index < len(source):
        char = source[index]
        if char == "/" and source.startswith("//", index):
            newline = source.find("\n", index)
            index = len(source) if newline < 0 else newline + 1
            continue
        if char == "/" and source.startswith("/*", index):
            end = source.find("*/", index + 2)
            index = len(source) if end < 0 else end + 2
            continue
        if char in "'\"":
            value, index = _quoted(source, index, char)
            tokens.append(("string", value))
            continue
        if char == "`":
            index = _template(source, index, tokens)
            continue
        if char.isalpha() or char in "_$":
            end = index
            while end < len(source) and (source[end].isalnum() or source[end] in "_$"):
                end += 1
            tokens.append(("ident", source[index:end]))
            index = end
            continue
        if source.startswith("===", index):
            tokens.append(("op", "==="))
            index += 3
            continue
        if not char.isspace():
            tokens.append(("other", char))
        index += 1
    return tokens


def implemented_kinds(source_text):
    tokens = _tokens(source_text)
    kinds = set()
    for i, (kind, value) in enumerate(tokens):
        if kind != "ident" or value != "kind":
            continue
        # `attrs.kind === 'string'` is a property access and `typeof kind === 'string'`
        # is a type check; neither is a card kind branch.
        if i and tokens[i - 1] == ("other", "."):
            continue
        if i and tokens[i - 1] == ("ident", "typeof"):
            continue
        if (
            i + 2 < len(tokens)
            and tokens[i + 1] == ("op", "===")
            and tokens[i + 2][0] == "string"
        ):
            name = tokens[i + 2][1]
            if KIND_NAME_RE.fullmatch(name):
                kinds.add(name)
    return kinds


def _entry_is_incomplete(meta):
    if not isinstance(meta, dict):
        return True
    attrs = meta.get("attrs")
    if not isinstance(attrs, list) or not attrs:
        return True
    if not all(isinstance(attr, str) and attr.strip() for attr in attrs):
        return True
    description = meta.get("description")
    return not (
        isinstance(description, str) and description.strip() and "\n" not in description
    )


def drift(source_text, contract):
    """Return (missing_from_contract, missing_from_source, incomplete_entries)."""
    implemented = implemented_kinds(source_text)
    documented = set(contract.get("kinds", {}))
    incomplete = [
        name
        for name, meta in contract.get("kinds", {}).items()
        if _entry_is_incomplete(meta)
    ]
    return implemented - documented, documented - implemented, sorted(incomplete)


class DirectiveContractDriftTests(unittest.TestCase):
    def setUp(self):
        self.contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        self.source = SOURCE.read_text(encoding="utf-8")

    def test_every_implemented_kind_is_documented(self):
        missing, _, _ = drift(self.source, self.contract)
        self.assertFalse(
            missing,
            "Implemented in aero-baseline.js but missing from the directive contract: "
            + ", ".join(sorted(missing))
            + ". "
            + FIX.format(contract="plugins/aero/docs/directive-contract.json"),
        )

    def test_every_documented_kind_is_implemented(self):
        _, orphan, _ = drift(self.source, self.contract)
        self.assertFalse(
            orphan,
            "Listed in the directive contract but not implemented in aero-baseline.js: "
            + ", ".join(sorted(orphan))
            + ". Either implement it or remove it from "
            "plugins/aero/docs/directive-contract.json.",
        )

    def test_documented_kinds_are_complete(self):
        _, _, incomplete = drift(self.source, self.contract)
        self.assertFalse(
            incomplete,
            "Contract entries with no attrs or no description: "
            + ", ".join(incomplete)
            + ". "
            + FIX.format(contract="plugins/aero/docs/directive-contract.json"),
        )


class DirectiveContractDriftGuardTests(unittest.TestCase):
    """The guard itself: it has to bite on each drift shape."""

    def test_detects_kind_added_to_code_only(self):
        source = "if (kind === 'table') {} else if (kind === 'timeline') {}"
        contract = {"kinds": {"table": {"attrs": ["rows"], "description": "rows"}}}
        missing, orphan, incomplete = drift(source, contract)
        self.assertEqual(missing, {"timeline"})
        self.assertEqual(orphan, set())
        self.assertEqual(incomplete, [])

    def test_detects_kind_left_in_contract(self):
        source = "if (kind === 'table') {}"
        contract = {
            "kinds": {
                "table": {"attrs": ["rows"], "description": "rows"},
                "map": {"attrs": ["places"], "description": "places"},
            }
        }
        missing, orphan, _ = drift(source, contract)
        self.assertEqual(missing, set())
        self.assertEqual(orphan, {"map"})

    def test_detects_incomplete_contract_entry(self):
        source = "if (kind === 'timeline') {}"
        contract = {"kinds": {"timeline": {"attrs": [], "description": "  "}}}
        _, _, incomplete = drift(source, contract)
        self.assertEqual(incomplete, ["timeline"])

    def test_consistent_tree_has_no_drift(self):
        source = "if (kind === 'timeline') {}"
        contract = {"kinds": {"timeline": {"attrs": ["events"], "description": "ordered"}}}
        self.assertEqual(drift(source, contract), (set(), set(), []))

    def test_double_quoted_kind_counts_as_implemented(self):
        source = 'if (kind === "timeline") {}'
        missing, _, _ = drift(source, {"kinds": {}})
        self.assertEqual(missing, {"timeline"})

    def test_kind_only_in_a_comment_is_not_implemented(self):
        source = "// if (kind === 'timeline') {}\nif (kind === 'table') {}"
        contract = {"kinds": {"table": {"attrs": ["rows"], "description": "rows"}}}
        missing, orphan, _ = drift(source, contract)
        self.assertEqual(missing, set())
        self.assertEqual(orphan, set())

    def test_kind_only_in_a_string_is_not_implemented(self):
        source = "const example = \"kind === 'timeline'\";\nif (kind === 'table') {}"
        missing, _, _ = drift(source, {"kinds": {}})
        self.assertEqual(missing, {"table"})

    def test_kind_in_template_interpolation_is_implemented(self):
        source = "const label = `${kind === 'timeline' ? 'garis waktu' : 'kartu'}`"
        missing, _, _ = drift(source, {"kinds": {}})
        self.assertEqual(missing, {"timeline"})

    def test_kind_in_template_text_is_not_implemented(self):
        source = "const example = `kind === 'timeline'`;\nif (kind === 'table') {}"
        missing, _, _ = drift(source, {"kinds": {}})
        self.assertEqual(missing, {"table"})

    def test_interpolation_with_a_brace_in_a_string_still_finds_the_kind(self):
        source = "const s = `${kind === 'table' ? 'a{b}' : 'c'} ${kind === 'timeline' ? 1 : 2}`"
        missing, _, _ = drift(source, {"kinds": {}})
        self.assertEqual(missing, {"table", "timeline"})

    def test_property_access_and_typeof_checks_are_not_kinds(self):
        source = (
            "if (typeof kind === 'string') {}\n"
            "if (attrs.kind === 'string') {}\n"
        )
        self.assertEqual(implemented_kinds(source), set())

    def test_malformed_attrs_and_multiline_description_are_incomplete(self):
        source = "if (kind === 'table') {}"
        contract = {
            "kinds": {
                "table": {"attrs": "rows", "description": "rows"},
                "chart": {"attrs": ["labels"], "description": "line one\nline two"},
                "map": {"attrs": [""], "description": "places"},
            }
        }
        _, _, incomplete = drift(source, contract)
        self.assertEqual(incomplete, ["chart", "map", "table"])


if __name__ == "__main__":
    unittest.main()
