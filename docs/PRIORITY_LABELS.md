# Priority labels

Repo labeler does two different jobs, and priority is not one of them.

1. **Path ownership** — which part of the repo a change touches. That can be
   inferred from changed files, and repo-wide + plugin-local `labels.yml` files
   handle that.
2. **Intent / seriousness** — how important or urgent a change is. That is a
   human judgment, not a filename pattern. Priority labels should not be
   auto-applied from globs.

So: do not use P0/P1/P2/P3 as automatic path labels. A plugin folder can change
because of a doc typo, a failing test, a feature, or a security fix, and the
same path cannot reliably mean the same priority.

## Preferred places for priority

- **Triage.** Humans or a triage job apply priority labels after looking at the
  actual change.
- **CI gating.** If priority should affect merge rules, that should be an explicit
  policy check, not label inference.
- **Purpose-built manual labels.** A small shared set of priority labels can exist
  as a triage aid, but only if they are applied deliberately.

## What this repo does

- Repo-wide `labeler.yml` deliberately does **not** define priority labels.
- Plugin-local `labels.yml` files are for path-owned labels only. They should not
  define priority labels either, unless there is a very specific plugin-level
  reason, and even then it should be intentional, not glob-based.
- If priority matters for a change, label it by triage, not by where the files
  live.

## Rule

If a label answers “where did this change happen?”, path rules are fine. If a
label answers “how important is this?”, keep it manual and explicit.

## Ownership labels

Plugin ownership labels are driven by each active plugin's
`plugins/<id>/.github/labels.yml`. The repo-level labeler handles shared
paths such as CI, dependencies, documentation, and task templates:

- `repo-tools`: shared workflow material under `.github/task-templates/`,
  `.github/labeler.yml`, `.github/plugin-docs-standard.md`, and
  `.github/dependabot.yml`.

Retired plugin IDs (`pii_mask_abelion`, `screen`, and
`output-redact-abelion`) are migration identifiers, not active ownership
labels. Do not add new files or task routing rules under those paths.

## Priority definitions (manual triage only)

These definitions exist so triage applies labels consistently. They are
applied deliberately by a human or triage job after looking at the change —
never automatically from path globs (see above). These labels
(`P0`–`P3` here; `cross-plugin` and `no-doc-needed` in the README policy
checks) are defined in no labeler config in this repo; create them in
repository Settings → Labels if absent before applying them:

- `P0`: active breakage of the required privacy contract, a critical CI gate,
  or confirmed credential exposure.
- `P1`: high-impact behavior regression or a serious test/coverage gap.
- `P2`: normal plugin feature, documentation, skill, or test work.
- `P3`: low-urgency cleanup, polish, or future ideas.

Priority reflects impact, not folder name. A green CI run is evidence only for
the exact checks and commit tested; do not describe skipped or untested
behavior as proven.

## Triage sequence

1. Identify the active plugin and the affected contract.
2. Separate runtime code, docs, skills, tests, and shared infrastructure.
3. Assign priority from impact, not from the path label.
4. Update the plugin's usage/validation documentation when the actual contract
   or proof status changes.
