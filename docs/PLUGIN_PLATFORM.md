# Plugin platform rules

This repo is a platform for standalone Hermes Agent plugins. Treat every new
plugin as a product, not a loose folder: one plugin = one discovery entry, one
catalog metadata file, one docs trio, one test/E2E surface, one skills surface.

Ownership stays per-plugin. Shared concerns live at repo root or `.github/`.
Never drift plugin convention sideways by copy-pasting nebula and editing the
plugin name only.

## Non-negotiables for every plugin

1. **Discovered through `plugin.yaml` / `plugin.json`.** If a folder does not
   have the repo's plugin manifest, it is not a plugin.
2. **One catalog entry in `hermes.json`.** The catalog is the authority for what
   is installed and enabled; folder presence alone is not enough.
3. **Docs trio per plugin:**
   - `README.md` — human quickstart
   - `docs/USAGE.md` — behavior contract and current status
   - `skills/<name>/SKILL.md` — agent-facing skill(s)
4. **Tests and E2E.** Every plugin needs `tests/` with at least one
   `test_*.py`. When host behavior matters, `e2e/` also needs a test,
   `README.md`, and `host.json` with the exact host repository and full commit
   SHA. CI fails a plugin with no tests; it does not downgrade to a syntax-only
   pass.
5. **Reproducible ops.** Each plugin should make it easy to create, enable,
   debug, reproduce, test, and disable in a disposable profile. That guidance
   belongs in the plugin's own docs/skills, not only in repo-level notes.
6. **Owned status.** Ideas, features, gaps, known failures, and skipped paths
   must be recorded in that plugin's docs, not only in chat or PRs.
7. **PR rationale.** Use the single canonical template
   `.github/PULL_REQUEST_TEMPLATE.md`: answer What changed (fungsi), Why merge
   this now (alasan, risiko, urutan stack), and Verification (bukti nyata).
   The PR-body gate also accepts the existing Indonesian section headings.

## Platform goals

- Easy to add a new plugin without inventing new policy.
- Hard to ship a plugin with missing tests, missing docs, hidden secrets, or
  undocumented behavior.
- Easy for an agent to do the boring repeatable work: create, update skills,
  update docs, add E2E, update labels, run validation.
- Stable enough that plugins can appear and disappear without the repo rules
  getting messy.

## What lives where

- `hermes.json` — catalog entry. The updater syncs exactly the catalog.
- `update-plugins.sh` — profile sync script driven by `hermes.json`; adding a
  plugin does not require editing the script.
- `AGENTS.md` — repo onboarding and rules for humans and agents working here.
- `.github/plugin-docs-standard.md` — docs trio standard and validation before
  merge.
- `.github/task-templates/` — reusable templates for repeatable agent and maintainer
  tasks.
- `.github/workflows/`, `.github/labeler.yml`, and plugin-local label config —
  CI and labeling rules.
- `plugins/<id>/` — one plugin, fully self-contained in its behavior,
  tests, docs, and skills.

## Current layout

This repository keeps one source of truth for the active plugin set:
`hermes.json`. Each entry points at exactly one folder under `plugins/`, and
that folder owns its manifest, docs, tests, skills, and optional end-to-end
suite.

| Area | Owner |
|---|---|
| Catalog and install list | `hermes.json`, `update-plugins.sh` |
| Privacy Guard runtime | `plugins/nebula/` |
| Aero runtime | `plugins/aero/` |
| Shared CI and gates | `.github/workflows/`, `.github/scripts/` |

## Retired sources

Shield, RSI learning, tool-context, Bot Screen (`screen`), and the separate
output-redaction package are retired. Privacy Guard was renamed from
`pii_mask_abelion` to `nebula` during the monorepo refactor. Retired source is
kept only as a rollback archive outside the active install catalog. Do not add
retired plugins back to `hermes.json`; the plugin contract checks
catalog/folder/id consistency, and the consolidated-privacy test explicitly
rejects the `output-redact-abelion` id. Follow `docs/PLUGIN_MIGRATION.md` when
moving an existing profile off a retired plugin.

## How to add a plugin

Use `.github/task-templates/new-plugin.md` first. A new plugin should be able
to come from a template plus its catalog entry, not from rewriting repo policy
every time. Renames must update the catalog id, folder name, and manifest name
together; the contract requires all three to match.

First:
1. Create `plugins/<id>/` following the template skeleton, with
   `plugin.yaml`, `README.md`, `docs/USAGE.md`, `tests/test_*.py`, and at
   least one `skills/*/SKILL.md`.
2. Add a matching `id`, `path`, and non-empty `description` to `hermes.json`.
3. Fill the docs trio and skills.
4. Add tests and E2E.
5. Run the repo checks: syntax, tests, dependency audit, secret scan, doc lint,
   `python .github/scripts/plugin_contract.py .`, and E2E where applicable.

Edit this file when the platform model changes, not when one plugin needs a
temporary exception.

## Guiding rule

If a rule exists to make multiple future plugins easier, put it in the platform
layer and apply it by convention/template/CI. If a concern is only about one
plugin today, keep it inside that plugin's docs/tests/skills.
