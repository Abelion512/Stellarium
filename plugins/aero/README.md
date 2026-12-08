# Aero

Twelve native visual and interactive `ui` kinds plus bounded product/place photo cards in the Hermes Desktop/WebApp transcript. The
bundled Aero skill teaches the assistant to choose a card from ordinary requests;
the user does not need to type directive syntax. No iframe except the map card's keyless Google Maps embed, which is its default view (one per place, with an interactive OSM fallback behind the "Peta statis" button). The original `ui` path needs no core patch; the photo verification harness used a separate focus-retry core delta, so unpatched-host focus compatibility is not claimed.

## Install, without changing a running profile automatically

Aero has two halves. Install the plugin package with the host's normal plugin
management so `skills/aero/SKILL.md` is discoverable. The existing repository
updater syncs every plugin listed in `hermes.json`, Aero included; the desktop
renderer link below is a separate step the updater does not perform. For the native renderer,
link this package's `desktop/` directory into the intended profile's
`desktop-plugins/aero` directory, then reload that host. For a default profile,
from this package directory:

Prerequisite for the native path: Aero's `desktop/` folder must be installed in
the host's desktop-plugins directory, and the host must provide
`TranscriptDirectiveProps.sessionId` and `host.composer.submit(sessionId, text)`.
Serving the file alone does not prove registration.

```sh
mkdir -p "$HOME/.hermes/desktop-plugins"
ln -s "$PWD/desktop" "$HOME/.hermes/desktop-plugins/aero"
```

Do not overwrite an existing link. For a non-default profile, use that profile's
home rather than assuming `~/.hermes`. Confirm Aero is enabled and the skill is
loaded in a new session, then confirm a directive renders as a card. A 200 file
response alone is not proof. This PR does not install or activate a user's host.

Supported SDK contract: `TranscriptDirectiveProps.sessionId`, declared in the
parser fixture copied from core `9a85916c87d56c2ca00b02fad8918f93ef1816e9`
(see `fixtures/README.md`), and `host.composer.submit(sessionId, text): boolean`,
the host SDK bridge. The fixture does not cover the composer bridge; the test
harness fakes it, so composer-API drift is not caught by the fixture. Aero CI
does not check out that core. Missing owner refuses sends;
it never falls back to the focused chat. Older hosts can display cards but may
lack the safe action bridge. No claim of universal older-host compatibility.

## Directive catalog

Author a complete directive on one line outside code fences. The pinned parser
also supports inline/stacked directives; a separate line is our readable
convention, not a parser restriction.

| kind | attributes | result |
|---|---|---|
| wizard | title, steps="A\|B\|C" | numbered steps, local progress, Bantu/Sudah |
| status | title, items="Label:state\|..." | rows with a state dot |
| trace | title, steps="Read source\|Test behavior" | collapsible observed-work summary |
| compare | title, left="A\|B", right="C\|D", pick="left" | two columns |
| form | title, fields="Name\|Notes", submit="Send" | short non-secret inputs |
| choice | title, options="A\|B", multiple="true" | single/multi-choice, optional note, explicit submit |
| flow | title, nodes="A\|B", details="Why A\|Why B" | clickable visual sequence and local explanation |
| chart | title, labels="A\|B", values="12\|8", unit, source | proportional bars, focus and equivalent table |
| interview | title, groups, g1_options="A\|B", submit | 1-4 radio groups in one card, submit sends the picked answers |
| quiz | title, questions, q1_options, q1_answer, q1_explain | 1-5 single-answer questions, local scoring and explanations |
| table | title, columns="A\|B", rows="1;2\|3;4" | headered data table; scrolls horizontally when wider than the pane |
| map | title, places="Name;lat;lon\|..." | one keyless Google Maps embed per place, interactive OSM fallback |

```text
::ui{version="1" id="review-01" kind="wizard" title="Next steps" steps="Review evidence|Choose an option|Confirm"}
```

Use explicit unique ids. Only wizard completion labels persist, scoped by owning
chat and card id. No explicit id means no persistence. Form/choice values and flow/chart exploration stay in memory
and reset when owner/card attributes change. Missing/wrong version or kind has a
visible safe fallback. Streaming cards have no action controls.

Untrusted strings render as text, never HTML. Unknown attributes are ignored.
Titles cap at 80 characters, rows at 8 x 60, comparison rows and fields at 6,
field values at 160. The host parser caps the body at 2048. Full action messages
over 240 characters are refused visibly, never silently truncated. Composer
acceptance is not proof that a model completed the requested action. Local
wizard toggles are not proof that the underlying work happened. The original `ui` kinds have no direct
network access, secrets, arbitrary JS or general UI tree language. The separate photo directives load external HTTPS media as described below. Map card: the default view embeds one keyless Google Maps iframe per place, so place coordinates and the viewer IP go to Google when the card renders (the legacy `output=embed` endpoint is undocumented and may change); each place has a "Buka di Google Maps" link, and the "Peta statis" toggle switches to an interactive OpenStreetMap pan/zoom view with 9 renderer-built tiles and no Google request. See `network_note` in `docs/directive-contract.json` and the map contract in `docs/USAGE.md`. New data-rich kinds
normalize into a validated typed record before rendering; actions still use
the existing short text composer bridge, not a typed host event API. Fenced
`listing` blocks for product comparisons are rendered by the host's native
listing renderer, not by Aero; the bundled skill teaches when to emit them
and Aero registers no `listing` directive.

## Verification

```sh
python3 -m unittest discover -s plugins/aero/tests -v
cd plugins/aero/tests/runtime
npm ci
npm test
npx playwright install --with-deps chromium
npm run test:browser
```

The locked React suite covers state, negative controls and exact action payloads.
The Chromium smoke uses the unmodified pinned host parser, real React DOM and
Aero, with a fake SDK bridge. It exercises the eight original kinds (wizard, status, trace, compare, form, choice, flow, chart; interview, quiz, table and map are covered by the React DOM suite only), form edits, owner
routing, refusal, reload persistence, owner isolation, trace expansion and 390px
overflow, and emits screenshots/report. See `docs/VERIFICATION.md` for scope and
`live/README.md` for the optional live-host smoke, which creates a real session.
A deterministic parser/renderer pass is not a live provider's autonomous skill
selection test. The earlier five-kind baseline has a bounded live wizard smoke. New choice/flow/chart
kinds are deterministic-only until a separately authorized live smoke is run.

## Visual-learning design

See [DESIGN.md](docs/DESIGN.md) for the original references, choice of safe
components over a second chat shell, learning-oriented criteria and limits.
The chart uses paired nonnegative values; unknown data is not a zero. Flow is an
ordered sequence, not an arbitrary graph. Exploration stays local until an
explicit choice submit. A picture alone is not evidence of better comprehension.

## Contributor reference workflow

Reference observations, sanitized improvement records and patch templates live in [the experiment guide](../../experiments/intelligent-ui-reference/README.md). The [manual contributor skill](../../.plugins/intelligent-ui-reference/SKILL.md) does not change runtime registration. These are pending UI references, not new accepted Aero behavior.


## Photo cards

`visualcard` and `visualcards` add image-above-title cards while preserving all twelve `ui` kinds. Image clicks open a photo/source-only viewer; title and body clicks open a detail dialog; the image itself loads only after its load button is pressed. New authored source lives in `desktop/src/`. `desktop/plugin.js` is the reproducible bundle: from `tests/runtime`, run `npm ci`, then `npm run build:plugin`. Tests verify the committed bundle matches this source. Install only one Aero plugin instance.

Photos load from validated HTTPS URLs with no referrer. This is external media loading, unlike the original text-only `ui` contract. It does not fetch price/availability/place data or supply a map. Both fixture cards explicitly use the same family illustration, not verified variant photos. Prices remain unverified. See [photo verification and remaining gaps](docs/PHOTO-VERIFICATION.md).
