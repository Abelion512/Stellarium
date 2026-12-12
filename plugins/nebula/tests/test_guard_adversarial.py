"""Deterministic adversarial privacy regressions for the required Guard boundary.

All values are synthetic. The generated matrix tests name/case/separator mutations
against the actual pre-egress policy, not just the legacy masking helper.
"""
import json
import random

import pytest

from nebula.guard import Guard, MARKER, TOKEN
from nebula import _credentials as cred
from nebula import pii_middleware as pii

CANARY = "SyntheticPrivacyCanaryZ9x7Q5v3"
EMAIL = "privacy.user@example.test"
PHONE = "0812-3456-7890"
NIK = "3174051203990001"
PRIVATE_PATH = "/home/e2e-user/private-fixture.txt"


def request_for(content):
    return {"model": "synthetic-privacy-model", "messages": [{"role": "user", "content": content}]}


def decision_json(result):
    if result.get("allow") is True:
        return json.dumps(result["request"], ensure_ascii=False)
    return json.dumps(result, ensure_ascii=False)


def generated_mutations():
    """Yield a repeatable matrix of casing, separators, encoding, and payload syntax."""
    rng = random.Random(0x2800)
    names = (
        "api_key",
        "openai_api_key",
        "client_secret",
        "provider_token",
        "database_password",
        "thirdparty_api_key",
        "authorization",
        "HF_TOKEN",
    )
    for index in range(256):
        name = rng.choice(names)
        name = "".join(
            ch.upper() if ch.isalpha() and rng.getrandbits(1) else ch.lower()
            for ch in name
        )
        if rng.random() < 0.20:
            name = name.replace("_", "%5F")
        style = rng.randrange(6)
        if style == 0:
            text = f"{name}={CANARY}"
        elif style == 1:
            text = f"{name}: {CANARY}"
        elif style == 2:
            text = f'"{name}": "{CANARY}"'
        elif style == 3:
            text = f"export {name}='{CANARY}'"
        elif style == 4:
            text = f"--{name.replace('_', '-')} {CANARY}"
        else:
            text = f"{name}%3D{CANARY}"
        yield f"mutation-{index:03d}", text


@pytest.mark.parametrize(
    ("case_id", "text"),
    list(generated_mutations()),
    ids=lambda value: value if isinstance(value, str) and value.startswith("mutation-") else None,
)
def test_generated_field_mutations_are_masked_before_egress(case_id, text):
    result = Guard().required_policy(
        "request", request=request_for(text), session_id=case_id
    )
    assert result.get("allow") is True, (case_id, result)
    wire = decision_json(result)
    assert CANARY not in wire, (case_id, text, wire)


@pytest.mark.parametrize(
    "text",
    [
        f"email {EMAIL}",
        f"phone {PHONE}",
        f"NIK {NIK}",
        f"path {PRIVATE_PATH}",
        f"API_KEY={CANARY}\nlogin value {CANARY}",
        f"Authorization: Bearer {CANARY}",
        f"https://synthetic-user:{CANARY}@db.example.test/private",
        "-----BEGIN PRIVATE KEY-----\nSyntheticPrivateKeyMaterialZ9x7Q5v3\n-----END PRIVATE KEY-----",
        json.dumps({"name": "HF_TOKEN", "value": CANARY, "note": "benign-retained"}),
        json.dumps({"nested": json.dumps({"api_key": CANARY})}),
    ],
)
def test_supported_sensitive_shapes_never_appear_in_policy_result(text):
    values = (CANARY, EMAIL, PHONE, NIK, PRIVATE_PATH, "SyntheticPrivateKeyMaterialZ9x7Q5v3")
    result = Guard().required_policy(
        "request", request=request_for(text), session_id="shape"
    )
    wire = decision_json(result)
    assert all(value not in wire for value in values), (text, result)
    if result.get("allow") is True:
        assert MARKER not in wire


@pytest.mark.parametrize(
    "obfuscated_name",
    [
        "api_\u200bkey",
        "API\u202e_KEY",
        "pass\u2063word",
        "client_se\u200bcret",
        "author\u2066ization",
    ],
)
def test_invisible_unicode_inside_sensitive_assignment_fails_closed(obfuscated_name):
    result = Guard().required_policy(
        "request", request=request_for(f"{obfuscated_name}={CANARY}"), session_id="unicode"
    )
    assert result.get("allow") is False, result
    assert "request" not in result
    assert CANARY not in json.dumps(result, ensure_ascii=False)


def test_invisible_unicode_sensitive_dictionary_key_fails_closed():
    payload = request_for({"api_\u200bkey": CANARY})
    result = Guard().required_policy("request", request=payload, session_id="unicode-key")
    assert result.get("allow") is False, result
    assert CANARY not in json.dumps(result, ensure_ascii=False)


def test_benign_invisible_unicode_without_sensitive_label_is_preserved():
    benign = "A zero-width separator: left\u200bright"
    result = Guard().required_policy(
        "request", request=request_for(benign), session_id="benign-unicode"
    )
    assert result == {"allow": True, "request": request_for(benign)}


def test_structural_auth_material_is_denied_without_echoing_it():
    payload = {
        "model": "synthetic-privacy-model",
        "messages": [{"role": "user", "content": "please summarize this"}],
        "headers": {"Authorization": "Bearer " + CANARY},
    }
    result = Guard().required_policy("request", request=payload, session_id="auth-structure")
    assert result.get("allow") is False, result
    assert "request" not in result
    assert CANARY not in json.dumps(result, ensure_ascii=False)


def test_benign_docs_and_public_urls_remain_unchanged():
    benign = (
        "See https://docs.example.test/guides/api-key-setup. "
        "max_tokens=4096 token_count=1200; this is documentation, not a credential."
    )
    result = Guard().required_policy(
        "request", request=request_for(benign), session_id="benign-docs"
    )
    assert result == {"allow": True, "request": request_for(benign)}


def test_json_sensitive_pair_embedded_in_mixed_text_is_masked():
    secret = "SyntheticMixedJsonCanaryN8q4V2"
    mixed = "\n".join([
        "Please inspect this harmless preface.",
        json.dumps({"name": "HF_TOKEN", "value": secret, "note": "benign-retained"}),
        "Keep this harmless suffix unchanged.",
    ])
    result = Guard().required_policy(
        "request", request=request_for(mixed), session_id="mixed-json-line"
    )
    assert result.get("allow") is True, result
    wire = decision_json(result)
    assert secret not in wire
    assert "Please inspect this harmless preface." in wire
    assert "Keep this harmless suffix unchanged." in wire
    assert "benign-retained" in wire


PATH_SECRET = "/home/u/secret123"


@pytest.mark.parametrize(
    "content",
    [
        {"password": PATH_SECRET},
        json.dumps({"password": PATH_SECRET}),
        f"password: {PATH_SECRET}",
    ],
)
def test_path_valued_password_is_secret_not_restorable_path(content):
    guard = Guard()
    result = guard.required_policy(
        "request", request=request_for(content), session_id="path-secret"
    )
    assert result.get("allow") is True, result
    wire = decision_json(result)
    assert PATH_SECRET not in wire
    entries = list(guard.sessions["path-secret"].entries.values())
    assert entries and all(entry.kind == "SECRET" for entry in entries), entries
    assert any(entry.value == PATH_SECRET for entry in entries)
    token = TOKEN.search(wire)[0]
    restored = guard.tool_request(
        "read_file", {"path": token}, session_id="path-secret"
    )["args"]["path"]
    assert restored == token


@pytest.mark.parametrize(
    ("content", "leak"),
    [
        ("password: alpha_beta_gamma", "alpha_beta_gamma"),
        ("password: alpha.beta.gamma", "alpha.beta.gamma"),
        ("password: secret", "secret"),
        ("password: $ hunter2XYZabc", "hunter2XYZabc"),
        ({"api_key": "https://example.com/abc123XYZ"}, "abc123XYZ"),
        ({"password": "secret"}, "secret"),
        (json.dumps({"api_key": "https://example.com/abc123XYZ"}), "abc123XYZ"),
        (json.dumps({"password": "secret"}), "secret"),
    ],
)
def test_secret_labeled_reference_looking_values_are_masked(content, leak):
    result = Guard().required_policy(
        "request", request=request_for(content), session_id="secret-reference"
    )
    assert result.get("allow") is True, result
    assert leak not in decision_json(result), (content, result)


@pytest.mark.parametrize("name", ["pass_word", "pass-word"])
def test_pass_word_fields_are_secret_and_masked(name):
    assert cred.classify_field(name) == "SECRET"
    guard = Guard()
    for content in (f"{name}: hunter2XYZabc123", {name: "hunter2XYZabc123"}):
        result = guard.required_policy(
            "request", request=request_for(content), session_id="pass-word"
        )
        assert result.get("allow") is True, result
        assert "hunter2XYZabc123" not in decision_json(result), (name, content)


def test_word_count_fields_are_not_secrets():
    for name in ("password_word_count", "secret_word_count", "token_word_count", "word_count"):
        assert cred.classify_field(name) is None, name


@pytest.mark.parametrize(
    "bare",
    [
        "sk-" + "AbC123xYz9QwErTyUiOpAsDfGhJk12",
        "sk_live_" + "AbC123xYz9QwErTyUiOpAsDf",
    ],
)
def test_bare_generic_prefixed_keys_are_masked(bare):
    result = Guard().required_policy(
        "request", request=request_for(f"using {bare} now"), session_id="bare-key"
    )
    assert result.get("allow") is True, result
    assert bare not in decision_json(result)
    masked_text, _ = cred.mask_credentials(f"using {bare} now")
    assert bare not in masked_text


@pytest.mark.parametrize(
    "content",
    [
        "please reuse sessionid=abc123XYZ for this login",
        "JSESSIONID=abc123XYZ; logged in",
        {"sessionid": "abc123XYZ"},
        {"jsessionid": "abc123XYZ"},
        json.dumps({"sessionid": "abc123XYZ"}),
    ],
)
def test_sessionid_material_is_denied_in_required_mode(content):
    result = Guard().required_policy(
        "request", request=request_for(content), session_id="sessionid-material"
    )
    assert result == {"allow": False, "reason": "session_material"}, result
    assert "abc123XYZ" not in json.dumps(result, ensure_ascii=False)


def test_generic_session_id_is_not_session_material():
    assert Guard.session_material({"session_id": "abc123XYZ"}) is False
    result = Guard().required_policy(
        "request",
        request=request_for({"session_id": "proc_12345"}),
        session_id="ordinary-session-id",
    )
    assert result.get("allow") is True, result


def test_short_secret_repeated_later_in_same_message_is_masked():
    guard = Guard()
    result = guard.required_policy(
        "request",
        request=request_for("password: ab1\nab1 again"),
        session_id="short-secret-repeat",
    )
    assert result.get("allow") is True, result
    wire = decision_json(result)
    assert "ab1 again" not in wire
    assert wire.count("<HG:") == 2
    # Non-SECRET short values keep the repeat-rescan skip.
    other = guard.required_policy(
        "request",
        request=request_for("username: a\na cat sat"),
        session_id="short-secret-repeat",
    )
    assert "a cat sat" in decision_json(other)


# ── Round 2 (PR #79 bot findings) ────────────────────────────────────────


@pytest.mark.parametrize(
    ("content", "leak"),
    [
        ({"password": "${TOKEN}hunter2XYZabc"}, "hunter2XYZabc"),
        ({"password": "[REDACTED]_SECRET_FIELDhunter2"}, "hunter2"),
        ('password: "${TOKEN}hunter2XYZabc"', "hunter2XYZabc"),
        ('password: "[REDACTED]_SECRET_FIELDhunter2"', "hunter2"),
    ],
)
def test_secret_placeholder_prefix_with_suffix_credential_is_masked(content, leak):
    result = Guard().required_policy(
        "request", request=request_for(content), session_id="prefix-leak"
    )
    assert result.get("allow") is True, result
    assert leak not in decision_json(result), (content, result)


def test_secret_prefix_suffix_is_masked_in_text_helpers():
    for text in (
        'password: "${TOKEN}hunter2XYZabc"',
        'password: "[REDACTED]_SECRET_FIELDhunter2"',
        "password: ${TOKEN}hunter2XYZabc",
    ):
        masked_text, _ = cred.mask_credentials(text)
        assert "hunter2" not in masked_text, (text, masked_text)
    assert cred.mask_value_for_key("password", "${TOKEN}hunter2XYZabc")[1] == 1
    assert cred.mask_value_for_key("password", "<HG:x>hunter2XYZ")[1] == 1
    # Optional walk masks (required mode denies foreign <HG: before walk).
    out = Guard().request({"m": {"password": "<HG:x>hunter2XYZ"}}, session_id="hg")
    assert "hunter2XYZ" not in json.dumps(out)


def test_foreign_hg_value_still_denied_in_required_mode():
    result = Guard().required_policy(
        "request",
        request=request_for({"password": "<HG:x>hunter2XYZ"}),
        session_id="hg-deny",
    )
    assert result.get("allow") is False, result
    assert "hunter2XYZ" not in json.dumps(result, ensure_ascii=False)


@pytest.mark.parametrize(
    ("content", "marker"),
    [
        ({"password": "${TOKEN}"}, "${TOKEN}"),
        ({"password": "[REDACTED]_SECRET_FIELD"}, "[REDACTED]_SECRET_FIELD"),
        ({"password": "[REDACTED]_ID_FIELD"}, "[REDACTED]_ID_FIELD"),
        ('password: "[REDACTED]_SECRET_FIELD"', "[REDACTED]_SECRET_FIELD"),
    ],
)
def test_complete_placeholder_values_are_not_retokenized(content, marker):
    result = Guard().required_policy(
        "request", request=request_for(content), session_id="complete-placeholder"
    )
    assert result.get("allow") is True, result
    wire = decision_json(result)
    assert marker in wire
    assert "<HG:" not in wire


def test_tool_schema_type_shorthand_preserved_plain_value_masked():
    schema_request = {
        "model": "m",
        "messages": [{"role": "user", "content": "hi"}],
        "tools": [{
            "type": "function",
            "function": {
                "name": "login",
                "parameters": {
                    "type": "object",
                    "properties": {"password": "string", "token": {"type": "string"}},
                },
            },
        }],
    }
    result = Guard().required_policy(
        "request", request=schema_request, session_id="schema-shorthand"
    )
    assert result.get("allow") is True, result
    assert '"password": "string"' in decision_json(result)
    pii_out = pii.pii_middleware(schema_request)
    assert pii_out is None or '"password": "string"' in json.dumps(pii_out["request"])

    plain = Guard().required_policy(
        "request", request=request_for({"password": "string"}), session_id="plain-string"
    )
    assert plain.get("allow") is True, plain
    assert '"string"' not in decision_json(plain)
    assert cred.mask_value_for_key("password", "string")[1] == 1
    pii_plain = pii.pii_middleware({"messages": [{"content": {"password": "string"}}]})
    assert pii_plain is not None and "string" not in json.dumps(pii_plain["request"]).replace("password", "")


@pytest.mark.parametrize(
    "content",
    [{"password": 12345678}, {"password": 1234.5678}, {"api_key": 987654321}],
)
def test_numeric_secret_values_are_masked(content):
    guard = Guard()
    result = guard.required_policy(
        "request", request=request_for(content), session_id="numeric-secret"
    )
    assert result.get("allow") is True, result
    wire = decision_json(result)
    for value in content.values():
        assert str(value) not in wire
    entries = list(guard.sessions["numeric-secret"].entries.values())
    assert entries and all(entry.kind == "SECRET" for entry in entries)


def test_numeric_non_secret_values_untouched():
    result = Guard().required_policy(
        "request",
        request=request_for({"count": 12345, "temperature": 0.5}),
        session_id="numeric-plain",
    )
    assert result.get("allow") is True, result
    assert result["request"]["messages"][0]["content"] == {"count": 12345, "temperature": 0.5}
    assert cred.mask_value_for_key("password", 12345678) == ("[REDACTED]_SECRET_FIELD", 1)
    assert cred.mask_value_for_key("note", 12345) == (12345, 0)
    assert cred.mask_value_for_key("password", True) == (True, 0)
    assert cred.mask_value_for_key("password", None) == (None, 0)
    out = pii.pii_middleware({"messages": [{"content": {"password": 12345678, "count": 5}}]})
    assert out is not None
    content = out["request"]["messages"][0]["content"]
    assert content["password"] == "[REDACTED]_SECRET_FIELD" and content["count"] == 5
    pair_out = pii.pii_middleware({"env": [{"name": "HF_TOKEN", "value": 12345678}]})
    assert pair_out is not None and "12345678" not in json.dumps(pair_out["request"])


@pytest.mark.parametrize(
    ("text", "leak"),
    [
        ("password: alpha_beta_gamma", "alpha_beta_gamma"),
        ("password: alpha.beta.gamma", "alpha.beta.gamma"),
        ("password=alpha_beta_gamma", "alpha_beta_gamma"),
    ],
)
def test_mask_credentials_secret_first_for_labeled_prose(text, leak):
    masked_text, _ = cred.mask_credentials(text)
    assert leak not in masked_text, (text, masked_text)


def test_mask_credentials_still_preserves_code_contexts():
    for text in (
        "token = my_var",
        "api_key = effective_key",
        "api_key: str | None = None,",
        "client(api_key=token, base_url=u)",
        "worker_api_key = self.api_key",
        "token = uuid.uuid4().hex",
        "token = get_token()",
    ):
        assert cred.mask_credentials(text)[0] == text, text


def test_path_then_secret_upgrade_blocks_restore():
    guard = Guard()
    out = guard.request({"m": "open /home/u/sharedfile"}, session_id="upgrade")["request"]
    token = TOKEN.search(str(out))[0]
    assert guard.sessions["upgrade"].entries[token].kind == "PATH"
    result = guard.required_policy(
        "request",
        request=request_for({"password": "/home/u/sharedfile"}),
        session_id="upgrade",
    )
    assert result.get("allow") is True, result
    assert guard.sessions["upgrade"].entries[token].kind == "SECRET"
    restored = guard.tool_request("read_file", {"path": token}, session_id="upgrade")["args"]["path"]
    assert restored == token


def test_secret_then_path_does_not_downgrade():
    guard = Guard()
    result = guard.required_policy(
        "request",
        request=request_for({"password": "/home/u/sharedfile"}),
        session_id="upgrade2",
    )
    token = TOKEN.search(decision_json(result))[0]
    assert guard.sessions["upgrade2"].entries[token].kind == "SECRET"
    guard.request({"m": "open /home/u/sharedfile"}, session_id="upgrade2")
    assert guard.sessions["upgrade2"].entries[token].kind == "SECRET"
    restored = guard.tool_request("read_file", {"path": token}, session_id="upgrade2")["args"]["path"]
    assert restored == token


def test_denied_required_request_rolls_back_staged_entries():
    guard = Guard(max_entries=2)
    denied = {
        "model": "m",
        "messages": [{"role": "user", "content": "api_key=" + "SecretOne12345\npass" + "word=SecretTwo12345"}],
        "extra_headers": {"Authorization": "Bearer DeniedControlSecret123"},
    }
    result = guard.required_policy("request", request=denied, session_id="deny-rollback")
    assert result.get("allow") is False, result
    assert "SecretOne12345" not in json.dumps(result, ensure_ascii=False)
    assert guard.sessions["deny-rollback"].entries == {}
    valid = {"model": "m", "messages": [{"role": "user", "content": "api_key=" + "ValidSecret12345"}]}
    result = guard.required_policy("request", request=valid, session_id="deny-rollback")
    assert result.get("allow") is True, result
    assert "ValidSecret12345" not in decision_json(result)


def test_denied_required_request_rolls_back_kind_upgrade():
    guard = Guard()
    out = guard.request({"m": "open /home/u/sharedfile"}, session_id="deny-kind")["request"]
    token = TOKEN.search(str(out))[0]
    denied = {
        "model": "m",
        "messages": [{"role": "user", "content": "password: /home/u/sharedfile"}],
        "extra_headers": {"Authorization": "Bearer DeniedControlSecret123"},
    }
    result = guard.required_policy("request", request=denied, session_id="deny-kind")
    assert result.get("allow") is False, result
    entry = guard.sessions["deny-kind"].entries[token]
    assert entry.kind == "PATH"
    assert all(
        e.value != "Bearer DeniedControlSecret123"
        for e in guard.sessions["deny-kind"].entries.values()
    )
    restored = guard.tool_request("read_file", {"path": token}, session_id="deny-kind")["args"]["path"]
    assert restored == "/home/u/sharedfile"


def test_short_secret_rescan_masks_standalone_only():
    result = Guard().required_policy(
        "request",
        request=request_for("password: ab1\nxab1y ab1x _ab1 ab1_ ab1 again"),
        session_id="short-boundary",
    )
    assert result.get("allow") is True, result
    wire = decision_json(result)
    assert "xab1y ab1x _ab1 ab1_" in wire
    assert "ab1 again" not in wire


def test_pk_live_is_public_not_masked_as_secret():
    public_key = "pk_live_" + "AbC123xYz9QwErTyUiOpAsDf"
    result = Guard().required_policy(
        "request", request=request_for(f"using {public_key} now"), session_id="pk-live"
    )
    assert result.get("allow") is True, result
    assert public_key in decision_json(result)
    masked_text, _ = cred.mask_credentials(f"using {public_key} now")
    assert public_key in masked_text

@pytest.mark.parametrize("label", ["SECRET KEY", "**SECRET KEY**", "secret-key"])
def test_combined_secret_label_and_reference_value_is_masked(label):
    """#81 recognises spaced/markdown SECRET labels; #79 stops reerence
    exclusions from exempting values under a SECRET label. Both must hold."""
    guard = Guard()
    for value in ("snake_case_ref_value", "cfg.value.path", "$HOME_TOKEN_X"):
        content = f"{label}: {value}"
        result = guard.required_policy(
            "request", request=request_for(content), session_id="secret-ref-combined"
        )
        assert result.get("allow") is True, result
        assert value not in decision_json(result), (content, result)
