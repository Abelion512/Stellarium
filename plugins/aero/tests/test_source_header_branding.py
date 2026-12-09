"""Branding guard for the aero desktop source header.

The plugin was developed as `abelion-intelligence-ui` and renamed to `aero`
mid-review in PR #30, which left the pre-rename wording in the header comment
of `desktop/src/aero-baseline.js`. PR #75 fixed the wording to
"aero - Intelligent UI: native transcript cards ..." (product name kept per
owner). This test fails if the legacy wording returns or the product name is
dropped, so a header edit must update code and test together.

Run from the repo root:
    python3 -m unittest discover -s plugins/aero/tests -v
"""

import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
SOURCE = PLUGIN / "desktop" / "src" / "aero-baseline.js"

LEGACY_WORDING = "Intelligence UI"
APPROVED_HEADER = "Intelligent UI: native transcript cards"


class SourceHeaderBrandingTest(unittest.TestCase):
    def test_legacy_wording_absent(self):
        self.assertNotIn(LEGACY_WORDING, SOURCE.read_text(encoding="utf-8"))

    def test_approved_header_present(self):
        self.assertIn(APPROVED_HEADER, SOURCE.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
