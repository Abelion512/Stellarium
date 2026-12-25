# Verification scope

This document records the original eight `ui` kinds. The added media directives, external image loading and their separate acceptance gaps are scoped in [PHOTO-VERIFICATION.md](PHOTO-VERIFICATION.md).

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

- Python: 16 contract tests defined across `tests/test_directive_contract.py`
  (10) and `tests/test_listing_contract.py` (6), including exact balanced
  directive output and invalid-title refusal controls.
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
- `aero-desktop.png` and `aero-mobile.png` were visually inspected for readable
  controls and no clipping. `browser-report.json` records the deterministic
  smoke. These images are test-harness renders, not the installed live host.
- Expanded learning controls: multi/single choice, explicit note submit, isolated
  radio groups, missing-owner/overflow refusal, owner reset, local flow details,
  exact chart/table values, fractional/zero bar scales and catalog/skill/contract
  consistency pass. Fourteen malformed data cases visibly refuse controls.
- New choice/flow/chart screenshots are `aero-learning-desktop.png` and
  `aero-learning-mobile.png`. Desktop and 390px mobile were inspected; arrows
  follow the sequence in both layouts. These new kinds are not live-tested.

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

The optional `live/live_webapp_smoke.py` requests an explicit directive and is not
run in CI. The ordinary-request smoke described above was a separate manual
live-host check, not a claim that this optional script was run.
