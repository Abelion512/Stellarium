"""Static contract tests for the producer side of the native `listing` block.

The Aero skill tells a model to emit ONE fenced `listing` block (a JSON array) for
two or more products. The Hermes host parses it in
apps/desktop/src/lib/listing-embed.ts (Abelion512/hermes-4gent PR 9). These tests
pin the skill's documented example and limits to that host contract. The caps
below are mirrored from the host source; change them here only when the host
changes. They prove the documentation is internally consistent and host-valid.
They do not prove a model will emit this block; no model is called.
"""

import json
import re
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills" / "aero-listing" / "SKILL.md"
DIRECTIVES = Path(__file__).resolve().parents[1] / "docs" / "DIRECTIVES.md"

# Mirrored from the host parser (listing-embed.ts).
MAX_LISTINGS = 24
MAX_TEXT = 400
MAX_LIST_ITEMS = 12
MAX_IMAGES = 40
ALLOWED_KEYS = {"kind", "title", "price", "facts", "pros", "catches", "note", "images", "links"}
LIST_KEYS = ("facts", "pros", "catches")


def listing_blocks(text):
    return re.findall(r"```listing\n(.*?)\n```", text, flags=re.S)


def problems(items):
    """Return contract violations for a parsed listing array (empty list = valid)."""
    out = []
    if not isinstance(items, list) or not items:
        return ["block must be a non-empty JSON array"]
    if len(items) > MAX_LISTINGS:
        out.append("more than %d products" % MAX_LISTINGS)
    for i, item in enumerate(items):
        where = "item %d" % i
        if not isinstance(item, dict):
            out.append(where + " is not an object")
            continue
        extra = set(item) - ALLOWED_KEYS
        if extra:
            out.append("%s has undocumented keys %s" % (where, sorted(extra)))
        if item.get("kind") != "product":
            out.append(where + ' needs "kind":"product"')
        if not isinstance(item.get("title"), str) or not item["title"].strip():
            out.append(where + " needs a title")
        for key in ("title", "price", "note"):
            value = item.get(key)
            if value is not None and (not isinstance(value, str) or len(value) > MAX_TEXT):
                out.append("%s.%s must be a string of at most %d chars" % (where, key, MAX_TEXT))
        for key in LIST_KEYS:
            value = item.get(key)
            if value is None:
                continue
            if not isinstance(value, list) or len(value) > MAX_LIST_ITEMS or any(
                not isinstance(v, str) or len(v) > MAX_TEXT for v in value
            ):
                out.append("%s.%s must be a list of at most %d short strings" % (where, key, MAX_LIST_ITEMS))
        images = item.get("images")
        if images is not None and (
            not isinstance(images, list)
            or len(images) > MAX_IMAGES
            or any(not isinstance(u, str) or not u.startswith("https://") for u in images)
        ):
            out.append(where + ".images must be https URLs")
        links = item.get("links")
        if links is not None:
            if not isinstance(links, list) or len(links) > MAX_LIST_ITEMS:
                out.append(where + ".links must be a short list")
            else:
                for link in links:
                    if not (
                        isinstance(link, dict)
                        and set(link) <= {"label", "url"}
                        and isinstance(link.get("label"), str)
                        and isinstance(link.get("url"), str)
                        and link["url"].startswith("https://")
                    ):
                        out.append(where + ' links need {"label","url"} with https url')
    return out


class ListingContractTests(unittest.TestCase):
    def setUp(self):
        self.text = SKILL.read_text(encoding="utf-8")

    def test_skill_has_exactly_one_listing_example_and_it_is_host_valid(self):
        blocks = listing_blocks(self.text)
        self.assertEqual(len(blocks), 1)
        items = json.loads(blocks[0])
        self.assertEqual(problems(items), [])
        self.assertTrue(all(item["kind"] == "product" for item in items))

    def test_skill_documents_the_host_limits(self):
        # Numeric limits live in DIRECTIVES.md; the slim skill points there.
        directives = DIRECTIVES.read_text(encoding="utf-8")
        self.assertIn("Up to %d products" % MAX_LISTINGS, directives)
        self.assertIn("at most %d characters" % MAX_TEXT, directives)

    def test_skill_routes_products_to_listing_and_places_to_visualcards(self):
        self.assertIn("Two or more products", self.text)
        self.assertIn("Places or a single product: `visualcard` / `visualcards`", self.text)

    def test_skill_forbids_invented_media_and_inline_markers(self):
        self.assertIn("Never invent photos, prices, pros, links or placeholder URLs", self.text)
        self.assertIn("No `[1]` markers inside values", self.text)

    def test_validator_rejects_malformed_payloads(self):
        good = {"kind": "product", "title": "A"}
        self.assertEqual(problems([good]), [])
        bad = [
            [],
            {"kind": "product"},
            [{"title": "A"}],
            [{"kind": "product", "title": ""}],
            [{**good, "price": "x" * (MAX_TEXT + 1)}],
            [{**good, "images": ["http://example.org/a.jpg"]}],
            [{**good, "links": [{"label": "S", "url": "javascript:alert(1)"}]}],
            [{**good, "facts": ["x"] * (MAX_LIST_ITEMS + 1)}],
            [{**good, "html": "<b>x</b>"}],
            [good] * (MAX_LISTINGS + 1),
        ]
        for payload in bad:
            self.assertTrue(problems(payload), payload if len(str(payload)) < 80 else "long payload")

    def test_validator_accepts_the_documented_maximums(self):
        item = {
            "kind": "product",
            "title": "t" * MAX_TEXT,
            "facts": ["f"] * MAX_LIST_ITEMS,
            "images": ["https://images.example.org/%d.jpg" % n for n in range(3)],
        }
        self.assertEqual(problems([item] * MAX_LISTINGS), [])


if __name__ == "__main__":
    unittest.main()
