# Abelion Hermes Plugins

A monorepo for standalone Hermes Agent plugins. Each plugin owns its implementation, documentation, unit tests, skills, and feature-specific end-to-end tests. Shared CI and the pinned-core E2E harness live under `.github/`.

[![ci](https://github.com/Abelion512/Stellarium/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Abelion512/Stellarium/actions/workflows/ci.yml)
[![e2e](https://github.com/Abelion512/Stellarium/actions/workflows/e2e.yml/badge.svg?branch=main)](https://github.com/Abelion512/Stellarium/actions/workflows/e2e.yml)
[![CodeQL](https://github.com/Abelion512/Stellarium/actions/workflows/codeql.yml/badge.svg?branch=main)](https://github.com/Abelion512/Stellarium/actions/workflows/codeql.yml)
[![Pylint](https://github.com/Abelion512/Stellarium/actions/workflows/pylint.yml/badge.svg?branch=main)](https://github.com/Abelion512/Stellarium/actions/workflows/pylint.yml)

## Plugins

[`hermes.json`](hermes.json) is the catalog of active plugins. Each entry names a plugin id and its `plugins/<id>/` folder.

Each plugin owns its `README.md`, `AGENTS.md`, `docs/`, `tests/`, `e2e/`, and `skills/` as applicable. Plugin behavior, host pins, and validation evidence belong in that plugin's docs. The repository root keeps only shared metadata and entry points such as `hermes.json`, `update-plugins.sh`, this README, and GitHub configuration.

## Plugin vs. core

Feature policy and UI stay in each plugin repository. Host-wide enforcement, authorization, lifecycle, and execution guarantees belong in the Hermes core fork. Do not duplicate the same security boundary in both places.

Each plugin declares its own host requirements and limitations in its docs. A green CI run is evidence only for the pinned host and paths that plugin's suite tests; it does not certify stock Hermes, upstream adoption, or an arbitrary environment.

The standalone `decolua/9router` project owns its router implementation. This repository does not vendor or maintain a duplicate adapter.

## CI and security gates

Every workflow pins third-party actions to full commit SHAs and declares explicit token permissions. The gates are:

| Workflow | What it blocks |
|---|---|
| `ci.yml` | Plugin syntax and mandatory tests, dependency-floor audit, secret scan, the shared plugin contract, the flake8 syntax/undefined-name gate, and the `.github/scripts` test suite. |
| `e2e.yml` | Per-plugin real-host E2E against each plugin's pinned commit. |
| `codeql.yml` | Semantic CodeQL analysis for Actions and Python on PRs, pushes and a weekly schedule. |
| `dependency-review.yml` | A PR that introduces a dependency with a known vulnerability (moderate or higher). |
| `pylint.yml` | Errors and warnings in Python files changed by the PR; legacy debt is not re-litigated. |
| `pr-title.yml`, `pr-body-check.yml` | Conventional PR titles and a substantive rationale/verification body. |
| `stronsium-proof.yml` | Produces bounded proof data from the pinned default-branch producer; it never checks out PR code. |
| `aero-runtime.yml` | Aero JS runtime tests and browser harnesses on PRs and pushes to `main`. |
| `labeler.yml` | Path-based PR labels from the base-branch config; creates missing labels. |
| `merge-gate.yml` | Evaluates required checks and reviews for the enforced `main` branch and publishes the `merge-gate` check. |
| `release.yml` | Tag-driven GitHub Release creation after validating the tag against `hermes.json`. |
| `stronsium-proof-tests.yml` | Offline unit tests for the proof producer on changes under `.github/stronsium/` or the proof workflows. |

Every workflow under `.github/workflows/` must pin each third-party action to a full 40-character commit SHA (no tags or branches), declare explicit `permissions` at workflow or job level, and avoid `pull_request_target` unless the workflow never checks out or executes PR code. Audit command (run from the checkout under review): `git grep -n "uses:" -- .github/workflows` — every step hit must resolve to a commit, not a mutable ref (two non-step hits are expected: a string literal in `ci.yml` and a commented example in `codeql.yml`).

Audit result: no unpinned actions and no `write-all` token. Write scopes are `labeler` (`pull-requests: write` and `issues: write` on its job, to apply and create labels), `release` (`contents: write` on its job, to create the GitHub Release), CodeQL's `security-events: write`, and `merge-gate` (`checks: write`, to publish the merge-gate check). `labeler` and `stronsium-proof` use `pull_request_target` and never check out or execute PR code (labeler checks out base-branch files sparsely with `persist-credentials: false`; the proof producer runs only default-branch code and reads the PR through the API). `merge-gate` also runs on `pull_request_target` (base code only), but its `pull_request_review`/`check_run` triggers check out the PR head/merge commit and execute `merge_gate.py` from there with `checks: write` — fork review runs are skipped, so that exposure is same-repo PRs. `pr-body-check.yml` checks out and runs PR code under `pull_request`, so a PR can weaken its own body check. `pr-title.yml` has no checkout: it runs a SHA-pinned action that reads the title through the API, so only its workflow file is PR-controlled. Both are review aids, not a security boundary. Confirm in repository settings that the default token policy is read-only, since every workflow declaring explicit permissions is the current defense for future files.

Local equivalent for one plugin:

```bash
P=plugins/PLUGIN_ID   # replace PLUGIN_ID with the catalog id
python -m compileall -q "$P"
python -m pytest "$P/tests" -q
python .github/scripts/plugin_contract.py .
PYTHONPATH=.github/scripts python -m pytest .github/scripts -q
```

The script tests import PyYAML and `packaging`; install the pinned versions first: `python -m pip install --only-binary ':all:' pyyaml==6.0.3 packaging==26.3`.

Two available PR-diff policy scripts read `PR_BASE_SHA` and `PR_LABELS` and exit 0 with a skip notice when `PR_BASE_SHA` is unset: `.github/scripts/check_change_coverage.py` (a diff changing non-test `*.py`/`*.js`/`*.ts`/`*.mjs` under `plugins/<id>/` must also change that plugin's tests or `e2e/`, plus one of `docs/USAGE.md`, `docs/VALIDATION.md`, or `docs/VERIFICATION.md`; label `no-doc-needed` waives only the docs requirement, never the tests/e2e requirement) and `.github/scripts/check_cross_plugin.py` (a diff touching two plugins fails unless the PR carries `cross-plugin`). The `cross-plugin` and `no-doc-needed` labels are not defined in-repo; create them in repository Settings → Labels if absent.

## Validation

CI runs each plugin's own tests and dependency checks. Plugins that declare a pinned host in `e2e/host.json` also get a real-host E2E job; CI checks out the exact commit and verifies the imported source. Other live checks, such as the WebApp smoke, are not CI gates unless wired into `e2e.yml`. No real provider or production credentials are used. A green CI run is evidence for its tested commit and paths only.

For plugins with pinned-host E2E, keep both test layers: fast unit tests for behavior, boundaries, and isolation, and E2E tests that inspect recorded provider requests plus delivered output. Neither layer replaces the other. Per-plugin matrices and evidence live in each plugin's `docs/`.

Model-size or marketing labels are not test counts and not guarantees. CI does not call a live model or send real secrets to a remote endpoint; compatibility claims need a separate configured evaluation with recorded evidence.

## Installation and migration

`update-plugins.sh` syncs every plugin listed in `hermes.json` into `~/.hermes/plugins/`. It stops before pulling or syncing if it detects the retired `pii_mask_abelion`, `screen`, or `output-redact-abelion` directories. It does not guess the active profile, edit Hermes configuration, or delete plugin state. Complete the backed-up native migration and quarantine procedure in [`docs/PLUGIN_MIGRATION.md`](docs/PLUGIN_MIGRATION.md) first. Never delete plugin directories from a live profile, and never disable a plugin's required enforcement merely to hide a migration failure.

Retired source can be recovered from Git history as documented in [`.github/retired-source-recovery.md`](.github/retired-source-recovery.md). An old installed copy is separate state and is not deleted merely because its source was removed from this repository.

## Versioning and releases

`hermes.json` is the repository release version; each `plugins/<id>/plugin.yaml` carries that plugin's own version. Releases are tag-driven: a `vMAJOR.MINOR.PATCH` tag must match `hermes.json`, and the release workflow validates it before creating the GitHub Release. See [`docs/VERSIONING.md`](docs/VERSIONING.md). Merging a PR is not a release and does not install anything.

## Repo tooling and agent skills

Shared repeating-task helpers keep plugin maintenance consistent:

- `.github/task-templates/`: templates for plugin creation, CI/labeler, docs, skills, tests, and review-before-merge.
- [`docs/PRIORITY_LABELS.md`](docs/PRIORITY_LABELS.md): ownership labels and manual, impact-based priority guidance.

These files are workflow guidance, not runtime behavior. A task template does not replace code review, tests, or evidence for the behavior being claimed.
