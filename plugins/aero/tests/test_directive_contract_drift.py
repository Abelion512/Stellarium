"""Contract-drift guard for the aero ui directive.

Three eval runs added a new card kind in aero-baseline.js but left
docs/directive-contract.json (and the twelve-kinds pin in test_directive_contract.py)
untouched, so the only failure they saw was a bare `assertEqual(set, expected)` with no
hint about what to do. This guard reports the drift by name and tells you the exact
files to update.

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

# A bare `kind === 'x'` branch. The lookbehind skips `typeof attrs.kind === 'string'`,
# which is a type check, not a card kind.
KIND_RE = re.compile(r"(?<![\w.])kind === '([a-z][a-z0-9_-]*)'")

FIX = (
    "Fix: add the kind to {contract} with an `attrs` list and a one-line "
    "`description`, and extend the expected set in "
    "plugins/aero/tests/test_directive_contract.py so the pin matches the code."
)


def implemented_kinds(source_text):
    return set(KIND_RE.findall(source_text))


def drift(source_text, contract):
    """Return (missing_from_contract, missing_from_source, incomplete_entries)."""
    implemented = implemented_kinds(source_text)
    documented = set(contract.get("kinds", {}))
    incomplete = [
        name
        for name, meta in contract.get("kinds", {}).items()
        if not isinstance(meta, dict)
        or not meta.get("attrs")
        or not str(meta.get("description", "")).strip()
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


if __name__ == "__main__":
    unittest.main()
