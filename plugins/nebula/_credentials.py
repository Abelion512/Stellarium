"""Generic credential detection for outbound LLM requests.

Two ideas, both bounded (no nested unbounded quantifiers, linear scans):

1. Vendor token shapes with a fixed public prefix (``hf_``, ``AIza``, ``npm_`` ...).
2. Field names: ``<anything>_API_KEY``, ``api-key``, ``apiKey``, ``clientSecret``,
   ``SOME_PROVIDER_TOKEN`` and so on. The name is normalised (case, ``_``/``-``/``.``,
   camelCase) and only the VALUE is masked; the field name and the surrounding text stay.

No provider list is needed for (2). Names are split into segments, and a name is a
credential when a segment (or segment pair such as ``api`` + ``key``) says so.
"""

from __future__ import annotations

import re
from urllib.parse import unquote

# ── 1. Fixed-prefix token shapes (public formats) ────────────────────────
# Prefix is literal, the body length floor keeps prose like "hf_x" from matching.
TOKEN_SHAPES = re.compile(
    r"\b(?:"
    r"sk-or-v1-[A-Za-z0-9]{20,}"            # OpenRouter
    r"|sk-ant-[A-Za-z0-9_\-]{20,}"          # Anthropic
    r"|sk-proj-[A-Za-z0-9_\-]{20,}"         # OpenAI project keys
    r"|sk-[A-Za-z0-9_\-]{20,}"              # generic sk- keys
    r"|sk_live_[A-Za-z0-9_\-]{16,}"         # Stripe secret live keys (pk_live_ is public)
    r"|[sp]k-lf-[A-Za-z0-9\-]{16,}"         # Langfuse secret/public key
    r"|hf_[A-Za-z0-9]{30,}"                 # Hugging Face
    r"|AIza[0-9A-Za-z_\-]{35}"              # Google API key
    r"|GOCSPX-[A-Za-z0-9_\-]{20,}"          # Google OAuth client secret
    r"|ya29\.[A-Za-z0-9_\-]{20,}"           # Google OAuth access token
    r"|gh[pousr]_[A-Za-z0-9]{20,}"          # GitHub tokens
    r"|github_pat_[A-Za-z0-9_]{20,}"        # GitHub fine-grained token
    r"|ntn_[A-Za-z0-9]{30,}"                # Notion
    r"|npm_[A-Za-z0-9]{36}"                 # npm
    r"|tvly-[A-Za-z0-9_\-]{16,}"            # Tavily
    r"|fc-[A-Za-z0-9]{20,}"                 # Firecrawl
    r"|pcsk_[A-Za-z0-9_]{20,}"              # Pinecone
    r"|apify_api_[A-Za-z0-9]{20,}"          # Apify
    r"|ctx7sk-[A-Za-z0-9_\-]{10,}"          # Context7
    r"|m0-[A-Za-z0-9]{20,}"                 # Mem0
    r"|sb_(?:secret|publishable)_[A-Za-z0-9_\-]{16,}"  # Supabase
    r"|xox[abprs]-[A-Za-z0-9\-]{10,}"       # Slack
    r"|AKIA[0-9A-Z]{16}"                    # AWS access key id
    r"|eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"  # JWT (Supabase keys etc.)
    r")(?![A-Za-z0-9])"
)
# Telegram bot token: 8-10 digits, colon, 35 chars. Discord bot token: three dot parts.
TELEGRAM_TOKEN = re.compile(r"\b\d{8,10}:[A-Za-z0-9_\-]{35}\b")
DISCORD_TOKEN = re.compile(r"\b[MNO][A-Za-z0-9_\-]{23,25}\.[A-Za-z0-9_\-]{6}\.[A-Za-z0-9_\-]{27,}\b")

# ── 2. Field-name driven masking ─────────────────────────────────────────
# name, separator (quotes allowed so JSON/headers/query/env/CLI all fit), value.
# Name is bounded to 64 chars; the value excludes whitespace and delimiters.
# Name is atomic (?>...): separator chars are disjoint from name chars and the
# name can never bind to sep's "%3D" prefix, so shortening the name can never
# enable a match — a failed position fails once, not once per name length.
# A label is one word, or up to three words joined by a single space ("API key");
# a word may carry a slash ("api/key"). The classifier decides: a spaced or slashed
# name is a field only when every word is known vocabulary, so a sentence such as
# "the secret" can never become a label.
_WORD = r"[A-Za-z](?:[A-Za-z0-9_.\-/]|%(?:25)?(?:5[Ff]|2[DdEe])){1,63}"  # %5F / %2D / %2E: URL-encoded _ - .
_NAME = rf"(?>{_WORD}(?:[ \t]+{_WORD}){{0,2}})"
_VALUE = (r"(?:\"[^\"\n]*\"|'[^'\n]*'"  # quoted scalar: whole, spaces and length included
          r"|\$\{[^}]*\}[^\s\"',;&<>{}\[\]()]*"  # env ref (complete ones skip in _mask_scalar)
          r"|<[^<>\n]*>|\[[^\[\]\n]*\]"  # <secret> / [secret]; placeholders stay via _looks_like_reference
          r"|[^\s\"',;&<>{}\[\]()/$=][^\s\"',;&<>{}\[\]()]*)")
_ASSIGN = re.compile(
    rf"(?P<name>{_NAME})"
    r"(?P<sep>[\"']?[*`]{0,3}\??[ \t]*(?:[:=]|%3[DdAa]|[：＝])[ \t]*)"  # *` : markdown emphasis (up to ***); ：＝ IME
    rf"(?P<value>{_VALUE})"
)
# Line-start "NAME: several words" / "NAME=several words" (.env, YAML, prose notes): whole rest of the line.
_LINE = re.compile(
    rf"(?m)^(?P<name>[ \t]*(?:export[ \t]+|-[ \t]+)?(?P<n>{_NAME})[ \t]*[:=：＝][ \t]*)(?P<value>[^\n\"']{{1,200}})$"
)
# CLI flags: --password hunter2, --api-key=abc, --password "my pass phrase".
_FLAG = re.compile(
    r"(?P<name>--[A-Za-z][A-Za-z0-9\-]{1,40})(?P<sep>[ =])(?P<value>\"[^\"\n]{1,512}\"|'[^'\n]{1,512}'"
    r"|\$\{[^}]*\}[^\s\"',;&<>{}\[\]()]*"
    r"|[^\s\"',;&<>{}\[\]()-][^\s\"',;&<>{}\[\]()]*)"
)

# Whole header/command forms the field matcher cannot see: a cookie header value,
# curl basic auth, and "Your API key is <value>" written as a sentence.
_COOKIE_HEADER = re.compile(r"(?im)^(?P<head>(?:Cookie|Set-Cookie)[ \t]*:[ \t]*)(?P<value>[^\r\n]+)")
# curl basic auth: scanned per line in one pass. The old single regex retried a lazy
# "[^\n]*?" scan from every "curl" word, so a long line of curl words with no -u cost
# quadratic time in user-controlled text.
_CURL_FLAG = re.compile(r"[ \t]-u[ \t]+", re.IGNORECASE)  # curl also takes -U (proxy-user)
# An authorization value is a credential even without a scheme; the scheme stays so the
# header still reads as auth. A documentation placeholder is left alone.
_AUTH_HEADER = re.compile(
    r"(?im)^(?P<head>(?:proxy-)?authorization[ \t]*:[ \t]*)(?P<scheme>[A-Za-z]+[ \t]+)?(?P<value>[^\r\n]+)")
# Only these read as a scheme; any other first word is part of the credential, so a
# scheme-less "Authorization: opaque <token>" cannot keep its first word visible.
_AUTH_SCHEMES = frozenset({
    "basic", "bearer", "digest", "hoba", "mutual", "negotiate", "ntlm", "oauth",
    "scram-sha-1", "scram-sha-256", "vapid", "aws4-hmac-sha256", "apikey", "sso-key",
    "token", "bot", "jwt", "saml",
})
_NAME_PLAIN = rf"{_WORD}(?:[ \t]+{_WORD}){{0,2}}"  # same shape, backtracking allowed: "API key" before "is"
SENTENCE_ASSIGN = re.compile(
    rf"(?P<name>{_NAME_PLAIN})(?P<sep>[ \t]+is[ \t]+)(?P<value>{_VALUE})",
    re.IGNORECASE,
)
# Same shape as SENTENCE_ASSIGN's separator, so the prefilter never drops a form the
# matcher accepts ("IS", tab-separated).
_SENTENCE_HINT = re.compile(r"[ \t]is[ \t]", re.IGNORECASE)

_SPLIT = re.compile(r"[_.\-]+")

# Segments that mean "secret value" on their own (after lowercasing).
_SECRET_SEG = re.compile(
    r"^(?:\w*(?:pass|passw|passwd|password|passwords|pwd|passphrase)|\w*token|\w*secrets?|"
    r"credential|credentials|apikey|accesskey|privatekey|secretkey|authkey|bearer|"
    r"\w*sessionid|\w*signature)$"
)
_NOT_SECRET = {"bypass", "compass", "surpass", "trespass", "overpass", "underpass", "tokenizer",
               "tokenize", "secretary", "mypass"}
# "key" alone is too common (dict keys), so it needs one of these before it.
_KEY_PREFIX = {"api", "secret", "private", "access", "service", "role", "auth", "encryption", "signing",
               "license", "master", "ssh", "webhook", "session"}
# Identifier-like fields the user asked to mask too (not secrets by themselves).
_ID_PAIRS = {("client", "id"), ("app", "id"), ("public", "key"), ("account", "sid")}
# Plural/measure forms that are counters or limits, not credentials.
_COUNTER_PREV = {"max", "min", "num", "total", "input", "output", "completion", "prompt", "cache",
                 "reasoning", "n"}

# Names that describe a location, size or kind, not the credential itself
# (``token_path``, ``secret_file``, ``api_key_name``, ``token_count``, ``password_policy``).
_NOT_VALUE_LAST = {"path", "file", "filename", "dir", "folder", "name", "label", "type", "env", "var",
                   "header", "prefix", "location", "policy", "mode", "format", "kind",
                   "length", "len", "count", "limit", "usage", "ttl", "expires", "expiry", "required",
                   "enabled", "hint", "manager", "page", "wiki", "docs", "doc"}
_NOT_VALUE_ANY = {"count", "limit", "usage", "ttl", "expires", "expiry", "path", "file"}

# Words that may follow the secret segment and still name the secret itself (secret_key, token_value, ...).
_TAIL_OK = {"key", "value", "val", "str", "string", "text", "hex", "raw", "plain", "v1", "v2", "primary", "secondary", "word"}
_CODE_WORDS = {"none", "str", "bool", "int", "float", "dict", "list", "bytes", "any", "optional", "callable",
               "self", "cls", "true", "false", "null", "undefined", "nil"}
_SNAKE = re.compile(r"^_*[a-z]+(?:_[a-z]+)+_*$")
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_DOTTED = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+$")
_PASS_FAMILY = re.compile(r"(?:pass|passw|passwd|password|passwords|pwd|passphrase)$")
_PATH_VALUE = re.compile(r"^(?:\.{0,2}/|~/|[A-Za-z]:\\)[\w./\\ -]+$")

_TYPE_WORDS = frozenset({"string", "number", "integer", "boolean", "object", "array", "null", "none", "true",
                         "false", "secret", "required", "yes", "no", "on", "off", "n/a", "unset", "empty", "optional", "str", "bool", "int"})
_PEM = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----[\s\S]*?(?:-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----|\Z)")
_PLACEHOLDER_START = ("[REDACTED", "${", "$(", "{{", "%(", "***", "xxx", "your_", "your-", "changeme")
# A documentation placeholder, not a bare '<' prefix: the whole value is an
# enclosed angle-bracket token with a descriptive (letters-only) body, e.g.
# <your-api-key>, <token>, <api-key>, <...>. A real secret that merely starts
# with '<' (no closing '>', digits/spaces inside, trailing characters) is not
# a placeholder and must be masked.
_ANGLE_PLACEHOLDER = re.compile(r"<(?:your[-_][^<>\s]+|\.\.\.|[A-Za-z]+(?:[-_][A-Za-z]+)*)>")
_BRACKET_PLACEHOLDER = re.compile(r"\[(?:[A-Z][A-Z0-9_\-]{2,}|\.\.\.)\]")


# Case is not a reliable word boundary: paSsWOrD and CoMPASs must not
# gain a new meaning. Recognize the existing bounded field vocabulary instead.
_FIELD_WORDS = frozenset(
    _NOT_VALUE_LAST | _NOT_VALUE_ANY | _COUNTER_PREV | _TAIL_OK | _KEY_PREFIX
    | _NOT_SECRET | {"client", "app", "public", "account", "id", "sid", "email", "per",
                     "pass", "passw", "passwd", "password", "passwords", "pwd",
                     "passphrase", "token", "tokens", "secret", "secrets",
                     "credential", "credentials", "bearer", "session", "sessionid",
                     "signature"}
)
_FIELD_WORD_ORDER = tuple(sorted(_FIELD_WORDS - {"filename"},
                                 key=lambda word: (word in {"tokens", "secrets", "passwords"}, -len(word), word)))

_FIELD_BY_INITIAL = {ch: tuple(w for w in _FIELD_WORD_ORDER if w[0] == ch)
                     for ch in {w[0] for w in _FIELD_WORD_ORDER}}

def _segments(name: str) -> list[str]:
    parts: list[str] = []
    for chunk in _SPLIT.split(name.lower()):
        if not chunk:
            continue
        if len(chunk) > 128:
            parts.append(chunk)
            continue
        # Whole-word exceptions must win over shorter credential suffixes.
        if chunk in _NOT_SECRET or chunk in _FIELD_WORDS:
            parts.append(chunk)
            continue
        # Prefer a complete vocabulary parse over a greedy prefix: tokenSecret
        # is token + secret, not tokens + an unknown "ecret" suffix.
        parsed: dict[int, list[str]] = {len(chunk): []}
        for index in range(len(chunk) - 1, -1, -1):
            for word in _FIELD_BY_INITIAL.get(chunk[index], ()):
                end = index + len(word)
                if chunk.startswith(word, index) and end in parsed:
                    parsed[index] = [word, *parsed[end]]
                    break
        if 0 in parsed:
            parts.extend(parsed[0])
            continue
        # An unknown vendor prefix may precede known semantic words.
        offset = next((index for index in range(1, len(chunk)) if index in parsed), None)
        if offset is not None and not any(chunk.startswith(word) for word in _FIELD_BY_INITIAL.get(chunk[0], ())):
            parts.extend([chunk[:offset], *parsed[offset]])
        else:
            # Preserve recognized words around unknown vendor text too.
            while chunk:
                word = next((word for word in _FIELD_BY_INITIAL.get(chunk[0], ()) if chunk.startswith(word)), None)
                if word is not None:
                    parts.append(word)
                    chunk = chunk[len(word):]
                    continue
                offset = next((index for index in range(1, len(chunk))
                               if any(chunk.startswith(word, index) for word in _FIELD_BY_INITIAL.get(chunk[index], ()))), None)
                if offset is None:
                    parts.append(chunk)
                    break
                parts.append(chunk[:offset])
                chunk = chunk[offset:]

    return parts


def classify_field(name: str) -> str | None:
    """Return "SECRET", "IDENTIFIER" or None for a field/variable name."""
    # A name written as prose ("API key", "api/key") is a field only when every
    # word is known vocabulary. Otherwise it is a sentence or a path segment and
    # whatever follows it is ordinary text, not a credential value.
    if " " in name or "\t" in name or "/" in name:
        words = [word for word in re.split(r"[ \t/]+", name) if word]
        if not words or not all(word.lower() in _FIELD_WORDS for word in words):
            return None
    # Case-insensitive delimited vocabulary before semantic segmentation.
    literal = [p.lower() for p in _SPLIT.split(name) if p]
    if literal and literal[-1] not in _NOT_VALUE_LAST and not _NOT_VALUE_ANY.intersection(literal):
        if any(a == "api" and b == "key" for a,b in zip(literal,literal[1:])):
            return "SECRET"
    segs = _segments(name)
    if not segs or segs[-1] in _NOT_VALUE_LAST or _NOT_VALUE_ANY.intersection(segs):
        return None
    for i, seg in enumerate(segs):
        if seg in _NOT_SECRET:
            continue
        if (_SECRET_SEG.match(seg) and not (i and segs[i - 1] in _COUNTER_PREV and seg == "token")
                and not (i and segs[i - 1] == "per")
                and all(t in _TAIL_OK or t.isdigit() for t in segs[i + 1:])):
            return "SECRET"
        if seg == "key" and i and _KEY_PREFIX.intersection(segs[:i]):
            return "SECRET"
        if i and (segs[i - 1], seg) in _ID_PAIRS:
            return "IDENTIFIER"
        if seg == "email" and len(segs) > 1:  # pass_email, lms_email, apppass_email ...
            return "IDENTIFIER"
    # glued forms: apikey, clientid, appid, publickey
    joined = "".join(segs)
    if joined in ("clientid", "appid", "publickey"):
        return "IDENTIFIER"
    return None


def _plain_url(value: str) -> bool:
    """A public-looking URL (no query, userinfo, fragment, and a short path) is not a secret."""
    if not value.startswith(("http://", "https://")):
        return False
    if any(c in value for c in "?@#"):
        return False
    return value.split("://", 1)[1].count("/") <= 3


def _looks_like_reference(value: str) -> bool:
    low = value.lower()
    if low in _TYPE_WORDS or low.startswith(_PLACEHOLDER_START) or bool(_PATH_VALUE.match(value)) or _plain_url(value):
        return True
    stripped = value.strip()
    if stripped.startswith("<") and _ANGLE_PLACEHOLDER.fullmatch(stripped):
        return True
    # "[YOUR_API_KEY]" is documentation; a mixed-case bracket value is still a credential.
    return bool(_BRACKET_PLACEHOLDER.fullmatch(stripped))


# A sentence value that is a plain English word is prose, not a credential: the label
# alone must not make "the password is wrong" a secret. Case is not what makes a value
# secret, so a lowercase-only value is masked unless it is one of these words.
_PROSE_VALUES = frozenset("""
invalid valid wrong correct incorrect expired rotating rotated required optional mandatory
missing hidden unknown secret private public empty blank enabled disabled changed updated
stored kept shared leaked exposed safe unsafe secure insecure strong weak sensitive
case-sensitive different same still only already never always deprecated unsupported
configured defined documented listed provided generated created deleted removed present
absent available unavailable supported needed used unused given taken broken fixed working
failing that this there here what when where which who why how
""".split())


def _secret_shaped(value: str) -> bool:
    """A value that reads as a secret, not as an English word: "hunter2" yes, "invalid" no."""
    core = value.strip("\"'")
    if len(core) < 6:
        return False
    if any(char.isdigit() or char.isupper() for char in core):
        return True
    return core.lower() not in _PROSE_VALUES


_REDACTED_COMPLETE = frozenset({
    "[REDACTED]", "[REDACTED]_SECRET_FIELD", "[REDACTED]_ID_FIELD", "[REDACTED]_TOKEN",
    "[REDACTED]_TELEGRAM_TOKEN", "[REDACTED]_DISCORD_TOKEN", "[REDACTED]_PRIVATE_KEY",
})
_HG_TOKEN = re.compile(r"<HG:[0-9a-f]{24}:[0-9a-f]{24}>")
_ENV_REF = re.compile(r"\$\{[^}]*\}")
_SCHEMA_TYPES = frozenset({"string", "number", "integer", "boolean", "object", "array"})
_SCHEMA_PATH_KEYS = frozenset({"input_schema", "parameters", "parametersJsonSchema", "functionDeclarations", "schema"})
_SCHEMA_CONTAINER_KEYS = frozenset({"function", "input_schema", "parameters", "parametersJsonSchema", "functionDeclarations"})


def _is_schema_path(path) -> bool:
    """True inside an actual tool-schema definition (tools[i] container or schema key)."""
    if any(isinstance(part, str) and part in _SCHEMA_PATH_KEYS for part in path):
        return True
    return (len(path) >= 3 and path[0] == "tools" and isinstance(path[1], int)
            and path[2] in _SCHEMA_CONTAINER_KEYS)


def _secret_skip(value: str) -> bool:
    """Only COMPLETE placeholders/env refs/tokens skip a SECRET-labeled value."""
    stripped = value.strip()
    return (not stripped or stripped in _REDACTED_COMPLETE or bool(_ENV_REF.fullmatch(stripped))
            or bool(_HG_TOKEN.fullmatch(stripped)) or bool(_ANGLE_PLACEHOLDER.fullmatch(stripped))
            or bool(_BRACKET_PLACEHOLDER.fullmatch(stripped)))


def _label(kind: str) -> str:
    return "[REDACTED]_SECRET_FIELD" if kind == "SECRET" else "[REDACTED]_ID_FIELD"


def _mask_scalar(name: str, value: str) -> str | None:
    """Replacement for a credential field's value (quotes kept), or None to leave it alone."""
    kind = classify_field(unquote(unquote(name)))
    if kind is None:
        return None
    quote = value[0] if value[0] in "\"'" else ""
    inner = value[1:-1] if quote else value
    if kind == "SECRET":
        if _secret_skip(inner):
            return None
    elif not inner or _looks_like_reference(inner) or inner.startswith("[REDACTED"):
        return None
    if kind != "SECRET" and len(inner) < 4:
        return None
    return f"{quote}{_label(kind)}{quote}"


def _looks_like_code(m: re.Match) -> bool:
    """Unquoted values that are code, not data: ``x = self.key``, ``token = get()``, ``key: str | None``."""
    value = m.group("value")
    if value[0] in "\"'":
        return False
    nxt = m.string[m.end():m.end() + 2]
    value = value.rstrip("`*.…,")  # prose punctuation hugging the value
    if not value or value[0] == "…":
        return True
    low = value.lower()
    if low == m.group("name").lower().split("%")[0] or low in _CODE_WORDS or _DOTTED.match(value):
        return True
    if value[:1] == "=" or nxt[:1] in ("(", ")", "[") or value in ("0", "1"):
        return True
    if nxt[:1] and nxt[:1] in ",}" and _IDENT.match(value) and not any(c.isdigit() for c in value):
        return True  # {"access_token": token}, f(api_key=token)
    if _SNAKE.match(value):  # my_var_name: a variable reference, not a value
        return True
    if "=" in m.group("sep") and m.group("sep")[:1] == " " and _IDENT.match(value) and not any(c.isdigit() for c in value):
        return True  # ``api_key = label``: spaced assignment of a plain word is code
    if ":" in m.group("sep") and nxt[:1] == " " and nxt[1:2].isalpha():
        # Prose after the value is an annotation ("token: foo bar"), but a
        # secret-shaped value followed by prose is still a credential
        # ("API key: Zx9fake1234abcd5678 for testing"): mask the value token.
        return not _secret_shaped(value)
    return False


def _structural_code(m: re.Match) -> bool:
    """Strong code signals that still win over a SECRET label: spaced ``=``
    assignment, calls/indexing, same-name or type-annotation values."""
    value = m.group("value")
    if value[:1] in "\"'":
        return False
    value = value.rstrip("`*.…,")
    if not value or value[0] == "…":
        return True
    if value.lower() == m.group("name").lower().split("%")[0]:
        return True
    if value.lower().startswith(("your_", "your-")):  # documentation placeholder value
        return True
    sep = m.group("sep")
    if sep[:1] == " " and "=" in sep:
        return True
    nxt = m.string[m.end():m.end() + 2]
    if nxt[:1] in ("(", ")", "["):
        return True
    if nxt and nxt[:1] in ",}" and _IDENT.match(value) and not any(c.isdigit() for c in value):
        return True
    if _DOTTED.match(value) and value.startswith(("self.", "cls.")):
        return True
    if ":" in sep and nxt[:1] == " " and nxt[1:2].isalpha() and not _secret_shaped(value):
        return True  # prose after a plain-word value ("the secret: we met at noon")
    if value.lower() in _CODE_WORDS:
        following = m.string[m.end():].lstrip()
        if (following and following[:1] in ("|", "=")) or nxt[:1] in (",", ")"):
            return True
    return False


def _sub_assign(m: re.Match) -> str:
    if classify_field(unquote(unquote(m.group("name")))) == "SECRET" and not _structural_code(m):
        new = _mask_scalar(m.group("name"), m.group("value"))
        return m.group(0) if new is None else f"{m.group('name')}{m.group('sep')}{new}"
    if _looks_like_code(m):
        return m.group(0)
    new = _mask_scalar(m.group("name"), m.group("value"))
    return m.group(0) if new is None else f"{m.group('name')}{m.group('sep')}{new}"


def _sub_cookie(m: re.Match) -> str:
    value = m.group("value").strip()
    if not value or _secret_skip(value):
        return m.group(0)  # a bare value is a credential too, not only a name=value pair
    return f"{m.group('head')}[REDACTED]_SECRET_FIELD"


def _mask_curl_user(text: str) -> tuple[str, int]:
    """Mask the credential after ``curl -u`` on each line, left to right, in one pass.

    Returns (text, changes). A shell-quoted argument carries the same credential as an
    unquoted one, and a line whose first ``curl`` has no ``-u`` after it is finished
    immediately, so the scan stays linear.
    """
    low_text = text.lower()
    if "-u" not in low_text or "curl" not in low_text:
        return text, 0
    out: list[str] = []
    changes = 0
    for line in text.splitlines(keepends=True):
        low = line.lower()
        pos = last = 0
        while True:
            start = low.find("curl", pos)
            if start < 0:
                break
            if start and (low[start - 1].isalnum() or low[start - 1] == "_"):
                pos = start + 4  # "curly", not the command
                continue
            flag = _CURL_FLAG.search(line, start + 4)
            if flag is None:
                break  # no -u to the right of this curl, so none to the right of a later one
            vstart = flag.end()
            if vstart >= len(line):
                break
            quote = line[vstart]
            if quote in "\"'":
                close = line.find(quote, vstart + 1)
                vend = len(line.rstrip("\r\n")) if close < 0 else close + 1
            else:
                vend = vstart
                while vend < len(line) and not line[vend].isspace() and line[vend] not in "\"'":
                    vend += 1
            if vend <= vstart:
                pos = vstart + 1
                continue
            out.append(line[last:vstart])
            out.append("[REDACTED]_SECRET_FIELD")
            changes += 1
            last = pos = vend
        out.append(line[last:])
    return "".join(out), changes


def _sub_auth(m: re.Match) -> str:
    value = m.group("value").strip()
    if not value or _secret_skip(value):
        return m.group(0)
    scheme = (m.group("scheme") or "").strip()
    keep = m.group("scheme") if scheme.lower() in _AUTH_SCHEMES else ""
    return f"{m.group('head')}{keep}[REDACTED]_SECRET_FIELD"


def _scan_sentence(text: str) -> tuple[str, int]:
    """Mask "Your API key is <value>". A rejected name restarts one character in, so the
    label inside "Your API key" is still reached."""
    out: list[str] = []
    pos = last = changes = 0
    while True:
        m = SENTENCE_ASSIGN.search(text, pos)
        if m is None:
            break
        name = m.group("name")
        new = None
        if classify_field(unquote(unquote(name))) == "SECRET" and _secret_shaped(m.group("value")) \
                and not m.group("value").strip().lower().startswith(("your_", "your-")):
            new = _mask_scalar(name, m.group("value"))
        if new is None:
            # A value that cannot be a secret cannot hide a label either: skip it
            # instead of rescanning from the next character (keeps prose linear).
            pos = m.start("name") + 1 if _secret_shaped(m.group("value")) else m.end("value")
            continue
        out.append(text[last:m.start()])
        out.append(f"{name}{m.group('sep')}{new}")
        changes += 1
        pos = last = m.end()
    out.append(text[last:])
    return "".join(out), changes


def _sub_line(m: re.Match) -> str:
    value = m.group("value").rstrip()
    if not _PASS_FAMILY.search(unquote(m.group("n")).lower()) or " " not in value.strip():  # single token: _ASSIGN already decided
        return m.group(0)
    new = _mask_scalar(m.group("n"), value.strip())
    return m.group(0) if new is None else f"{m.group('name')}{new}"


def _sub_flag(m: re.Match) -> str:
    if classify_field(m.group("name").lstrip("-")) != "SECRET":
        return m.group(0)
    new = _mask_scalar(m.group("name").lstrip("-"), m.group("value"))
    return m.group(0) if new is None else f"{m.group('name')}{m.group('sep')}{new}"


def _scan_assign(text: str) -> tuple[str, int]:
    """Like ``_ASSIGN.sub`` but a rejected match does not swallow its value: ``out: password: x`` still
    reaches the inner ``password: x`` (non-overlapping matching would skip it)."""
    out: list[str] = []
    pos = last = changes = 0
    while True:
        m = _ASSIGN.search(text, pos)
        if m is None:
            break
        new = _sub_assign(m)
        if new == m.group(0):
            # A rejected multi-word name must not swallow a label inside it:
            # "the api key: x" still reaches "api key: x".
            name = m.group("name")
            inside = " " in name or "\t" in name or "/" in name
            pos = max(m.start("name") + 1 if inside else m.start("value"), m.start() + 1)
            continue
        out.append(text[last:m.start()])
        out.append(new)
        changes += 1
        pos = last = m.end()
    out.append(text[last:])
    return "".join(out), changes


def _replace_changed(pattern, replace, text: str) -> tuple[str, int]:
    """Count replacements, not marker text that may already occur in input."""
    changes = 0

    def counted(match):
        nonlocal changes
        replacement = replace(match)
        changes += replacement != match.group(0)
        return replacement

    return pattern.sub(counted, text), changes


def mask_credentials(text: str) -> tuple[str, int]:
    """Mask vendor token shapes and credential field VALUES. Returns (text, changes)."""
    changes = 0
    for pattern, label in ((TOKEN_SHAPES, "TOKEN"), (TELEGRAM_TOKEN, "TELEGRAM_TOKEN"),
                           (DISCORD_TOKEN, "DISCORD_TOKEN")):
        text, n = pattern.subn(f"[REDACTED]_{label}", text)
        changes += n
    if "-----BEGIN" in text:
        text, n = _PEM.subn("[REDACTED]_PRIVATE_KEY", text)
        changes += n
    if "cookie" in text.lower():
        text, n = _replace_changed(_COOKIE_HEADER, _sub_cookie, text)
        changes += n
    if "authorization" in text.lower():
        text, n = _replace_changed(_AUTH_HEADER, _sub_auth, text)
        changes += n
    if "curl" in text.lower():
        text, n = _mask_curl_user(text)
        changes += n
    if ":" in text or "=" in text or "%3" in text or "：" in text or "＝" in text:
        text, n = _replace_changed(_LINE, _sub_line, text)
        changes += n
        text, n = _scan_assign(text)
        changes += n
    if _SENTENCE_HINT.search(text):
        text, n = _scan_sentence(text)
        changes += n
    if "--" in text:
        text, n = _replace_changed(_FLAG, _sub_flag, text)
        changes += n
    return text, changes


_AUTH_KEYS = frozenset({"authorization", "proxy-authorization"})


def mask_value_for_key(key: str, value, schema: bool = False) -> tuple[str, int]:
    """Structured data: the field name is a separate dict key, so decide by key. (value, changes)."""
    if isinstance(value, bool) or value is None:
        return value, 0
    if isinstance(value, (int, float)):
        if isinstance(key, str) and (key.lower() in _AUTH_KEYS or classify_field(key) == "SECRET"):
            return "[REDACTED]_SECRET_FIELD", 1
        return value, 0
    if not isinstance(value, str) or not value:
        return value, 0
    low = key.lower()
    if low in _AUTH_KEYS:
        if _secret_skip(value):
            return value, 0
        scheme, _, rest = value.partition(" ")
        if rest and rest.strip() not in _REDACTED_COMPLETE:
            keep = f"{scheme} " if scheme.lower() in _AUTH_SCHEMES else ""
            return f"{keep}[REDACTED]_SECRET_FIELD", 1
        return (value, 0) if rest else ("[REDACTED]_SECRET_FIELD", 1)
    kind = classify_field(key)
    if kind is None:
        return value, 0
    if kind == "SECRET":
        # Schema type shorthand is structure only inside a schema definition.
        if _secret_skip(value) or (schema and value.strip().lower() in _SCHEMA_TYPES):
            return value, 0
        return "[REDACTED]_SECRET_FIELD", 1
    if _looks_like_reference(value):
        return value, 0
    return "[REDACTED]_ID_FIELD", 1
