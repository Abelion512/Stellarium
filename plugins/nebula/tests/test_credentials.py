"""Credential masking: synthetic fixtures only (no real keys), positives AND negatives."""
import copy
import importlib
import json
import re
import pytest
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
pii = importlib.import_module("nebula.pii_middleware")
cred = importlib.import_module("nebula._credentials")

MASK = "[REDACTED]"
#: What the masker puts in place of a whole credential value, including the field
#: marker it appends. Asserted in full so a partial replacement cannot pass.
MASKED_FIELD = "[REDACTED]_SECRET_FIELD"
FAKE = "Zx9fake1234abcd5678"  # synthetic value, matches no vendor shape


def masked(text):
    return pii.mask_content(text)[0]


def test_generic_names_any_case_and_separator():
    for name in ("api_key", "API_KEY", "api-key", "Api-Key", "apiKey", "x-api-key", "apikey",
                 "OPENAI_API_KEY", "NINEROUTER_API_KEY", "HF_TOKEN", "MEM0_API_KEY", "N8N_API_KEY",
                 "HINDSIGHT_API_KEY", "WA_ACCESS_TOKEN", "TELE_TOKEN", "DC_TOKEN", "NPM_TOKEN",
                 "SUDO_PASS", "sudo_password", "LMS_PASSWORD", "lms_pass", "APPPASS_EMAIL",
                 "PASS_EMAIL", "WEBHOOK_SECRET", "client_secret", "clientSecret", "auth_token",
                 "ORACLE_WALLET_PASSWORD", "SUPABASE_SERVICE_ROLE_KEY", "INDODAX_SECRET_KEY",
                 "SOME_NEW_PROVIDER_API_KEY"):
        for line in (f"{name}={FAKE}", f"{name}: {FAKE}", f'"{name}": "{FAKE}"', f"export {name}='{FAKE}'"):
            out = masked(line)
            assert FAKE not in out, line
            assert name in out, line  # field name kept, only the value is masked


def test_space_separated_label_is_masked():
    # Prose labels are how a key is pasted into chat: the classifier already
    # reads "api key" as a credential name, so the matcher must reach it too.
    # Each case asserts the whole expected line, so a masker that drops or
    # rewrites the original label fails here instead of passing on any leftover
    # credential word ("key", "token", "secret") somewhere in the output.
    for line in (f"api key: {FAKE}", f"api key={FAKE}", f"API KEY = {FAKE}",
                 f"api key:{FAKE}", f"secret key: {FAKE}", f"access token: {FAKE}",
                 f"client secret: {FAKE}", f"private key: {FAKE}",
                 f"openai api key: {FAKE}", f"api/key={FAKE}",
                 f"**api_key**: {FAKE}"):
        out = masked(line)
        assert FAKE not in out, line
        assert out == line.replace(FAKE, MASKED_FIELD), (line, out)


def test_space_separated_label_leaves_prose_alone():
    for line in ("the secret: we met at noon", "my key: the one on the desk",
                 "select key: value pairs from the table", "api key: rotated monthly",
                 "the api key is rotated monthly"):
        assert masked(line) == line, line


def test_pathological_credential_line_is_masked_not_just_fast():
    # The plain-text timing test never enters the credential path, so a leak on
    # a long value went unnoticed: quoted values stopped being matched at 512
    # characters and a huge unquoted value was never asserted as masked.
    secret = "NEBULA-TEST-VECTOR-" * 12000  # 240 KB, no placeholder prefix
    for text in (f"api_key={secret}", f'api_key="{secret}"'):
        t = time.perf_counter()
        out = masked(text)
        assert time.perf_counter() - t < 1.0, text[:24]
        # The whole value must be gone, not just its two ends: a masker that
        # trimmed the first and last 60 characters would leave ~240 KB of the
        # secret in the middle and still satisfy a boundary-only assertion.
        assert secret not in out, text[:24]
        assert "NEBULA-TEST-VECTOR-" not in out, (text[:24], out[:80])
        assert secret[:60] not in out and secret[-60:] not in out, text[:24]
        # Masking replaces the value; it does not keep a shortened copy of it.
        assert len(out) < 1024, (text[:24], len(out))
        assert "api_key" in out


def test_session_credential_names_are_classified():
    # "session" used to segment as "sessio"+"n"; the stray "n" (the n_tokens
    # counter prefix) then suppressed the credential word after it, so
    # session_token / sessionid / JSESSIONID reached the model raw.
    for name in ("session_token", "SESSION_TOKEN", "session_key", "sessionid",
                 "JSESSIONID", "jsessionid", "sessionSecret"):
        assert cred.classify_field(name) == "SECRET", name
    # A process session id stays unclassified (documented limit, unchanged).
    assert cred.classify_field("session_id") is None
    assert cred.classify_field("pass_session_id") is None
    for line in (f"session_token={FAKE}", f"JSESSIONID={FAKE}", f"sessionid: {FAKE}"):
        assert FAKE not in masked(line), line


def test_fullwidth_separator_labels_are_masked():
    # An IME types fullwidth punctuation: ： (U+FF1A) and ＝ (U+FF1D).
    for line in (f"api_key：{FAKE}", f"api_key＝{FAKE}", f"api key：{FAKE}",
                 f"password：{FAKE}", f"client_secret＝{FAKE}"):
        assert FAKE not in masked(line), line


def test_signature_field_is_masked():
    # Signed-URL/header signatures are credentials: X-Goog-Signature is the
    # field a Google signed URL carries, and it used to pass untouched.
    for line in (f"X-Goog-Signature: {FAKE}", f"x-goog-signature={FAKE}",
                 f"signature: {FAKE}", f"X-Signature: {FAKE}"):
        assert FAKE not in masked(line), line


def test_sentence_form_label_is_masked():
    # "Your API key is <value>" is how a key is pasted inside a sentence.
    for line in (f"Your API key is {FAKE}", f"the password is {FAKE}",
                 f"my access token is {FAKE}", f"API key is {FAKE}."):
        assert FAKE not in masked(line), line
    # Prose that merely names a credential stays intact.
    for line in ("the token is invalid", "the password is wrong",
                 "the api key is rotated monthly", "the secret is that we met at noon"):
        assert masked(line) == line, line


def test_session_cookie_header_is_masked():
    for line in (f"Cookie: sessionid={FAKE}; theme=dark", f"Set-Cookie: sid={FAKE}; Path=/"):
        out = masked(line)
        assert FAKE not in out, line
        assert "Cookie:" in out, line


def test_curl_basic_auth_and_scheme_less_authorization_are_masked():
    curl_user = "curl -u deploy" + ":" + FAKE + " https://example.test/x"
    for line in (curl_user,
                 f"authorization: {FAKE}", f"Authorization: {FAKE}"):
        assert FAKE not in masked(line), line
    out = masked(f"Authorization: Bearer {FAKE}")
    assert FAKE not in out and out.startswith("Authorization:"), out
    assert masked("Authorization: <token>") == "Authorization: <token>"


def test_bracketed_values_are_masked_but_placeholders_stay():
    for line in (f"api_key=<{FAKE}>", f"api_key=[{FAKE}]", f"password=[{FAKE}]"):
        assert FAKE not in masked(line), line
    for keep in ("api_key=<your-api-key>", "api_key=<token>"):
        assert masked(keep) == keep, keep


def test_identifiers_masked_when_labeled():
    for line in ("client_id=1234-abcdef.apps", "APP_ID=987654321", "public_key=pk_abcdef123456",
                 "lms_email=someone@example.org"):
        assert MASK in masked(line), line


def test_vendor_shapes():
    fixtures = [
        "hf_" + "a" * 34, "AIza" + "b" * 35, "GOCSPX-" + "c" * 24, "ghs_" + "d" * 30,
        "github_pat_" + "e" * 30, "npm_" + "f" * 36, "tvly-" + "g" * 20, "fc-" + "h" * 24,
        "pcsk_" + "i" * 24, "apify_api_" + "j" * 24, "sk-or-v1-" + "k" * 30, "sk-ant-" + "l" * 30,
        "ctx7sk-" + "m" * 20, "m0-" + "n" * 24, "xoxb-" + "1" * 12, "AKIA" + "A" * 16,
        "123456789:" + "T" * 35,
        "M" + "a" * 24 + "." + "b" * 6 + "." + "c" * 27,
        "eyJ" + "h" * 12 + "." + "p" * 12 + "." + "s" * 12,
    ]
    for tok in fixtures:
        out = masked(f"use {tok} now")
        assert tok not in out, tok
        assert "use " in out and " now" in out


def test_url_query_path_and_irregular_syntax():
    assert FAKE not in masked(f"https://example.test/page?api_key={FAKE}&b=1")
    assert masked(f"https://example.test/page?api_key={FAKE}&b=1").endswith("&b=1")
    assert "sk-notion" not in masked("notion.com/apikey?=sk-notion")
    assert "notion.com/apikey?=" in masked("notion.com/apikey?=sk-notion")
    assert FAKE not in masked(f"notion.com/apikey?={FAKE}")
    assert FAKE not in masked(f"curl -H 'X-API-Key: {FAKE}' https://example.test/x")
    assert FAKE not in masked(f"tool --password {FAKE}")


def test_false_positives_stay_intact():
    keep = [
        "https://wiki.example.com/Token_Setup", "https://www.notion.so/help/api-key-guide",
        "see docs at https://docs.example.com/guides/api-keys",
        "secret_key_path=/etc/app/secret.key", "token_file=./tokens/a.json",
        "path: /home/me/.config/token.txt", "api_key_name=my-key-name", "max_tokens=100000",
        "prompt_tokens: 123456", "token_count=1234567", "sort_key=created_at_desc",
        "primary_key=id_column", "password=your_password_here", "token=${TOKEN}",
        "API_KEY=<your-api-key>", "OPENAI_API_KEY=[REDACTED]_SECRET_FIELD", "monkey=banana123",
        "bypass=true_enough", "tokenizer=cl100k_base_x", "author: Someone Else", "key=value_here",
        "api_key_header=Authorization", "password_policy=min_length_12",
        "def f(x):\n    return x + 1  # nothing here",
    ]
    for text in keep:
        assert masked(text) == text, text


def test_transport_covers_every_request_shape():
    call_args = json.dumps({"command": f"export API_KEY={FAKE}", "n": 1})
    req = {
        "model": "gpt-x", "stream": True,
        "system": f"owner password: {FAKE}",
        "instructions": f"HF_TOKEN={FAKE}",
        "input": [{"role": "user", "content": [{"type": "input_text", "text": f"API_KEY={FAKE}"}]}],
        "messages": [
            {"role": "user", "content": f"api-key: {FAKE}"},
            {"role": "assistant", "content": None,
             "tool_calls": [{"id": "c1", "type": "function",
                             "function": {"name": "terminal", "arguments": call_args}}]},
            {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "t1", "content": f"TOKEN={FAKE}"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA1234567890123456"}}]},
        ],
        "tools": [{"type": "function", "function": {"name": "terminal",
                                                    "description": f"example API_KEY={FAKE}"}}],
    }
    snap = copy.deepcopy(req)
    out = pii.pii_middleware(req)["request"]
    assert req == snap  # caller never mutated
    text = json.dumps(out)
    assert FAKE not in text  # including the tool schema description
    # structure intact
    assert out["model"] == "gpt-x" and out["stream"] is True
    assert out["messages"][1]["tool_calls"][0]["id"] == "c1"
    args = json.loads(out["messages"][1]["tool_calls"][0]["function"]["arguments"])  # still valid JSON
    assert args["n"] == 1 and FAKE not in args["command"] and "API_KEY" in args["command"]
    assert out["messages"][2]["content"][1] == req["messages"][2]["content"][1]  # image untouched
    assert out["tools"][0]["function"]["name"] == "terminal"  # schema structure intact
    assert "role" in text


def test_unchanged_request_returns_none():
    assert pii.pii_middleware({"model": "m", "messages": [{"role": "user", "content": "hello"}]}) is None


def test_performance_stays_linear_on_plain_text():
    msg = {"role": "user", "content": ("def foo(x):\n    y = x + 1  # paths /home/u/p/file.py a=b\n" * 40)}
    req = {"model": "m", "messages": [dict(msg) for _ in range(100)]}  # ~300 KB
    t = time.perf_counter()
    for _ in range(3):
        assert pii.pii_middleware(req) is None
    per_call = (time.perf_counter() - t) / 3
    assert per_call < 1.0, per_call  # generous CI bound; local is far lower


def test_tool_schema_defaults_examples_and_schema_style_keys():
    tool = {"type": "function", "function": {"name": "login", "parameters": {
        "type": "object", "required": ["api_key"],
        "properties": {
            "api_key": {"type": "string", "description": "the key", "default": FAKE, "examples": [FAKE]},
            "password": "string", "token": {"type": "string"}, "source": {"type": "string"}}}}}
    out = pii.pii_middleware({"model": "m", "tools": [tool]})["request"]["tools"][0]
    props = out["function"]["parameters"]["properties"]
    assert FAKE not in json.dumps(out)
    assert props["password"] == "string" and props["token"] == {"type": "string"}  # no corruption
    assert out["function"]["parameters"]["required"] == ["api_key"]
    assert tool["function"]["parameters"]["properties"]["api_key"]["default"] == FAKE  # input untouched


def test_headers_extra_keys_and_name_value_pairs():
    req = {"model": "m", "messages": [], "extra_headers": {"x-api-key": FAKE, "Authorization": f"Basic {FAKE}",
                                                          "Content-Type": "application/json"},
           "extra_body": {"client_secret": FAKE, "client_id": "id-123456", "temperature": 0.2,
                          "env": [{"name": "HF_TOKEN", "value": FAKE}, {"name": "LOG_LEVEL", "value": "debug-mode"}]}}
    out = pii.pii_middleware(req)["request"]
    assert FAKE not in json.dumps(out)
    assert out["extra_headers"]["Authorization"].startswith("Basic ")
    assert out["extra_headers"]["Content-Type"] == "application/json"
    assert out["extra_body"]["temperature"] == 0.2
    assert out["extra_body"]["env"][1] == {"name": "LOG_LEVEL", "value": "debug-mode"}
    assert out["extra_body"]["env"][0]["name"] == "HF_TOKEN"


def test_multiline_private_key_and_wallet_context():
    begin, end = "-----BEGIN " + "PRIVATE KEY-----", "-----END " + "PRIVATE KEY-----"  # built at runtime: keeps scanners quiet
    pem = begin + "\n" + "\n".join(["Zx9fakeBody" + str(i) * 20 for i in range(4)]) + "\n" + end
    out = masked(f"key file:\n{pem}\nafter")
    assert "Zx9fakeBody" not in out and out.startswith("key file:") and out.endswith("after")
    assert "Zx9fakeBody" not in masked(begin + "\nZx9fakeBody1111111111")  # truncated block
    assert FAKE not in masked(f"ORACLE_WALLET_PASSWORD={FAKE}")
    assert FAKE not in masked(f"wallet_password: {FAKE}\nOCI_AUTH_TOKEN = {FAKE}")


def test_url_encoded_and_json_valid_arguments():
    assert FAKE not in masked(f"https://example.test/cb?x=1&api_key%3D{FAKE}")
    args = json.dumps({"url": f"https://example.test/a?token={FAKE}", "body": 'say "hi"\nline2', "n": [1, 2]})
    req = {"messages": [{"role": "assistant", "tool_calls": [{"id": "c", "type": "function",
                                                              "function": {"name": "f", "arguments": args}}]}]}
    out = pii.pii_middleware(req)["request"]
    parsed = json.loads(out["messages"][0]["tool_calls"][0]["function"]["arguments"])
    assert FAKE not in json.dumps(parsed) and parsed["body"] == 'say "hi"\nline2' and parsed["n"] == [1, 2]
    assert parsed["url"].startswith("https://example.test/a?token=")


def test_binary_payload_untouched():
    blob = "A" * 300
    req = {"messages": [{"role": "user", "content": [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": blob}},
        {"type": "text", "text": f"password: {FAKE}"}]}]}
    out = pii.pii_middleware(req)["request"]
    assert out["messages"][0]["content"][0]["source"]["data"] == blob
    assert FAKE not in json.dumps(out)


def test_pathological_inputs_do_not_blow_up():
    cases = ["a" * 200000, "api_key=" + "x" * 200000, "-----BEGIN " + "PRIVATE KEY-----" + "y" * 200000,
             "k=" * 100000, ":" * 200000, ("token " * 50000), "%3D" * 100000, "_-." * 60000 + "=v" * 5]
    for text in cases:
        t = time.perf_counter()
        masked(text)
        assert time.perf_counter() - t < 2.0, text[:20]


def test_clear_credential_fields_mask_short_and_spaced_values():
    for text in ("sudo_pass: abc", "SUDO_PASS=x1", "password=12", "lms_pass = 'a b'", 'x-api-key: z',
                 '{"password": "ab c d"}', "export DB_PASSWORD='two words here'", 'tool --password "my pass phrase" go',
                 "password: my secret phrase here", "- password: two words", "Lms_Pass = ke ke 12"):
        out = masked(text)
        assert MASK in out, text
        for leak in ("abc", "x1", "12", "a b", "ab c d", "two words", "my pass phrase", "secret phrase", "ke ke"):
            assert leak not in out.replace("[REDACTED]_SECRET_FIELD", ""), (text, out)
    out = masked('tool --password "my pass phrase" go')
    assert out.endswith(' go') and out.startswith('tool --password "')
    req = {"headers": {"x-api-key": "z"}, "env": {"SUDO_PASS": "ab"}, "messages": [
        {"role": "assistant", "tool_calls": [{"id": "c", "type": "function", "function": {
            "name": "f", "arguments": json.dumps({"password": "a b", "note": "hi"})}}]}]}
    out = pii.pii_middleware(req)["request"]
    assert out["headers"]["x-api-key"] != "z" and out["env"]["SUDO_PASS"] != "ab"
    a = json.loads(out["messages"][0]["tool_calls"][0]["function"]["arguments"])
    assert a["password"] != "a b" and a["note"] == "hi"


def test_urlencoded_names_and_ordinary_urls():
    assert FAKE not in masked(f"https://example.test/cb?api%5Fkey={FAKE}&b=1")
    assert FAKE not in masked(f"https://example.test/cb?api%255Fkey={FAKE}&b=1")  # double encoded
    assert masked(f"https://example.test/cb?api%5Fkey={FAKE}&b=1").endswith("&b=1")
    for ok in ("https://example.test/a%2Fb%255Fc?x=1&q=hello%20world", "https://example.test/search?q=api%5Fkey"):
        assert masked(ok) == ok


def test_source_code_is_not_corrupted():
    for line in ("api_key: str | None = None,", "worker_api_key = self.api_key", "api_key=api_key,",
                 "token = uuid.uuid4().hex", "token = get_token()", "self._token_queue: deque = deque()",
                 "pass_session_id: bool = False,", "set_sudo_password_callback = shim('a', 'b')",
                 "_TOKEN_QUERY = 0x0008", "sudo_user = os.environ.get('SUDO_USER')",
                 "if sudo_user == 'root':", "def f(token: Token) -> None:", "_PER_PASS = 1000, 500, 4",
                 "agent.api_key = effective_key", "client(api_key=token, base_url=u)"):
        assert masked(line) == line, line


def test_nested_label_before_credential_is_not_swallowed():
    for text in (f"out: password: {FAKE}", f"result: token = {FAKE}", f"line1 a: b: api_key={FAKE}"):
        assert FAKE not in masked(text), text


def test_failure_modes_are_loud_and_never_pass_raw_values(monkeypatch, caplog):
    # a string that makes the masker fail is replaced, not forwarded
    def boom(text):
        raise RuntimeError("x")
    monkeypatch.setattr(pii, "mask_content", boom)
    out = pii.pii_middleware({"messages": [{"role": "user", "content": f"password: {FAKE}"}]})["request"]
    assert FAKE not in json.dumps(out) and "MASK_ERROR" in json.dumps(out)
    monkeypatch.undo()
    # cyclic subtree: replaced with a marker, the rest of the request is still masked
    cyc = {"a": 1}
    cyc["self"] = cyc
    out = pii.pii_middleware({"messages": [{"role": "user", "content": f"api_key: {FAKE}"}], "extra": cyc})["request"]
    assert FAKE not in json.dumps(out) and "UNSUPPORTED_STRUCTURE" in json.dumps(out)
    assert pii.pii_middleware("not a dict") is None and pii.pii_middleware({}) is None


def test_tuples_are_walked():
    out = pii.pii_middleware({"messages": ({"role": "user", "content": f"api_key: {FAKE}"},)})["request"]
    assert isinstance(out["messages"], tuple) and FAKE not in json.dumps(out)


def _nest(levels):
    deep = {"leaf": f"password: {FAKE}", "n": 1}
    for _ in range(levels):
        deep = {"x": deep}
    return deep


def test_deep_nesting_is_masked_not_skipped():
    out = pii.pii_middleware({"messages": [], "extra_body": _nest(300)})["request"]  # beyond the walk depth
    node = out["extra_body"]
    while "leaf" not in node:
        node = node["x"]
    assert node["n"] == 1 and "[REDACTED]" in node["leaf"] and FAKE not in node["leaf"]


def test_extreme_depth_is_masked_or_replaced_never_raw():
    # Interpreter dependent: older json hits the recursion limit and the subtree is replaced by a
    # marker, newer ones round-trip it. Either is fine; the raw value must never survive.
    out = pii.pii_middleware({"messages": [], "extra_body": _nest(5000)})["request"]
    node = out["extra_body"]
    while isinstance(node, dict) and "leaf" not in node:
        node = node["x"]
    if isinstance(node, dict):
        assert "[REDACTED]" in node["leaf"] and FAKE not in node["leaf"]
    else:
        assert node == "[REDACTED]_UNSUPPORTED_STRUCTURE"


def test_walk_failure_falls_back_to_round_trip(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("walk")
    monkeypatch.setattr(pii, "_mask_obj", boom)
    out = pii.pii_middleware({"messages": [{"role": "user", "content": f"api_key: {FAKE}"}]})["request"]
    assert FAKE not in json.dumps(out) and out["messages"][0]["role"] == "user"


def test_quoted_angle_secret_is_masked_but_documentation_placeholders_stay():
    secret = "<" + FAKE
    for text in (
        f'api_key="{secret}"',
        f"api_key='{secret}'",
        f'api_key="<{FAKE} with spaces"',
    ):
        out = masked(text)
        assert FAKE not in out, text
        assert MASK in out, text

    assert cred.mask_value_for_key("api_key", secret)[1] == 1
    assert cred.mask_value_for_key("authorization", secret)[1] == 1

    for text in (
        'api_key="<your-api-key>"',
        'api_key="<token>"',
        'api_key="<api-key>"',
        'api_key="<...>"',
        "API_KEY=<your-api-key>",
        "access_token=<token>",
    ):
        assert masked(text) == text, text
    assert cred.mask_value_for_key("api_key", "<your-api-key>") == ("<your-api-key>", 0)


def test_field_name_pattern_is_atomic_and_remains_bounded():
    assert cred._NAME.startswith("(?>")
    pattern = re.compile(rf"^{cred._NAME}$")
    assert pattern.fullmatch("A" * 64)
    assert pattern.fullmatch("A" * 65) is None


def test_mask_credentials_returns_exact_new_mask_count():
    raw = (
        f'api_key="{FAKE}", '
        'access_token="<token>", '
        f'client_secret="{FAKE}"'
    )
    output, count = cred.mask_credentials(raw)
    assert count == 2
    assert output.count("[REDACTED]_SECRET_FIELD") == 2
    assert FAKE not in output
    assert 'access_token="<token>"' in output


def test_mask_count_does_not_count_preexisting_labels_or_placeholders():
    raw = (
        'api_key="<your-api-key>", '
        'access_token="<token>", '
        f'api_key="{FAKE}"'
    )
    output, count = cred.mask_credentials(raw)
    assert count == 1
    assert output.count("[REDACTED]_SECRET_FIELD") == 1
    assert '<your-api-key>' in output
    assert '<token>' in output


@pytest.mark.parametrize("template", [
    'api_key="{}"',
    '--password "{}"',
    'password: {} with spaces',
])
def test_mask_count_tracks_replacement_events_not_marker_substrings(template):
    for inner in (
        "prefix[REDACTED]_SECRET_FIELDsuffix",
        "prefix[REDACTED]_SECRET_FIELD[REDACTED]_ID_FIELDsuffix",
    ):
        output, count = cred.mask_credentials(template.format(inner))
        assert count == 1
        assert "prefix" not in output and "suffix" not in output
        assert output.count("[REDACTED]_SECRET_FIELD") == 1


def test_mask_count_keeps_preexisting_markers_out_of_new_count():
    raw = '[REDACTED]_SECRET_FIELD; api_key="' + FAKE + '"'
    output, count = cred.mask_credentials(raw)
    assert count == 1
    assert output.count("[REDACTED]_SECRET_FIELD") == 2
    assert cred.mask_credentials(output) == (output, 0)


def test_marker_substrings_do_not_suppress_optional_request_replacement():
    value = "prefix[REDACTED]_SECRET_FIELDsuffix"
    request = {"messages": [{"role": "user", "content": 'api_key="' + value + '"'}]}
    original = copy.deepcopy(request)
    result = pii.pii_middleware(request)
    assert result is not None
    assert value not in json.dumps(result["request"])
    assert request == original


def test_quoted_curl_user_is_masked():
    # A shell-quoted -u argument carries the same credential as an unquoted one.
    # Assembled at runtime: a literal user:pass pair in a curl line trips secret scanners.  # gitleaks:allow
    login = "deploy" + ":" + FAKE  # gitleaks:allow
    for line in (f'curl -u "{login}" https://example.test/x',
                 f"curl -u '{login}' https://example.test/x"):
        out = masked(line)
        assert FAKE not in out, line
        assert out.startswith("curl -u "), out


def test_sentence_label_ignores_case_and_tab_separator():
    # The sentence matcher is case-insensitive and accepts tabs, so the cheap
    # prefilter must not drop those forms before the matcher sees them.
    for line in (f"Your password IS {FAKE}", f"Your password\tis\t{FAKE}",
                 f"your API key Is {FAKE}"):
        out = masked(line)
        assert FAKE not in out, line
        assert "password" in out.lower() or "api key" in out.lower(), out


def test_three_asterisk_label_is_masked():
    # Markdown bold+italic wraps a label in three asterisks, not two.
    for line in (f"***api_key***: {FAKE}", f"***password***={FAKE}"):
        out = masked(line)
        assert FAKE not in out, line
        assert "api_key" in out or "password" in out, out


def test_bare_cookie_value_is_masked():
    # A cookie header value is a credential even without a name=value pair.
    for line in (f"Cookie: {FAKE}", f"Set-Cookie: {FAKE}"):
        out = masked(line)
        assert FAKE not in out, line
        assert "Cookie:" in out or "Set-Cookie:" in out, out


def test_square_bracket_placeholder_stays_and_bracket_secret_does_not():
    for keep in ("api_key=[YOUR_API_KEY]", "password=[INSERT_PASSWORD]", "token=[...]"):
        assert masked(keep) == keep, keep
    for line in (f"api_key=[{FAKE}]", f"password=[{FAKE}]"):
        assert FAKE not in masked(line), line


def test_scheme_less_authorization_hides_every_word():
    # Without a real scheme the first word is part of the credential, not a label.
    out = masked(f"Authorization: opaque {FAKE}")
    assert "opaque" not in out, out
    assert FAKE not in out, out
    for scheme in ("Bearer", "Basic", "Token"):
        out = masked(f"Authorization: {scheme} {FAKE}")
        assert out.startswith(f"Authorization: {scheme} "), out
        assert FAKE not in out, out


def test_label_value_followed_by_prose_is_masked():
    # Prose after the value is an annotation, not a reason to leave the key visible.
    out = masked(f"API key: {FAKE} for testing")
    assert FAKE not in out, out
    assert out.startswith("API key: "), out
    assert "for testing" in out, out


def test_lowercase_sentence_secret_is_masked():
    # A password with no digit and no capital is still a password: case is not
    # what makes a value secret, the label in front of it is.
    for line, secret in (("Your password is hunterxx", "hunterxx"),
                         ("the api key is abcdefghijkl", "abcdefghijkl")):
        out = masked(line)
        assert secret not in out, out
        assert "password" in out.lower() or "api key" in out.lower(), out


def test_sentence_prose_stays_intact_after_loosening():
    # The looser rule must not turn an ordinary English word after a label into a secret.
    for line in ("the token is invalid", "the password is wrong", "the api key is rotated monthly",
                 "the secret is that we met at noon", "the credential is expired",
                 "the token is required", "the password is optional", "the api key is missing"):
        assert masked(line) == line, line


def test_curl_scan_is_linear_on_many_curl_words():
    import time
    text = ("curl " * 8000) + "x"
    started = time.perf_counter()
    cred.mask_credentials(text)
    elapsed = time.perf_counter() - started
    assert elapsed < 0.25, f"8000 curl words took {elapsed * 1000:.0f} ms"


def test_curl_flag_and_command_are_matched_case_insensitively():
    # The previous pattern used (?i); -U (proxy-user) and an upper-case CURL must stay masked.
    login = "deploy" + ":" + FAKE
    for line in (f'curl -U "{login}" https://example.test/x',
                 f"CURL -u {login} https://example.test/x",
                 f"Curl -U {login} https://example.test/x"):
        out = masked(line)
        assert FAKE not in out, out
