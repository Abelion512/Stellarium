"""Staleness guard for docs/DIRECTIVES.md (the moved limit tables).

DIRECTIVES.md is the human-readable mirror of two machine sources:
`docs/directive-contract.json` (`limits`) for ui kinds and the host listing
caps mirrored in `tests/test_listing_contract.py`. This test fails when the
doc drifts from either, so a limit change must update code and doc together.

Run from the repo root:
    python3 -m unittest discover -s plugins/aero/tests -v
"""

import json
import re
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
CONTRACT = PLUGIN / "docs" / "directive-contract.json"
DIRECTIVES = PLUGIN / "docs" / "DIRECTIVES.md"

# Numeric limits in directive-contract.json that DIRECTIVES.md must state
# verbatim (as the plain number). Keys whose value is a cap the doc carries.
PINNED_LIMIT_KEYS = (
    "title_chars",
    "row_chars",
    "rows",
    "prompt_chars",
    "field_value_chars",
    "learning_rows",
    "flow_detail_chars",
    "choice_note_chars",
    "interview_groups",
    "interview_options",
    "interview_option_title_chars",
    "interview_option_desc_chars",
    "quiz_questions",
    "quiz_options",
    "quiz_question_chars",
    "quiz_option_chars",
    "quiz_explain_chars",
    "table_columns",
    "table_rows",
    "table_cell_chars",
    "map_places",
    "map_place_name_chars",
    "map_note_chars",
)

# Anchored regex per pinned key (template with {value}): the label words that
# precede the value in DIRECTIVES.md's "Contract limits" table, so a value
# appearing elsewhere in the doc cannot satisfy a missing/wrong limit here.
LIMIT_PATTERNS = {
    "title_chars": r"\| title \| {value} characters",
    "row_chars": r"label / table cell \| {value} characters",
    "rows": r"rows per directive \| {value}\b",
    "learning_rows": r"learning rows \(compare, form\) \| {value}\b",
    "prompt_chars": r"submitted prompt \| {value} characters",
    "field_value_chars": r"form field value \| {value} characters",
    "flow_detail_chars": r"flow detail \| one 1-{value} character",
    "choice_note_chars": r"choice note \| {value} characters",
    "interview_groups": r"interview groups \| {value};",
    "interview_options": r"options per group {value};",
    "interview_option_title_chars": r"option title {value};",
    "interview_option_desc_chars": r"option description {value} \|",
    "quiz_questions": r"quiz questions \| {value};",
    "quiz_options": r"options per question {value};",
    "quiz_question_chars": r"; question {value};",
    "quiz_option_chars": r"; option {value};",
    "quiz_explain_chars": r"explanation {value} \|",
    "table_columns": r"table columns \| {value};",
    "table_rows": r"rows {value}; cell",
    "table_cell_chars": r"(?m)cell {value} characters \|$",
    "map_places": r"map places \| 1-{value},",
    "map_place_name_chars": r"name {value}, note",
    "map_note_chars": r"note {value},",
}

# Host-side caps that live outside the contract JSON.
HOST_CAPS = ("2048", "4800")

# Listing caps mirrored from the host parser (listing-embed.ts); keep in sync
# with tests/test_listing_contract.py.
LISTING_CAPS = ("24", "400", "12", "40")


class DirectivesDocTests(unittest.TestCase):
    def setUp(self):
        self.doc = DIRECTIVES.read_text(encoding="utf-8")
        self.contract = json.loads(CONTRACT.read_text(encoding="utf-8"))

    def test_contract_limits_appear_in_the_doc(self):
        self.assertEqual(set(LIMIT_PATTERNS), set(PINNED_LIMIT_KEYS))
        limits = self.contract["limits"]
        for key in PINNED_LIMIT_KEYS:
            value = limits[key]
            with self.subTest(key=key, value=value):
                self.assertIsInstance(value, int)
                self.assertRegex(
                    self.doc,
                    LIMIT_PATTERNS[key].format(value=value),
                    f"{key}={value} missing from DIRECTIVES.md",
                )

    def test_host_and_listing_caps_appear_in_the_doc(self):
        for cap in HOST_CAPS + LISTING_CAPS:
            with self.subTest(cap=cap):
                self.assertRegex(self.doc, rf"\b{cap}\b")

    def test_skills_point_at_the_doc(self):
        for skill in ("aero", "aero-listing"):
            text = (PLUGIN / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
            with self.subTest(skill=skill):
                self.assertIn("docs/DIRECTIVES.md", text)

    def test_doc_has_one_valid_example_per_runtime_kind(self):
        # The runtime contract test (interaction.test.mjs) parses these examples
        # through the real validator; here we only require their presence so a
        # doc edit cannot silently drop one.
        for kind in self.contract["kinds"]:
            with self.subTest(kind=kind):
                line = next(
                    (s for s in self.doc.split("\n") if s.startswith("::ui{") and f'kind="{kind}"' in s),
                    None,
                )
                self.assertIsNotNone(line, kind)
                self.assertLessEqual(len(line) - 5, 2048)
                # No placeholder hostnames outside the documented example note.
                self.assertNotIn("example.com", line)


if __name__ == "__main__":
    unittest.main()
