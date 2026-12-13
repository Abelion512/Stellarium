# Redact usage for Hermes agents

This documents the current repository implementation, not a published release or a verified installation on a user's laptop. Do not silently replace a separately packaged trial with this revision.

The short session prompt note is registered with `register_system_prompt_section`. Four bundled skills are registered through native `ctx.register_skill`: `nebula:privacy-mask-placeholders` and `nebula:redacted-output-handling` (runtime placeholder and held-output handling), plus `nebula:nebula-plugin-setup` (install, enable, rollback, disable) and `nebula:nebula-plugin-debug` (reproduce and root-cause guard failures). All resolve in `skills_list`, `skill_view`, and the new session's `<available_skills>` index while this plugin is enabled. These are native Hermes tools, not new tools implemented here. Older hosts without `register_skill` skip these skills; without the prompt-section API they also skip that note. README alone is not automatically read. Disabled/unloaded plugins do not advertise their registered skills.

Configuration: `plugin.yaml` declares `redact_pii: true` under host config
metadata; no nebula Python code reads a `redact_pii` key. Required mode is
selected by the host `security.require_privacy_guard` setting (see README),
not by that manifest key.

Follow [README](../README.md) for the matching local core patch, disposable-profile config, tests, rollback and limits. The model uses exact opaque tokens, not original secrets. A path under a session work root stays readable; only a path outside those roots is masked, and only the documented local path tool slots restore it. A capacity denial can need a fresh session or smaller local input; media, foreign-token or unsupported-route denials need the input/route corrected. Never bypass denial by switching to an unguarded provider.

Do not infer a live login cookie from any generic process session ID. Cookie protection is limited to recognized structural/header forms. The skill is advice; mandatory core enforcement is separate. No passwords, cookies, map values or real account identifiers belong in documentation or skills.

Review queue: every candidate the guard masks is recorded before the token replaces it, because after replacement the value and its line are gone. The file lives under `$HERMES_HOME/nebula/review/queue.jsonl` (mode 0600 in a 0700 directory), holds at most 200 records or 512 KB, keeps one row per (rule, value), and is purged when a verdict is taken, when the session closes and by TTL. `NEBULA_REVIEW_DIR` moves it, `NEBULA_REVIEW_TTL_HOURS` sets the lifetime (one week by default), `NEBULA_REVIEW_PORT` moves the card stack's port. The queue is not a restore map: no token resolves from it and the guard never reads it back.

## Status: desired, implemented, proven

The pinned-core E2E is [`../e2e/test_privacy_wire.py`](../e2e/test_privacy_wire.py), plus [`../e2e/test_angle_placeholder_wire.py`](../e2e/test_angle_placeholder_wire.py) for angle-placeholder forms. CI runs it against the exact fork SHA in the repository workflow; it does not certify unmodified stock Hermes. Local instructions are in [`../e2e/README.md`](../e2e/README.md).

Plugin skill coverage is documented in [`PLUGIN_SKILLS.md`](PLUGIN_SKILLS.md). Ideas and features are tracked in [`PLUGIN_IDEAS.md`](PLUGIN_IDEAS.md).

| Desired behavior | Implemented | Proven by E2E |
|---|---|---|
| Mask recognized private values in ordinary main-chat requests | Optional `llm_request`/`llm_execution` plugin middleware | Main request: yes; E2E only certifies the synthetic cases listed below |
| Enforce the required local policy before supported provider egress | Requires the matching `agent.privacy_guard` contract in the pinned Hermes core; unsupported stock hosts must reject this guarantee | Required-mode E2E records the actual loopback provider bodies, including auxiliary title requests; see current CI run before describing this as passing |
| Optional mode protects auxiliary/title traffic | Not guaranteed by optional request middleware; `register()` warns when the pinned required-policy core is absent or inactive | No; enable required mode with the matching core if auxiliary egress must be guarded |
| Tool results are masked before they reach the model | Yes | Yes (replay of a tool result) |
| Work paths (relative, or absolute under the process working directory and the directories a tool call named) reach the model unchanged, so the agent can read what it was pointed at; a path outside those roots stays masked as one bounded span and never swallows the rest of its line | Yes (`guard.py` `_work_roots`/`_visible_path`/`_path_end`; unit: [tests](../tests/test_guard_work_paths.py)) | Not covered by an E2E |
| Placeholders are restored only to authorized local destinations, never sent back to the cloud | Documented local path slots only | **Not covered by an E2E** (UNRUN) |
| Public text without a private value stays unchanged | Yes | Yes (benign text) |
| A credential label written as prose ("API key: ...", "api/key=...", markdown "**api_key**: ...") is read as a field name, not only a single unbroken token | Yes: a spaced or slashed name counts only when every word is known field vocabulary, so ordinary prose stays unchanged | No; unit tests only ([credentials](../tests/test_credentials.py), [guard](../tests/test_guard.py)) |
| Credentials carried by a header or a command are masked on the middleware path too: Cookie/Set-Cookie values, Authorization without a scheme (scheme kept), curl -u, and `<...>`/`[...]` scalar values | Yes: same rules as the guard, documentation placeholders stay | No; unit tests only ([credentials](../tests/test_credentials.py)) |
| A key pasted in a sentence ("Your API key is ..."), IME separators (`：` `＝`), and session/signature field names are read as a label | Yes: the sentence value must read as a secret (6+ characters with a digit or a capital), so "the token is invalid" stays prose | No; unit tests only ([credentials](../tests/test_credentials.py), [guard](../tests/test_guard.py)) |
| Keep case, typo, session-bound and destination limits | Per README | Not covered by an E2E |
| Missing host symbols, missing payload fields, failed skill registration and broken middleware masking always fail closed (withheld or denied, never unmasked, never a host crash) | Yes (see README "Missing and failing inputs"; [tests](../tests/test_robustness.py)) | Not covered by an E2E |
| SECRET-labeled values are masked even when they look like references (paths, URLs, type words, snake/dotted values), carry a placeholder prefix with a credential suffix, or are numeric scalars; only complete placeholders/env refs skip, and schema type shorthand (`"string"`) stays intact only inside tool-schema definitions | Yes (`_credentials.py`, `guard.py`, `pii_middleware.py`; unit: [tests](../tests/test_guard_adversarial.py)) | Not covered by an E2E |
| `sessionid`/`JSESSIONID` JSON fields and assignments are denied as session material in required mode; generic `session_id` process identifiers are not treated as credentials | Yes (`Guard.session_material`; unit: [tests](../tests/test_guard_adversarial.py)) | Not covered by an E2E |
| A masked value can be reviewed by a person, with the rule that caught it | Yes: `review_queue.py` writes span, rule, kind, one context line with the other candidates masked, and the session id to a bounded 0600 JSONL file; `review_ui.py` serves a loopback-only card stack over it | No; unit tests only ([review_queue](../tests/test_review_queue.py), [review_ui](../tests/test_review_ui.py), [caps](../tests/test_review_queue_caps.py)) |
| A denied required request does not consume session budget: staged entries and kind upgrades from that request are rolled back | Yes (`Guard.required_policy` snapshot/rollback; unit: [tests](../tests/test_guard_adversarial.py)) | Not covered by an E2E |

Build or change this feature: edit the code, update this table, and change or add the matching test in the same commit. A behavior moves to "Proven" only when its E2E passes; a failing E2E stays failing and is listed here.
