# AGENTS.md — aero plugin

Keep this file in the plugin folder; root `AGENTS.md` stays plugin-neutral.

## Identity

- Folder, manifest `name`, and `hermes.json` id are all `aero`.
- Aero renders native interactive transcript cards (wizard, status, trace, compare, form, choice, flow, chart, interview, quiz, table, map, and bounded photo and product cards) from `::ui` directives. The bundled skill also teaches fenced `listing` blocks, which the host renders natively; Aero does not register `listing`.
- Aero does not patch Hermes core UI elements. It is a UI plugin; it does not make stock Hermes safe or protected.
- Design direction lives in `docs/DESIGN.md` (OpenUI and apple-design references). Passing tests proves function, not design match; report them separately.
- Host-parser fixture: `fixtures/` holds a byte-for-byte copy of the Hermes core parser at a pinned commit (see `fixtures/README.md`). There is no `e2e/` folder, because no test here runs against a live pinned host. The optional live smoke is `live/`.

## Commands

```bash
cd "$(git rev-parse --show-toplevel)"
P=plugins/aero
python -m compileall -q "$P"
python -m pytest "$P/tests" -q
cd "$P/tests/runtime" && npm ci --ignore-scripts && npm test
```

Browser seam (Playwright): `npm run test:browser` in `plugins/aero/tests/runtime`. It uses the pinned parser fixture, real React DOM and a fake SDK bridge.

## Rules

- Test data is synthetic and local-only. Never paste real secrets, cookies, map values, or account identifiers into code, docs, skills, or prompts.
- Every behavior change updates code, `docs/USAGE.md` status, and the matching test in the same commit.
- Do not change another plugin's files to make this one pass.
- Open a PR for every change; never push directly to `main`.

## Local references

- `README.md` — install and limitations.
- `docs/USAGE.md` — contract and proven/not-proven status.
- `docs/VERIFICATION.md` — what each test layer proves and what it does not.
- `tests/` — synthetic-only regressions.
- `skills/aero/SKILL.md` — registered skill.
