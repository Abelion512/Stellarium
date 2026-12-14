# AGENTS.md: Hermes plugins monorepo

Home for all of the owner's Hermes Agent plugins (`Abelion512/Stellarium`). Catalog: `hermes.json`. Each plugin lives in `plugins/<id>/` and owns its README, AGENTS.md, docs, tests and skills. Open the guide of the plugin you touch. Do not treat the first plugin you read as the repo default.

Keep this file short. If a mistake can be stopped by a check or a type, add the check instead of a line here. Structure, commands, naming and required files are enforced by `.github/scripts/plugin_contract.py` and CI: read the scripts, `docs/PLUGIN_PLATFORM.md`, and the CI section of the root `README.md`.

## Judgment rules
- Never claim a plugin makes stock Hermes, a laptop or a provider "safe" or "protected". State the exact pinned commit and tested paths, and say what is not covered. A behavior is "Proven" only when its E2E passes.
- Function readiness and design readiness are separate. Passing tests does not show a UI plugin matches its design references. Report them separately.
- Never weaken or disable a privacy gate to hide a migration or test failure.
- Feature policy and UI stay in the plugin. Host enforcement and lifecycle belong in the Hermes core fork. Do not duplicate a security boundary in both. Do not vendor `decolua/9router`.
- Do not edit another plugin's files to make yours pass.
- Repo tests do not prove a daily Hermes profile is safe. Try a plugin on a disposable profile, stop the process and back up before touching a live one. A merge does not migrate an installed profile.
- "Not run" and "skipped" are not "passed". Name the missing prerequisite.
- Opening a PR is not the end: run `python3 .github/scripts/pr_readiness.py <pr>` until it exits 0. `REVIEW_REQUIRED` with no approval means pending, say so. Never approve or merge your own PR. One push per PR when you can (CI cost).
- Every behavior change updates code, the plugin's `docs/USAGE.md` status, and its matching test or E2E in the same commit.
- Test data is synthetic and local-only. Never paste real secrets, cookies, map values, or account identifiers into code, docs, skills, or prompts; use obvious fake fixtures.
