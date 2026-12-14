# Plugin skill — repeating authoring template

Use this when adding a skill under `<plugin>/skills/<name>/SKILL.md` or updating an existing one.

## Frontmatter rules (non-negotiable)

```yaml
---
name: <snake_case>
description: <one sentence, <= 60 chars, ends with a period.>
version: 0.1.0
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [<plugin>, <tag>, <tag>]
---
```

- `name` must match `[a-zA-Z0-9_-]+`.
- `description` must be one sentence, 60 characters or fewer, ending with a period.
- No unquoted `:` inside YAML scalars.
- `---` must start at byte 0 of the file.

## Body template

```markdown
# <Readable skill title>

One short paragraph: what this skill is for and which plugin it belongs to. Keep it readable; this is guidance, not a contract dump.

## When to Use

- ...
- Don't use for: ...

## How to Apply

1. ...
2. ...

Use Hermes tools (`read_file`, `terminal`, `skill_view`) to describe steps; do not hardcode machine-local paths.

## Pitfalls

- ...
- ...

## Verification

...

## Wrong requirement or value

Say what happens on a bad input, and that the agent must not claim success or silently swap in a different value. If the plugin has an ordered-validation doc, point at it.
```

## Registration reminder

The skill must also be registered in `<plugin>/__init__.py` through `ctx.register_skill(...)`, guarded by `getattr(ctx, "register_skill", None)`. A skill that lives on disk but is not registered is not discovered by Hermes; that is a bug, not a feature.

## One skill, one job

If you are tempted to write a second "overview" skill that duplicates the first, stop and merge the guidance into the skill the agent will actually load. Multiple near-duplicate skills are worse than one clear one.

## Update discipline

When the plugin behavior changes, update the skill in the same change. A skill that says one thing and the plugin does another is worse than no skill.

## Skill-set coverage

A plugin's skill set, taken together, should answer: how to create the plugin (template, manifest, dependencies, registry); how to use it (enable, config, disabled behavior, rollback); how to debug it (log points, replay, common denials, failed policy behavior); how to reproduce issues (disposable profile, synthetic inputs, loopback provider, E2E when applicable); how to test it (unit, integration/E2E, validation matrix, fixtures, known skipped paths); and any internal ops concern specific to the plugin (for example mask/session-map/restore behavior). If a skill would only be useful with another plugin or the wider repo involved, consider whether it belongs at the platform layer instead.

Every meaningful behavior or operational concern needs an owner in `docs/` or `skills/`; if it matters enough to document in chat or a PR, it belongs in the plugin's own docs/skills. `docs/USAGE.md` must point at the skill set and say which skill covers which concern — do not leave skill coverage implicit.
