---
name: aero-listing
description: Product and place listing cards in Aero.
version: 0.1.0
---

# Aero listing and visual cards

## When to Use
Two or more products: emit ONE fenced `listing` block with a JSON array, not `visualcards`. Needs a host build with the native listing renderer (hermes-4gent PR #9).

Counter-triggers: a single product or place -> aero `visualcard`/`visualcards` or table/text; missing native renderer or grounded image/source URLs -> table or text. If a previous list showed as raw JSON, use `table` or text.

## Steps
1. Use `read_file` on `plugins/aero/docs/DIRECTIVES.md` (limits) and the listing section of `plugins/aero/docs/USAGE.md` before emitting.
2. Use `skill_view('aero:aero')` for non-listing card kinds.
3. When changing plugin code or docs (not per answer), use `terminal` to run `python3 -m pytest plugins/aero/tests -q`.
4. Fill a field only with grounded data, as follows:

- Each object: `"kind":"product"` and `title`. Optional: `price`, `facts`, `pros`, `catches`, `note`, `images`, `links` (`{"label","url"}`). Fill a field only with grounded data. Never invent photos, prices, pros, links or placeholder URLs; take them from tool results or the user.
- `price` is a short headline (about 40 chars). Exact figure only if the cited source states it for that exact model; otherwise a truthful from-price or range with currency. Seller type, snapshot date, shipping/tax caveats and over-budget notes go in `note`.
- Keep every source as a `links` entry and in a closing source list. No `[1]` markers inside values. Do not repeat card details in prose: short conclusion plus sources.
- Places or a single product: `visualcard` / `visualcards` (see parser tests for limits). Need grounded image and source HTTPS URLs; without them use `table` or text. State uncertainty in the card. Image requests fire only when the user presses the card's image load button: image click opens the image/source viewer, title and body clicks open the detail dialog. Never use private, credentialed or tracking-bearing URLs.

Limits (counts, lengths, attribute caps) are enforced by the parser, see `plugins/aero/docs/DIRECTIVES.md`.

## Pitfalls
- Never invent photos, prices, pros, links or placeholder URLs.
- Do not repeat card details in prose: short conclusion plus sources only.
- No `[1]` markers inside values.
- Never use private, credentialed or tracking-bearing image URLs.
- If the host lacks the native renderer, do not show raw JSON; use `table` or text.

## Verification
- Confirm a valid JSON array, every object has `kind` and `title`, and every source sits in `links` plus the closing source list.
- Confirm no placeholder URLs appear in an emitted answer; placeholders belong only in the example below.
- After editing plugin code or docs, run the aero tests via `terminal`: `python3 -m pytest plugins/aero/tests -q`.

Example (placeholders, never emitted in an answer):

```listing
[{"kind":"product","title":"Example Headphone A","price":"Rp585.000","facts":["Over-ear, ANC","40 hour battery"],"pros":["Light"],"catches":["Single microphone"],"note":"Price checked on the cited page.","images":["https://images.example.org/a-1.jpg"],"links":[{"label":"Source","url":"https://shop.example.org/a"}]}]
```
