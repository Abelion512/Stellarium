"""Contract-drift guard for the aero ui directive.

Three eval runs added a new card kind in aero-baseline.js but left
docs/directive-contract.json (and the twelve-kinds pin in test_directive_contract.py)
untouched, so the only failure they saw was a bare `assertEqual(set, expected)` with no
hint about what to do. This guard reports the drift by name and tells you the exact
files to update.

Kinds are read from real renderer dispatch, not from raw source text: the file is
tokenised so a `kind === 'x'` left behind in a comment or inside a string literal does
not count as implemented, and both quote styles count.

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

# Comments are dropped; string literals are kept whole so text inside them cannot look
# like a comparison; identifiers and the strict-equality operator are the only other
# tokens that matter.
TOKEN_RE = re.compile(
    r"""
      (?P<comment>//[^\n]*|/\*.*?\*/)
    | (?P<string>'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`)
    | (?P<ident>[A-Za-z_$][\w$]*)
    | (?P<op>===|==|!==|!=)
    | (?P<other>.)
    """,
    re.VERBOSE | re.DOTALL,
)

FIX = (
    "Fix: add the kind to {contract} with an `attrs` list and a one-line "
    "`description`, and extend the expected set in "
    "plugins/aero/tests/test_directive_contract.py so the pin matches the code."
)


def _tokens(source_text):
    return [
        (m.lastgroup, m.group())
        for m in TOKEN_RE.finditer(source_text)
        if m.lastgroup != "comment" and not m.group().isspace()
    ]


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
            name = tokens[i + 2][1][1:-1]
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
