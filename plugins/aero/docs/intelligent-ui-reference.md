# Intelligent UI reference

Observed 2026-11-18 on desktop. This is research and contributor material, not implementation acceptance. Existing Aero and OpenUI experiments remain separate. This doc consolidates the observed comparison, the manual contributor procedure, and the record templates; it is not registered with the Hermes runtime and does not change runtime behaviour.

## Decision sequence

Imitate visual AND interaction behavior exactly, preserve the snapshot, prove stability in the full Hermes host, then modify only with approval. Favor simple and informative UI: few steps, clear controls, readable content and a visible return path, not feature count.

## Findings

| Family | Observed behavior | Scope and open gap |
| --- | --- | --- |
| ChatGPT Think products | Two peer columns with pale real-photo wells; title/price below; image opens image/source viewer. | Title click not tested. Model prices were not verified. |
| Gemini Hydrogen products | Generated a Canvas app with tall selectable cards, SVG board illustrations, detail and workload simulator. | Not real photos. More scrolling and navigation. Task-generated layout, not a native product standard. |
| ChatGPT places | Collage's map-looking image opens static image viewer. Separate inline map expands; pan moves roads/river/markers and reveals Search Here. Place opens place details; photo opens photo viewer. | Pannable map is distinct from static image. Dependency not approved under zero-billing constraint. |
| Gemini places | Existing natural Map Area/transit conversation has cards linked to place/map panel; pan works. | Two new Pi Store prompts gave prose only. Original model provenance unknown; current composer cannot establish historical mode. Photo enlargement not proven. |
| Charts, both | Synthetic Jan120, Feb95, Mar140, Apr110, May160, Jun130 kWh. Clicking Jan shows120kWh tooltip. | Gemini export not observed. ChatGPT also produced separate PNG with Expand, zoom, download, full-view and close controls; expand/close tested, download not tested. |
| DNS, both | Clickable steps, next/previous, quiz, wrong-red/right-green explanations and final score reached. | Gemini six stages/three questions/restart; ChatGPT eight stages/five questions/review. Content is generated per request, not a permanent native component. |
| ChatGPT video | Inline YouTube thumbnail/player; Play progressed from loading to title frame to board close-up. | Actual playback proven for one video, not arbitrary providers. |
| Gemini video | Initial prompt and followup returned text links rather than inline player. | Those runs only. Not a global capability claim. |

Provisional fit: ChatGPT native product/photo/video/PNG-viewer patterns are the simpler reference; Gemini's shorter DNS diagram is useful learning-flow evidence. This does not approve combining them into a new design. No Hermes code changed during this comparison.

## Provider feasibility and money

Current project constraint: net Rp0, no PAYG and no billing activation. No new billing, keys, accounts or paid calls were activated. A free quota with an overage rate is not zero-cost proof: Maps Embed API usage is no-charge/unlimited but documented setup requires billing and an API key; Maps JavaScript has billing and PAYG, and free monthly quotas do not meet a no-overage condition. Consumer Google Maps Share/Embed is separate and not verified as a dynamic-card implementation. OSM standard tiles are best effort with attribution/cache/referrer requirements and restrictions on prefetch/bulk/headless tile loading; no silent substitution is approved.

- https://developers.google.com/maps/documentation/embed/quickstart
- https://developers.google.com/maps/documentation/javascript/usage-and-billing
- https://developers.google.com/maps/billing-and-pricing/pricing
- https://support.google.com/maps/answer/7101463
- https://operations.osmfoundation.org/policies/tiles/

Prices/policies can change. Recheck final dependency conditions before implementation. Screenshots and private reference chats are intentionally not in this contributor package.

## Procedure

Read the repository contribution rules and the relevant plugin's README, USAGE and skills before changing code; use the repo PR template and test/label rules. Start from an approved reference family, not a new hybrid. Preserve Aero and existing experimental snapshots. Never change another PR's scope, merge, deploy, enable billing or add accounts as part of a visual patch.

1. Record the prompt, exact selected model/mode, viewport, initial state, reference date and public source. Use a sanitized screenshot; keep private conversation links outside the repo.
2. Click the reference. Record where image, title, map, Expand, close, next and back each lead. A screenshot alone cannot prove an interaction. Distinguish fixed native UI from a one-off generated app.
3. Write a small acceptance contract before implementation: same visual grouping, action targets, state changes and return path. List every unverified action. Do not fill gaps with an invented detail panel.
4. Preserve the imitation snapshot before modification. Label adaptations separately, and request approval before changing a reference behavior.
5. Run unit/component tests, then build and exercise the real Hermes host. New unseen requests must traverse the selected real model and renderer, not only fixtures or a mocked composer. Do not silently change provider/model if a quota blocks the run.
6. Test 320/390/1280 widths, dark/light as supported, keyboard/focus, empty/error/loading, owner/session change and interrupted/duplicate submission. Assert network destinations, hostile markup/URLs, action ownership and failure visibility.
7. Convert each failure into a sanitized incident (below) with evidence, a proven cause or explicitly marked hypothesis, a narrow fix and a regression test. Review the exact final commit's required jobs, including absent jobs; green returned jobs alone do not prove full coverage.
8. Prepare the PR with baseline/head, changed behavior, before/after screenshots, reproducible commands, positive/negative results, unverified cases, costs, rollback and limitations. Human owner retains merge/deploy decisions.

## Initial sanitized regressions to protect

1. **Static image mistaken for map.** Cause established by clicking: an image opens image viewer. Fix in specification: separately identify the native map surface. Regression: drag must shift geographic geometry and markers together, not only move an image.
2. **Photo click replaced by custom detail.** Mismatch identified against reference: image target opens photo viewer, not unified detail. Required correction: preserve photo target and test it separately from title/place target. Implementation repair remains pending.
3. **Generated illustration mistaken for product photo.** SVG board drawing is not a real product photo. Regression: media provenance/type must match the request; label illustration or report photo unavailable.
4. **Spinner mistaken for successful playback.** Wait for changing frames after Play. Regression: player visible, play action, elapsed/frame progress, pause/error handling. One reference playback passed; Hermes player behavior remains untested.
5. **One quota notice generalized to all capabilities.** A chat-specific file/image restriction coexisted with a text-only video request accepted in another chat. Report exact blocked capability; never upgrade/switch accounts to avoid a limit.
6. **Free quota mistaken for zero-bill dependency.** Read billing prerequisites and overage conditions. Regression: no API-key/billing setup when net-zero cost cannot be guaranteed within the approved scope.

Record observations before explanations. A missing widget does not prove a platform cannot render it; a passing fixture does not prove full-host behavior. Never convert a hypothesis or incomplete check into a completed result.

## Templates

### Reference case: `<ID and family>`

- Date/time/timezone; product, selected model/mode and viewport
- Public source / private evidence locator kept outside repository
- Prompt, sanitized and exact enough to reproduce; data/source provenance
- Initial state and cost/quota constraints

| Action | Expected destination/state | Observed result | Evidence | Verified/unknown |
| --- | --- | --- | --- | --- |
| Click image | | | | |
| Click title | | | | |
| Expand / close | | | | |
| Next / back | | | | |

Native fixed UI or task-generated layout; visual grouping and controls to preserve; explicit non-goals and untested paths.

### Incident: `<ID>`

- Reference case and exact tested commit; sanitized prompt/context; user-visible failure
- Reproduction: initial state → action → actual result; expected behavior and source evidence
- Screenshot/video/log excerpt, sanitized; impact and affected layer
- Cause: proven / hypothesis / unknown; evidence for cause; alternative explanations
- Narrow fix and changes deliberately excluded; regression test: fails before, passes after
- Positive, negative and return-path evidence; remaining gap and next owner decision

Privacy check: no secrets, personal/account identifiers, private chat URLs or raw internal logs.

### Patch plan: `<title>`

- Contract: reference case(s), approved visual/interaction baseline, current mismatch, allowed change and explicit exclusions, cost/provider conditions and evidence.
- Preservation: baseline commit/hash and snapshot location; old Aero/other experiments unchanged; imitation vs adaptation clearly separated.
- Work: files and host boundaries touched; schema/protocol/security implications; unit/component, full host and unseen real-model test plan; 320/390/1280, keyboard, session-owner and error paths; rollback.
- Before PR: exact final head and required-job coverage; before/after evidence, sanitized; documentation updated under existing project rules; remaining unknowns. Merge/deploy/billing not included unless separately approved.

### Verification: `<baseline> → <exact head>`

Environment, command versions, selected model, viewport and timestamp:

| Required job / scenario | Command or action | Layer | Baseline | Head | Evidence | Result |
| --- | --- | --- | --- | --- | --- | --- |
| Unit/component | | | | | | unknown |
| Full Hermes build | | | | | | unknown |
| Full Hermes UI | | | | | | unknown |
| New unseen real-model prompts | | | | | | unknown |
| 320/390/1280 and keyboard | | | | | | unknown |
| Hostile content / URLs / network | | | | | | unknown |
| Wrong owner / duplicate / interrupted submit | | | | | | unknown |
| Empty / loading / error / retry / back | | | | | | unknown |
| Required CI jobs including missing jobs | | | | | | unknown |

Tests not run and reason; known failures and severity; reference visual/interaction differences; cost and external-service effects; conclusion scoped to tested layers, not a deployment claim.

## Reporting and acceptance

Claims must say which layer passed: component, simulated integration, full host, real model or deployed. A local test is not a live deployment. Never commit private chat exports, account identifiers, credentials, internal logs or personal information. Product events can inform improvements after sanitization; raw logs are not automatically contribution material.

## Acceptance is still pending

This package does not assert the full Hermes implementation, fresh model requests, production safety or CI at any current PR head passed. Preserve and name those gaps until tested. No new PR, remote push, merge, deployment or dependency activation is included in this documentation package.
