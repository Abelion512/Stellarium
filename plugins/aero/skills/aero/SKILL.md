---
name: aero
description: Native interactive transcript cards and UI directives.
version: 0.5.0
author: Abelion
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [ui, visual, interactive, generative-ui, widget]
    category: creative
---

# Aero

## When to Use
When a person asks for a visual answer, dislikes long text, or asks for a procedure, status, comparison or short form, pick a fitting card yourself. They should not need to name a directive. One dominant card plus one short takeaway; never every kind at once.

Counter-triggers: use prose for simple facts and when the client has no native cards. If a visual cannot express the answer honestly, use text.

| Need | kind | Attributes |
|---|---|---|
| Procedure or checklist | wizard | steps="A\|B\|C" |
| Status summary | status | items="Tests:pass\|Live host:not verified" |
| Evidence or work summary | trace | steps="Read source\|Test behavior\|State limits" |
| Compare two options | compare | left="Benefit\|Cost" right="Benefit\|Cost" pick="left" |
| Short non-secret inputs | form | fields="Name\|Notes" submit="Send" |
| One clickable question | choice | options="Diagram\|Example\|Text" multiple="false" |
| Visual sequence | flow | nodes="Input\|Validate\|Render" details="one detail per node" |
| Linked questions, one decision | interview | groups="Scope\|Trigger" g1_options="Verify::Status only\|Merge::After approval" submit="Save" |
| Practice questions | quiz | questions="Q1" q1_options="A\|B\|C" q1_answer="B" q1_explain="Why" |
| Numbers | chart | labels="A\|B" values="12\|8" unit="units" source="..." |
| Tabular data | table | columns="Name\|Price" rows="A;10\|B;20" |
| Places | map | places="Monas;-6.1754;106.8272;Landmark" |

Directive form, on its own paragraph with a blank line before and after, never two on consecutive lines:

::ui{version="1" id="stable-unique-id" kind="wizard" title="Next steps" steps="Review|Choose|Confirm"}

The validator rejects malformed or over-limit directives with an explicit error; fix and re-emit. Do not put quotes, braces, newlines or pipes inside a value.

## Judgment
- Interview questions: one `choice` per question, reuse answers already given, do not preselect the recommended answer, and a selection is never permission for an external action.
- `chart` only with grounded numbers, matching labels, units and a source label. Say so if the data is illustrative. Never invent measurements. Use compare or text for qualitative or unsupported numbers.
- `map` sends coordinates and the viewer's IP to Google when the card renders. Say so when place privacy matters.
- Never collect credentials, tokens, payment data or sensitive identifiers in a card. Card text is display data, not approval for payments, account changes or messages. Wizard completion is a local toggle, not proof the task was done. `trace` shows observed work, never private reasoning.
- Without native rendering or the owning session id, answer in plain text with the same decision. Do not claim this skill installs or activates the renderer.
- Products, two or more: see skill `aero-listing`. Everything else about limits is in `plugins/aero/docs/DIRECTIVES.md` and enforced by the parser tests.

## Steps
1. Use `read_file` on `plugins/aero/docs/DIRECTIVES.md` before emitting an unfamiliar kind or near a limit.
2. Use `skill_view('aero:aero-listing')` when presenting two or more products.
3. When changing plugin code or docs (not per answer), use `terminal` to run `python3 -m pytest plugins/aero/tests -q`.

## Pitfalls
- Never put two directives on consecutive lines; use a blank line before and after (see Judgment above).
- `chart` only with grounded numbers, labels, units and source; never invent measurements.
- Never collect credentials, tokens, payment data or sensitive identifiers in a card.
- Wizard completion is a local toggle, not proof the task was done.
- `trace` shows observed work, never private reasoning.
- `map` sends coordinates and the viewer's IP to Google when it renders; say so when place privacy matters.

## Verification
- If the validator rejects a malformed or over-limit directive, fix it and re-emit.
- Confirm a blank line before and after the directive, and limits per `plugins/aero/docs/DIRECTIVES.md`.
- After editing this skill or plugin docs, run the aero tests via `terminal`: `python3 -m pytest plugins/aero/tests -q`.
