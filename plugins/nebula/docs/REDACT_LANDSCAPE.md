# Redact landscape: Nebula vs pinned Hermes native

Scope note: this document describes the repository implementation against one
pinned Hermes core only — `Abelion512/hermes-4gent@9a85916c87d56c2ca00b02fad8918f93ef1816e9`.
It does not certify stock Hermes, any other commit, or any untested host path.
All examples in this repository are synthetic and local-only; no real secrets,
cookies, map values, or account identifiers belong in docs, code, or tests.

Reading rule used throughout: function readiness (unit tests pass) and design
readiness (E2E against the pinned host passes) are separate. A behavior is
"Proven" only when its E2E passes. "Not run" or "skipped" is not "passed".

## 1. Hermes native at the pinned commit — dissection (verified)

Source: `Abelion512/hermes-4gent@9a85916c87d56c2ca00b02fad8918f93ef1816e9`,
`agent/redact.py` and `agent/privacy_guard.py`. Line numbers are on that pin.

| Symbol | Pin line | Role |
|---|---:|---|
| `_PREFIX_PATTERNS` | — (feeds `_PREFIX_RE`) | ~84 vendor key prefixes (e.g. provider token shapes) |
| `_PREFIX_RE` | `redact.py:604` | Compiled vendor-prefix detector built from `_PREFIX_PATTERNS` |
| `_ENV_ASSIGN_RE` | `redact.py:232` | `NAME=value` environment-style assignments |
| `_CFG_DOTTED_RE` | `redact.py:274` | Dotted config keys (`a.b=value` style) |
| `_JSON_FIELD_RE` | `redact.py:435` | JSON `"field": "value"` credential fields |
| `_AUTH_HEADER_RE` | `redact.py:511` | `Authorization:`-style headers |
| `_TELEGRAM_RE` | `redact.py:524` | Telegram bot token shape |
| `_PRIVATE_KEY_RE` | `redact.py:526` | PEM private-key blocks |
| `_DB_CONNSTR_RE` | `redact.py:536` | Database connection strings with embedded credentials |
| `_JWT_RE` | `redact.py:560` | JWT shape |
| `_SIGNAL_PHONE_RE` | `redact.py:569` | Phone numbers in international (Signal) form only |
| `_URL_USERINFO_RE` | `redact.py:574` | URLs with `user:password@` userinfo |
| `mask_secret` | `redact.py:657` | Irreversible display mask: keeps first 6 and last 4 characters, with a floor of 18 on total length handling |
| `is_secret_field_name` | `redact.py:691` | Field-name test for secret-looking keys |
| `redact_sensitive_text` | `redact.py:904` | Text redactor applying the patterns above |
| `redact_for_egress` | `redact.py:1180` | Egress-path redaction entry point |
| `redact_terminal_output` | `redact.py:1195` | Terminal-output redaction entry point |
| `register_redaction_patterns` | `redact.py:1336` | Extension point for registering additional patterns |
| `RedactingFormatter` | `redact.py:1378` | Logging formatter that redacts records |
| `required` | `privacy_guard.py:52` | Reads whether required privacy-guard mode is in effect |
| `protect_request` | `privacy_guard.py:132` | Required-mode request protection entry point |
| `transform_required_output` | `privacy_guard.py:165` | Required-mode output transform entry point |
| `protect_tool` | `privacy_guard.py:175` | Required-mode tool-call protection entry point |
| `protect_native_request` | `privacy_guard.py:214` | Native-request protection entry point |

Defaults on the pin (not Nebula settings):

- `require_privacy_guard=False` — required mode is off unless configured.
- `redact_secrets=True` — native secret redaction is on by default.
- `privacy.redact_pii=False` — native PII redaction is off by default.

Host rule: a plugin may over-redact relative to these built-ins; it must never
weaken, bypass, or disable them. Feature policy and UI stay in the plugin;
host enforcement and lifecycle belong in the Hermes core fork. Do not duplicate
a security boundary in both places, and never weaken a privacy gate to hide a
migration or test failure.

## 2. Nebula vs native — differentiation

| Area | Hermes native @ pin | Nebula (this plugin) |
|---|---|---|
| Masking form | Irreversible: `mask_secret` truncates display (6-prefix / 4-suffix, floor 18); redacted text cannot be restored | Reversible per-session `<HG:nonce:hex24>` tokens with referential consistency: the same value maps to the same token within a session, in process memory only. Restoration is allowed only into documented local path tool slots (`read_file`, `write_file`, `patch`, `search_files`) for exact known PII/path tokens. `SECRET`-kind values never restore. Shell, URLs, messages, and delegate goals are blocked, not interpolated. Native Hermes output redaction runs before allowed CLI restoration. |
| Indonesian PII | Phone coverage is international/Signal form only (`_SIGNAL_PHONE_RE:569`) | Adds ID PII: NIK/KTP, NPWP, alamat (address), and `+62`/`62`/`08` phone forms. See §4 for the new gating on bare numbers and bounded phone digits. |
| Prose credential labels | Field-oriented detectors (`_JSON_FIELD_RE`, `_ENV_ASSIGN_RE`, `_CFG_DOTTED_RE`, `is_secret_field_name`) | Adds prose parenthetical credential labels in `_patterns.py` (shared with `output_redact.py`), so a label written as prose is treated as a field/label, not only as a single unbroken token. Labeled masking is unchanged by the §4 reductions. |
| Required mode | `require_privacy_guard=False` by default; `privacy_guard.py` `required()` / `protect_*` entry points exist on the pin | Required mode is fail-closed deny + rollback + review queue: when policy cannot sanitize, the request is denied before egress, staged masking from that request is rolled back so a denial does not consume session budget, and candidates go to a human-audit review queue (0600 JSONL in a 0700 directory, one row per rule+value with rule, kind, and one context line, capped at 200 rows / 512 KB, TTL 168h by default). Optional mode masks but does not deny. |
| Path visibility | No session work-root concept in native redaction | Work-root path visibility: `_visible_path` (`guard.py:144`) keeps paths under learned session work roots readable; only a path outside those roots is masked, as one bounded span. |
| Use of native detectors | — | Nebula consumes the native detector at runtime where the host provides it: `_PREFIX_RE` imported in `guard.py:399` and `redact_sensitive_text` in `output_redact.py:51`. The local `TOKEN_SHAPES` (`_credentials.py:21`) is a subset fallback for standalone/no-host use only; a host that renames or reshapes `_PREFIX_RE` degrades to the plugin's own rules and masking continues. |

Not covered (mirrors `plugins/nebula/AGENTS.md`): this is not a process-wide
network firewall. It does not cover direct tool/service traffic, MCP,
TTS/STT, media generation, unknown secret encodings, persisted prompts,
UI/logs, or unsupported provider transports. Stock Hermes is not equivalent
mandatory protection; required mode needs the pinned core above.

## 3. Internet sources consulted

Only ideas were taken from these sources; no third-party code is vendored
(see §5). License column is the upstream license of the referenced project/docs.

| Source | What it offers | License | Adopted / skipped + why |
|---|---|---|---|
| Presidio — https://data-privacy-stack.github.io/presidio/ | Scored recognizers with context enhancement and checksum validation, operators, allow-list, decision trace | MIT | **Adopted:** checksum/context gating idea (see §4a). Not vendored: no new dependency (see §5). |
| Gitleaks — https://github.com/gitleaks/gitleaks | Entropy floors, keyword prefilter, three-scope allowlists, decode-depth handling, required composite rules | MIT | **Adopted in spirit:** allowlist/placeholder handling only. **Skipped:** decode-then-detect and composite-required rules — ponytail scope, see §5. |
| TruffleHog — https://github.com/trufflesecurity/trufflehog | Live verification of candidate secrets against the issuer | AGPL-3.0 — do not copy code | **Skipped (code):** license and offline-plugin constraint. **Noted only:** triage-tier idea; an offline plugin cannot verify a secret live (see §5). |
| Yelp detect-secrets — https://github.com/Yelp/detect-secrets | Baseline grandfathering, heuristic filters (UUID / templated / sequential values) | Apache-2.0 | **Adopted in spirit:** likely-id exclusion — values that read as ordinary identifiers/structure are not treated as secrets without more evidence (see §4c). No baseline file is introduced. |
| GitHub secret scanning — https://docs.github.com/en/code-security/secret-scanning/introduction/about-secret-scanning | Validity checks, partner patterns | Proprietary documentation | **Idea only:** validity-check framing. Nothing copied; no partner-pattern table vendored. |
| NIST SP 800-122 — https://csrc.nist.gov/pubs/sp/800/122/final | Context-based classification tiers for PII | Public NIST publication | **Adopted as framing:** classify by context, not by shape alone — the basis for §4a's context window. No code taken. |
| OWASP Logging Cheat Sheet — https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html | Never-log list, de-identification menu | OWASP Cheat Sheet Series (CC BY-SA 4.0) | **Adopted as checklist framing:** never-log / de-identify categories informing what the guard withholds. No text copied into runtime behavior beyond Nebula's own rules. |

## 4. New false-positive reductions (implemented, not E2E-proven)

Status: behavior implemented in `guard.py`, covered by unit tests
(`tests/test_false_positive_reductions.py`), **not E2E-proven**. Do not
describe these rows as "Proven" until a pinned-host E2E passes.

Motivating evidence (counts only, not proof each occurrence was a false
positive): local profile sessions showed `[GUARD_WITHHELD]` 4214 occurrences
across 31 files. The count motivates trimming over-withholding; it does not
establish that every withheld span was benign.

Post-fix A/B replay (old HEAD `guard.py` vs new, identical inputs, offline):
dense 3000-line log (151718 chars) went from whole-text `MARKER` with
0/2998 benign lines preserved to 2998/2998 preserved with the phone/email
lines still masked; oversize prose 0/200 → 200/200; real-secret control
(api_key/Bearer/Luhn card/password) 0 leaks in both. On 10319 strings from
real session files: 0 newly withheld, 0 newly masked, 6 previously masked
now pass. Pinned-host E2E @`9a85916…`: HEAD verified exact in every run and
all 15 tests passed at least once across runs, but no single clean full pass
(host-load timeouts at the harness 100s limit) — still not "Proven". Per-file
rerun under load 9→25: `test_support_environment.py` (2 passed) and
`test_loopback_provider.py` (1 passed) clean; `test_angle_placeholder_wire.py`
and `test_privacy_wire.py` failed only on 100s subprocess timeouts (plus one
probe-no-request knock-on), zero masking-logic assertions reached.

Reductions:

a. **Checksum/context-gated bare numbers.** A bare long number (no label) is
   masked only when it passes a Luhn checksum, matches NIK date-structure, or
   sits in a PII context window (near words such as `nik`, `ktp`, `kartu`,
   `rekening`, `card`, …). Labeled field/label masking is unchanged. Known
   tradeoff (documented false-negative tradeoff): an unlabeled,
   non-checksum-bearing account number in prose now stays unmasked.
b. **Bounded phone digits.** Phone digit counts are bounded: `62` form
   11–14 digits; `08` form 10–13 digits with the third digit nonzero. This
   replaces the looser shape-only matching that caught ordinary long numbers.
c. **Dict keys withheld on SECRET/PII spans.** A dict is withheld whole when
   any key carries a `SECRET` or `PII` span (e.g. an email or phone key copied
   verbatim); PATH-only key spans are allowed, so a PATH-shaped data key no
   longer causes a whole dict to be withheld. `STRUCTURE`-set values (control fields such as `role`,
   `type`, `id`, `name`, `model`) keep any-span withholding — after (a),
   benign long digit ids produce no span, while a PII/SECRET value smuggled
   into a control field still withholds.
d. **Bounded PATH spans.** A PATH span stops before an `and`/`or`-like
   continuation token; the span continues only across file-like segments,
   dir-slash joins, `./`, or `../`. A path no longer swallows the rest of
   its line.
e. **Per-line containment for oversize/dense text.** For oversize text,
   span-cap hits, and `@`-flood inputs, containment is per line: a dense line
   is withheld and the remaining lines are masked normally. Scope: per-line
   applies to `\n`-terminated lines (`\r`-only text has no `\n` and is
   withheld whole); the PEM gate is normalized (case-insensitive, tolerates
   a header split across lines). Fail-closed exceptions: text containing a
   PEM block, single-line oversize text, and text over 4096 lines (per-line
   cost would break the scan budget) are still withheld whole.

## 5. Skipped deliberately

| Skipped | Why (one line) | Upgrade trigger |
|---|---|---|
| New dependency (Presidio / Gitleaks not vendored) | Offline plugin, small surface: reimplementing the two adopted ideas in `guard.py` is cheaper than a dependency tree | A recognizer class shows up that local rules misclassify repeatedly in unit tests |
| Live verification calls (TruffleHog-style) | Offline plugin cannot verify a candidate against its issuer, and egress for verification would itself leak the candidate | A local, credential-free verification path exists and is covered by E2E |
| Decode-then-detect recursion (Gitleaks decode-depth) | Unbounded decode recursion on hostile input; ponytail scope | Base64/hex-wrapped credential cases appear in adversarial unit tests |
| Inline allowlist comments | A comment in user content must not be able to opt a value out of masking | A markup-aware, host-attested allowlist channel exists and is E2E-covered |
