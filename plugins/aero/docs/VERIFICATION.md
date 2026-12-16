# Verification scope

This document records the original eight `ui` kinds and, in the photo-cards section below, the added media directives, external image loading and their separate acceptance gaps. Deterministic and fake-SDK harness results are not live-host proof.

## Reproduce deterministic tests

From repository root:

```sh
python3 -m unittest discover -s plugins/aero/tests -v
cd plugins/aero/tests/runtime
npm ci
npm test
npx playwright install --with-deps chromium
npm run test:browser
```

The runtime workflow uses locked dependencies and read-only repository permissions.
No provider keys, host credentials, live chat or installation changes are needed.

## Deterministic results

- Python: 15 contract tests defined across `tests/test_directive_contract.py`
  (9) and `tests/test_listing_contract.py` (6).
- React 19 DOM: 45 interaction tests defined in
  `tests/runtime/interaction.test.mjs` plus 7 photo tests in
  `photo.test.mjs` (52 total, matching the `npm test` count); zero skips in the last recorded run. Actual component code is compiled by
  esbuild; the SDK bridge is a named fake. Exact edited form values and the full
  submitted payload are asserted after real input events. A 240-character
  overflow refuses delivery.
- Previous renderer negative control: 1/7 passed, 6/7 failed under the same suite.
  Repaired five-kind baseline: 7/7 passed.
- Chromium: all 8 kinds rendered through the unchanged byte-pinned host parser.
  Wizard toggles, owner-addressed sends, edited form payload, reload persistence,
  cross-owner isolation, composer refusal, trace expansion and 390px
  no-horizontal-overflow assertions passed.
- Desktop and 390px layouts were inspected in an earlier harness run for
  readable controls and no clipping. Generated screenshots and the smoke
  report now go to the harness artifacts output directory and are not committed
  as current proof. Harness renders are not the installed live host.
- Expanded learning controls: multi/single choice, explicit note submit, isolated
  radio groups, missing-owner/overflow refusal, owner reset, local flow details,
  exact chart/table values, fractional/zero bar scales and catalog/skill/contract
  consistency pass. Fourteen malformed data cases visibly refuse controls.
- New choice/flow/chart desktop and 390px layouts were inspected in an earlier
  harness run; generated screenshots are not committed. Arrows follow the
  sequence in both layouts. These new kinds are not live-tested.

The fake SDK reports a focused chat different from the card owner. Missing owner,
malformed storage, unsupported version/kind, streaming, text injection and capped
values are negative controls. This tests behavior, not model selection.

- Full Aero + Nebula regression run on supported Python 3.14: 442 passed,
  8 runtime-dependent skips. This includes the Aero contract tests above.

## Repository guards

Two static checks cover the two failure modes the eval runs kept hitting. Both are
plain Python with no dependencies beyond the standard library.

```sh
python3 .github/scripts/check_plugin_imports.py
python3 -m pytest plugins/aero/tests/test_directive_contract_drift.py -q
```

`.github/scripts/check_plugin_imports.py` reads every module under `plugins/<name>/`
and fails on an import the plugin does not declare in
`.github/plugin-import-allowlist.txt`. An allowlist line is `MODULE` (allowed from
any plugin file) or `MODULE path/prefix/` (allowed only from files under that prefix);
a duplicate entry for one module is an error, because otherwise the second line
silently widens the first one's scope. The check reads `import` and `from` statements,
`importlib.import_module(...)` and `__import__(...)`, folds constant names
(`"reg" + "ex"`, f-strings) and follows aliases (`import importlib as il`,
`from importlib import import_module`, `load = importlib.import_module`). A call it
cannot resolve to a constant is reported as "cannot verify" instead of passing
silently, `if TYPE_CHECKING:` bodies are skipped, a file it cannot parse is reported
with path and line while the remaining files are still checked, and a loose `.py`
file sitting directly under `plugins/` is skipped. Each plugin's suite runs the same
check (`plugins/aero/tests/test_plugin_imports.py`,
`plugins/nebula/tests/test_repo_import_guard.py`) because CI selects plugin suites by
changed paths; `test_every_plugin_suite_runs_the_import_guard` fails when a plugin has
no copy.

`plugins/aero/tests/test_directive_contract_drift.py` reads the kinds from the
renderer's own dispatch code and compares them with `docs/directive-contract.json`, so
a kind added to one side and not the other fails by name. Its scanner drops comments,
treats plain string literals as single tokens, and scans a template literal's `${...}`
as code, including nested templates and braces inside strings or comments.

## Map browser harness (network-dependent, not in `npm test`)

`tests/runtime/map-browser.mjs` renders the map entry through the committed
bundle in a real Chromium and proves the Google embed actually loads. It
needs network access to `google.com` and is run manually, not by the default
`npm test`:

```sh
cd plugins/aero/tests/runtime
npm ci   # only if dependencies are not already installed
CHROME_PATH=/usr/bin/google-chrome AERO_ARTIFACTS=/tmp/opencode/map-embed-artifacts node map-browser.mjs
```

`CHROME_PATH` is optional: when unset, Playwright's bundled Chromium is used;
set it to a system Chrome (for example `/usr/bin/google-chrome`) when that
browser is the one under test. `AERO_ARTIFACTS` overrides the screenshot
output directory (default `artifacts/` beside the harness).

What it proves: the card renders one iframe per place (count equals the
fixture's places), every iframe has a nonzero box, the landed
`/maps/embed` documents return HTTP 200 (with no Google document response
>= 400), at least one child frame URL is a Google Maps embed page, and the
`screenshot` (`aero-map-embed.png`) is written. The harness fails loudly
(nonzero exit) otherwise, instead of passing on DOM presence alone. It also
exercises the embed sandbox as committed, so a sandbox change that breaks
the embed fail here before it ships.

Limits: network-dependent — Google must be reachable and willing to serve
the embed from the test environment (region, consent or bot checks can make
it fail for reasons unrelated to Aero). The keyless `output=embed` endpoint
is undocumented and may change without notice. This is a headless-Chromium
harness render of the committed bundle, not a live Electron-host visual
check, and it does not exercise the "Peta statis" OpenStreetMap pan/zoom
fallback (covered by the React DOM suite) or map visual quality beyond the
saved screenshot.

## Authorized temporary live smoke

On 2026-11-18 at 06:38-06:40 Asia/Jakarta, renderer and skill from functional head
`829eeb8` were tested on the intended Hermes
v0.23.2 host. The owner approved a temporary update followed by exact restoration.
The existing renderer was replaced in place, not installed alongside a second
claimant. Both original files were backed up before replacement.

- An ordinary Indonesian request asked for a short interactive pre-merge
  checklist. It supplied no directive syntax and prohibited file/command work.
- The existing Nous Portal `tencent/hy4-flash:free` model loaded Aero and produced
  a native three-step wizard.
- A local completion toggle visibly changed `0 / 3` to `1 / 3`.
- The help button submitted `Bantu: Cek PR sebelum merge - Baca perubahan` into
  the same owning chat. The real model acknowledged step 1 and stayed in UI-test
  mode without running git or reading files.
- After testing, both originals were restored and SHA256-checked against the
  pre-test manifest. A full page reload and independent served-renderer read
  confirmed the original renderer was active again.

No permanent installation, paid model switch, merge or host restart occurred.
Live screenshots were inspected and delivered privately to the owner; they are
not published here because they contain unrelated workspace/UI context.

## Photo cards: verification scope

`visualcard`/`visualcards` are a partial reference-imitation addition, not
completion of a full Intelligent UI outcome. They preserve the twelve `ui`
kinds and, by themselves, prove no permanent installation, provider
activation, spending or map dependency. `desktop/src/aero-baseline.js`
preserves the PR30 head (`495624de`) renderer lineage; recorded source and
bundle hashes from the former photo scope were superseded by later rebuilds,
so hash the current source and the bundle rebuilt by
`tests/runtime/build-plugin.mjs` instead of attributing an older bundle's
results to current files. `desktop/src/index.mjs` adds the photo directives
to the existing registration; a public SDK session change, renderer-owner
change and unmount close a retained viewer, X/Escape restore the original
photo trigger, and navigation does not restore focus to the old card. Harness
adapters select the `ui` registration by name, not by position, and use
deterministic session IDs.

Evidence levels, as recorded for the bundles exercised then (historical
scope, not current live-host proof):

- Python contracts: preserved readable `ui` source/catalog contract; not
  bundle behavior or the full media contract.
- DOM interaction and photo schema/negative-input tests: combined bundle with
  fake SDK/storage; bounds, URL refusal, required price/note pair, missing
  fields/types/nonplain objects, group atomic refusal and streaming status;
  not real host delivery, model choice/generation, remote-media trust or data
  accuracy.
- Chromium legacy smoke and photo browser: pinned parser, fake SDK
  atoms/composer at 320/390/1280; viewer boundary/zoom/close/owner switch,
  unsafe values and zero sends; not full Hermes or live model output.
- Native-module 10-group run (private v8 candidate): actual host
  Markdown/SDK module graph with cached-image interception and separate
  focus delta; not full shell or model selection.
- Independent combined-v8 full-shell check: manual fixture in isolated
  Hermes at desktop 1280 and mobile 390, all legacy types plus 2 photo
  cards, real touch scroll, X/Escape exact opener focus, actual
  SDK-navigation close and saved combined reopen; not real model
  generation, every legacy action permutation, universal listener cleanup
  or unpatched-core compatibility.

A later combined-v8 probe sent an exact structured form payload as a
message in its owning session (scripted fake-provider acknowledgment, not
live-model proof); repeated reopen/close showed one viewer and no page
errors, which does not prove every listener is absent. No earlier v7/v7.3
pass counts as combined-v8 acceptance, and the combined-v8 matrix belongs
to its earlier bundle, not later rebuilds.

An independent targeted full-host smoke of a recorded bundle passed a/b photo
order, legacy-title overflow at 1280, viewer Escape/X focus restore,
programmatic session-change clearing with composer focus, and zero page
errors; it did not repeat the full earlier matrix.

Committed photo screenshots are removed and are not current proof; they were
deterministic harness images, not a user account, reference conversation,
full Hermes shell or model output, and the repeated family illustration was
labeled, not variant-photo evidence. The original fixture source is the
Raspberry Pi product page at https://www.raspberrypi.com/products/raspberry-pi-5/ ;
browser CI uses a synthetic image rather than claiming photo provenance.

Reference gaps remain: the reference had plain (non-button) titles and
photo-click-only viewing, plus download/image-type controls absent here; this
implementation makes the title a button, opens a detail dialog from
title/body clicks, and opens only the viewer from image clicks.
Native-mobile reference behavior was not established; the horizontal mobile
row is tested usability, not exact mobile fidelity. Fresh varied unseen
real-model selection, correct model-emitted serialization and sourced
media/data have NOT been proved for this photo path; a skill edit is not
acceptance evidence, unknown price/stock/tax/shipping stay visible, and no
purchase or winner is claimed. HTTPS validation and referrer suppression do
not establish that an arbitrary media endpoint is safe or accurate.

The full-shell/native-module harness used a separate focus-retry core delta
that is not included in this plugin; the plugin adds no core edit. In one
ordinary A/B run per variant, pointer/key use behaved the same with and
without that delta (zoom focused on open, exact trigger restored on
Escape/X, zero page errors); a limited adversarial race reproduction kept
trigger focus only with the delta. That is race-hardening evidence, not proof
that ordinary use fails or improves, and no safe plugin-only workaround is
established because the public composer SDK exposes no retry-cancellation or
overlay-ownership API. Broad unpatched-core compatibility still needs its own
review. Maps shipped later as a bounded `map` kind (see `USAGE.md`); video and
other interaction families are not complete merely because this photo
boundary works.

## Limits and open findings

- This is one real provider/session smoke, not a promise that every model will
  always select the skill or emit valid cards.
- Live reload persistence was not independently checked with a full reload while
  the repaired renderer was installed. That claim is limited to the deterministic
  Chromium test. Live cross-owner routing was not exercised by switching chats;
  the real action stayed in its owning chat, while cross-owner refusal/isolation
  has deterministic coverage.
- Full Desktop/WebApp builds, all older hosts and screenreader compatibility were
  not established.
- Sonar quality gate passed at the tested functional head, but one open
  `typescript:S2310` code-smell finding remains at line 149 of the byte-pinned
  upstream parser fixture. The assignment advances the parser scan and matches
  the pinned upstream bytes. The fixture is not silently edited to clear a badge.
  A passing gate is not a zero-issue claim.
- An unrelated Gemini side pane already had a React render error before this
  smoke. Aero testing does not fix or validate that plugin.
