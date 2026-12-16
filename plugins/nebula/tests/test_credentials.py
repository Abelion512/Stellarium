"""Credential masking through Guard: synthetic fixtures only, positives AND negatives.

Retargeted from the former stateless masking engine to the live Guard text path
(`Guard.text`) and the guard-path helpers in `_credentials` (`classify_field`,
`_secret_skip`). Only cases Guard also covers are kept; pii-only behaviors
(bare cookie values, `curl -U`, source-code preservation, `[REDACTED]` markers
and mask counts) were dropped with the dead engine.
"""
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import nebula._credentials as cred
from nebula.guard import Guard

FAKE = "Zx9fake1234abcd5678"  # synthetic value, matches no vendor shape
_TOKEN = re.compile(r"<HG:[^>]+>")


def masked(text):
    guard = Guard()
    return guard.text(text, guard.session("cred"))


def assert_masked(line, secret=FAKE):
    out = masked(line)
    assert secret not in out, (line, out)
    assert "<HG:" in out, (line, out)
    return out


def test_generic_names_any_case_and_separator():
    for name in ("api_key", "API_KEY", "api-key", "Api-Key", "apiKey", "x-api-key", "apikey",
                 "OPENAI_API_KEY", "HF_TOKEN", "MEM0_API_KEY", "SUDO_PASS", "sudo_password",
                 "WEBHOOK_SECRET", "client_secret", "clientSecret", "auth_token",
                 "SUPABASE_SERVICE_ROLE_KEY", "SOME_NEW_PROVIDER_API_KEY"):
        for line in (f"{name}={FAKE}", f"{name}: {FAKE}", f'"{name}": "{FAKE}"', f"export {name}='{FAKE}'"):
            out = assert_masked(line)
            assert name in out, line  # field name kept, only the value is masked


def test_space_separated_label_is_masked():
    for line in (f"api key: {FAKE}", f"api key={FAKE}", f"API KEY = {FAKE}",
                 f"api key:{FAKE}", f"secret key: {FAKE}", f"access token: {FAKE}",
                 f"client secret: {FAKE}", f"private key: {FAKE}",
                 f"openai api key: {FAKE}", f"api/key={FAKE}",
                 f"**api_key**: {FAKE}"):
        out = assert_masked(line)
        assert re.fullmatch(re.escape(line.split(FAKE)[0]) + _TOKEN.pattern, out), (line, out)


def test_session_credential_names_are_classified():
    for name in ("session_token", "SESSION_TOKEN", "session_key", "sessionid",
                 "JSESSIONID", "jsessionid", "sessionSecret"):
        assert cred.classify_field(name) == "SECRET", name
    assert cred.classify_field("session_id") is None
    assert cred.classify_field("pass_session_id") is None
    for line in (f"session_token={FAKE}", f"JSESSIONID={FAKE}", f"sessionid: {FAKE}"):
        assert_masked(line)


def test_fullwidth_separator_labels_are_masked():
    for line in (f"api_key：{FAKE}", f"api_key＝{FAKE}", f"api key：{FAKE}",
                 f"password：{FAKE}", f"client_secret＝{FAKE}"):
        assert_masked(line)


def test_signature_field_is_masked():
    for line in (f"X-Goog-Signature: {FAKE}", f"x-goog-signature={FAKE}",
                 f"signature: {FAKE}", f"X-Signature: {FAKE}"):
        assert_masked(line)


def test_sentence_form_label_is_masked():
    for line in (f"Your API key is {FAKE}", f"the password is {FAKE}",
                 f"my access token is {FAKE}", f"API key is {FAKE}."):
        assert_masked(line)
    for line in ("the token is invalid", "the password is wrong",
                 "the api key is rotated monthly", "the secret is that we met at noon",
                 "the credential is expired", "the token is required",
                 "the password is optional", "the api key is missing",
                 "my key: the one on the desk"):
        assert masked(line) == line, line


def test_sentence_label_ignores_case_and_tab_separator():
    for line in (f"Your password IS {FAKE}", f"Your password\tis\t{FAKE}",
                 f"your API key Is {FAKE}"):
        assert_masked(line)


def test_lowercase_sentence_secret_is_masked():
    for line, secret in (("Your password is hunterxx", "hunterxx"),
                         ("the api key is abcdefghijkl", "abcdefghijkl")):
        assert_masked(line, secret)


def test_session_cookie_header_is_masked():
    for line in (f"Cookie: sessionid={FAKE}; theme=dark", f"Set-Cookie: sid={FAKE}; Path=/"):
        assert_masked(line)


def test_curl_basic_auth_and_scheme_less_authorization_are_masked():
    for line in ("curl -u deploy" + ":" + FAKE + " https://example.test/x",
                 f'curl -u "deploy:{FAKE}" https://example.test/x',
                 f"curl -u 'deploy:{FAKE}' https://example.test/x",
                 f"CURL -u deploy:{FAKE} https://example.test/x",
                 f"authorization: {FAKE}", f"Authorization: {FAKE}",
                 f"Authorization: Bearer {FAKE}", f"Authorization: opaque {FAKE}"):
        assert_masked(line)
    assert masked("Authorization: <token>") == "Authorization: <token>"


def test_bracketed_values_are_masked_but_placeholders_stay():
    for line in (f"api_key=<{FAKE}>", f"api_key=[{FAKE}]", f"password=[{FAKE}]"):
        assert_masked(line)
    for keep in ("api_key=<your-api-key>", "api_key=<token>", "api_key=[YOUR_API_KEY]",
                 "password=[INSERT_PASSWORD]", "token=[...]"):
        assert masked(keep) == keep, keep


def test_quoted_angle_secret_is_masked_but_documentation_placeholders_stay():
    for text in (f'api_key="<{FAKE}"', f"api_key='<{FAKE}'", f'api_key="<{FAKE} with spaces"'):
        assert_masked(text)
    assert cred._secret_skip("<your-api-key>")
    assert not cred._secret_skip("<" + FAKE)
    for text in ('api_key="<your-api-key>"', 'api_key="<token>"', 'api_key="<api-key>"',
                 'api_key="<...>"', "API_KEY=<your-api-key>", "access_token=<token>"):
        assert masked(text) == text, text


def test_identifiers_masked_when_labeled():
    for line, value in (("client_id=1234-abcdef.apps", "1234-abcdef"),
                        ("APP_ID=987654321", "987654321"),
                        ("public_key=pk_abcdef123456", "pk_abcdef123456"),
                        ("lms_email=someone@example.org", "someone@example.org")):
        assert_masked(line, value)


def test_vendor_shapes():
    for tok in ("hf_" + "a" * 34, "AIza" + "b" * 35, "GOCSPX-" + "c" * 24, "ghs_" + "d" * 30,
                "github_pat_" + "e" * 30, "npm_" + "f" * 36, "tvly-" + "g" * 20,
                "fc-" + "h" * 24, "pcsk_" + "i" * 24, "apify_api_" + "j" * 24,
                "sk-or-v1-" + "k" * 30, "sk-ant-" + "l" * 30, "ctx7sk-" + "m" * 20,
                "m0-" + "n" * 24, "xoxb-" + "1" * 12, "AKIA" + "A" * 16,
                "123456789:" + "T" * 35, "M" + "a" * 24 + "." + "b" * 6 + "." + "c" * 27,
                "eyJ" + "h" * 12 + "." + "p" * 12 + "." + "s" * 12):
        out = masked(f"use {tok} now")
        assert tok not in out, tok
        assert "use " in out and " now" in out


def test_url_query_and_flag_syntax():
    for url in (f"https://example.test/page?api_key={FAKE}&b=1",
                f"https://example.test/cb?api%5Fkey={FAKE}&b=1",
                f"https://example.test/cb?api%255Fkey={FAKE}&b=1"):
        assert FAKE not in masked(url), url
    assert masked("https://example.test/search?q=api%5Fkey") == "https://example.test/search?q=api%5Fkey"
    assert_masked(f"curl -H 'X-API-Key: {FAKE}' https://example.test/x")
    assert_masked(f"tool --password {FAKE}")


def test_false_positives_stay_intact():
    for text in ("https://wiki.example.com/Token_Setup", "https://www.notion.so/help/api-key-guide",
                 "see docs at https://docs.example.com/guides/api-keys",
                 "api_key_name=my-key-name", "max_tokens=100000", "prompt_tokens: 123456",
                 "token_count=1234567", "sort_key=created_at_desc", "primary_key=id_column",
                 "token=${TOKEN}", "API_KEY=<your-api-key>", "OPENAI_API_KEY=[REDACTED]_SECRET_FIELD",
                 "monkey=banana123", "bypass=true_enough", "tokenizer=cl100k_base_x",
                 "author: Someone Else", "key=value_here", "api_key_header=Authorization",
                 "password_policy=min_length_12", "def f(x):\n    return x + 1  # nothing here"):
        assert masked(text) == text, text


def test_clear_credential_fields_mask_short_and_spaced_values():
    for text in ("sudo_pass: abc", "SUDO_PASS=x1", "password=12", "lms_pass = 'a b'", 'x-api-key: z',
                 '{"password": "ab c d"}', "export DB_PASSWORD='two words here'",
                 'tool --password "my pass phrase" go', "password: my secret phrase here",
                 "- password: two words", "Lms_Pass = ke ke 12"):
        out = masked(text)
        assert "<HG:" in out, text
        stripped = _TOKEN.sub("", out)
        for leak in ("abc", "x1", "a b", "ab c d", "two words", "my pass phrase", "secret phrase", "ke ke"):
            assert leak not in stripped, (text, out)


def test_nested_label_before_credential_is_not_swallowed():
    for text in (f"out: password: {FAKE}", f"result: token = {FAKE}", f"line1 a: b: api_key={FAKE}"):
        assert_masked(text)


def test_three_asterisk_label_is_masked():
    for line in (f"***api_key***: {FAKE}", f"***password***={FAKE}"):
        assert_masked(line)


def test_label_value_followed_by_prose_is_masked():
    out = assert_masked(f"API key: {FAKE} for testing")
    assert out.startswith("API key: "), out


def test_multiline_private_key_block_is_masked():
    begin, end = "-----BEGIN " + "PRIVATE KEY-----", "-----END " + "PRIVATE KEY-----"
    pem = begin + "\n" + "\n".join(["Zx9fakeBody" + str(i) * 20 for i in range(4)]) + "\n" + end
    out = masked(f"key file:\n{pem}\nafter")
    assert "Zx9fakeBody" not in out and out.startswith("key file:") and out.endswith("after")


def test_oversize_credential_value_is_withheld_not_leaked():
    secret = "NEBULA-TEST-VECTOR-" * 12000  # 240 KB, no placeholder prefix
    for text in (f"api_key={secret}", f'api_key="{secret}"'):
        started = time.perf_counter()
        out = masked(text)
        assert time.perf_counter() - started < 1.0, text[:24]
        assert "NEBULA-TEST-VECTOR-" not in out and len(out) < 1024, (text[:24], out[:80])


def test_pathological_inputs_do_not_blow_up():
    for text in ("a" * 200000, "api_key=" + "x" * 200000,
                 "-----BEGIN " + "PRIVATE KEY-----" + "y" * 200000,
                 "k=" * 100000, ":" * 200000, "token " * 50000,
                 "%3D" * 100000, "_-." * 60000 + "=v" * 5):
        started = time.perf_counter()
        masked(text)
        assert time.perf_counter() - started < 2.0, text[:20]
