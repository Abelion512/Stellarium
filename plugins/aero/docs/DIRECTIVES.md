# Aero directive limits (DIRECTIVES.md)

Single reference for every directive limit. The numeric values under "Contract
limits" are pinned to `docs/directive-contract.json` (`limits`) and the listing
caps to the host parser (`listing-embed.ts`, mirrored in
`tests/test_listing_contract.py`); `tests/test_directives_doc.py` fails when
this file drifts from either. Change a limit in code first, then regenerate or
edit this file in the same commit.

## Directive form

- One directive per paragraph: one blank line before and after. Never two
  directives on consecutive lines, never prose on the line right after one.
  The host (v0.23.2) renders a paragraph's directives only when the paragraph
  is text-only; its soft-break step merges single newlines, so directives one
  newline apart share a paragraph and NONE of them render.
- Keep each directive paragraph under the host's 4800-character segmentation
  cap, or no directive in it parses at all.
- Keep the whole brace body under the host parser's 2048-character cap.
- No double quotes, braces, newlines or literal pipes inside a value.

## Contract limits (ui kinds)

| Limit | Value |
|---|---|
| title | 80 characters |
| label / table cell | 60 characters |
| rows per directive | 8 |
| learning rows (compare, form) | 6 |
| submitted prompt | 240 characters |
| form field value | 160 characters |
| flow detail | one 1-180 character detail per node |
| choice note | 80 characters |
| chart number | nonnegative decimal, at most 9 integer and 4 fraction digits (max 999999999.9999); no exponents, percentages, expressions or formulas |
| interview groups | 4; options per group 6; option title 60; option description 180 |
| quiz questions | 5; options per question 4; question 160; option 80; explanation 180 |
| table columns | 5; rows 8; cell 60 characters |
| map places | 1-5, each `name;latitude;longitude;note`; name 40, note 60, |lat| <= 85, |lon| <= 180 |

- Kinds use 1-6 rows; choice and flow require at least 2.
- Choice `multiple` is exactly `true` or `false`; duplicate options are invalid.
- Map places never carry URLs; the renderer builds tile/embed URLs itself.
- Over-limit or malformed directives are rejected by the validator with an
  explicit error; fix and re-emit.

## visualcard / visualcards

`visualcard` is its own directive (not a `ui` kind), no `version` or `id`:
kind (`product` or `place`), title 90, summary 180, fact1 100, caveat 180,
source/image HTTPS URLs 600 each, alt 120. Optional fact2-fact4: 100 each.
Optional price 80 and pricenote 120 must appear together. Grounded source and
image HTTPS URLs are required; without them use `table` or text. `visualcards`
holds 1-5 peer cards by prefixing every attribute a_, b_, c_, d_, e_; total
directive attributes stay within 2000 characters. Never emit placeholder or
invented URLs in an answer.

## listing block (products)

One fenced `listing` block with a JSON array for two or more products
(host parser: `listing-embed.ts` in Abelion512/hermes-4gent):

- Up to 24 products per block.
- Each text value at most 400 characters; lists (facts/pros/catches) at most
  12 entries; images at most 40 https URLs; links at most 12 entries of
  `{"label","url"}` with https URLs.
- Allowed keys only: `kind`, `title`, `price`, `facts`, `pros`, `catches`,
  `note`, `images`, `links`. Every object needs `"kind":"product"` and `title`.
- `price` is a short headline, about 40 characters.

## Example directives

One valid example per kind (used by the runtime contract test):

::ui{version="1" id="ex-wizard-01" kind="wizard" title="Getting started" steps="Open the guide|Follow the steps|Check the result"}

::ui{version="1" id="ex-status-01" kind="status" title="Release gate" items="Hook:pass|Tests:blocked"}

::ui{version="1" id="ex-trace-01" kind="trace" title="Why this result" steps="Input received|Evidence checked|Decision made"}

::ui{version="1" id="ex-compare-01" kind="compare" title="Option comparison" left="Fast|Simple" right="Thorough|Detailed" pick="left"}

::ui{version="1" id="ex-form-01" kind="form" title="Your details" fields="Name|Notes" submit="Send"}

::ui{version="1" id="ex-choice-01" kind="choice" title="How should we explore this?" options="See the process|Try an example|Compare the data" multiple="true"}

::ui{version="1" id="ex-flow-01" kind="flow" title="How a card appears" nodes="Model|Validator|Renderer" details="Choose a supported representation|Reject malformed data|Show native controls"}

::ui{version="1" id="ex-interview-01" kind="interview" title="Review decision" groups="Merge authority|Trigger" g1_options="Verifier only::App reports status, owner merges|Owner approved::App merges only with explicit owner approval" g2_options="Webhook::Runs when the PR changes|Command::Runs only when asked" submit="Save decision"}

::ui{version="1" id="ex-quiz-01" kind="quiz" title="Check understanding" questions="Which stage validates the data?" q1_options="Model|Validator|Renderer" q1_answer="B" q1_explain="The validator rejects malformed data before anything renders."}

::ui{version="1" id="ex-chart-01" kind="chart" title="Illustrative quantities" labels="A|B|C" values="12|8|20" unit="units" source="Fictional teaching data"}

::ui{version="1" id="ex-table-01" kind="table" title="Illustrative items" columns="Name|Price|Source" rows="Item A;10;shop-a.example|Item B;20;shop-b.example"}

::ui{version="1" id="ex-map-01" kind="map" title="Illustrative places" places="Monas;-6.1754;106.8272;National monument|Kota Tua;-6.1352;106.8133;Historic district"}

The `shop-a.example` hosts above are documentation placeholders, never emitted
in an answer.
