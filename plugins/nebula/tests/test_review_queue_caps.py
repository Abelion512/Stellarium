"""Every detection site returns a rule, including the two flood caps.

The review queue records ``rule`` for each masked candidate, so a span that
carries no rule breaks the whole pipeline: ``text`` unpacks four values. These
tests drive the caps that used to return a bare three-tuple.
"""
import re
from pathlib import Path

from nebula import review_ui
from nebula.guard import Guard

GUARD_SOURCE = Path(__file__).resolve().parents[1] / "guard.py"

RULES = {
    "oversize_text", "token_shape", "telegram_token", "discord_token", "pem_private_key",
    "native_prefix", "cli_flag", "field_name", "auth_header", "secret_blob", "pii_label",
    "connection_string", "sentence_assign", "cli_user_password", "auth_scheme",
    "cookie_header", "url_userinfo", "email", "phone", "long_number", "head_cap", "url_cap",
    "path", "field_key", "field_key_number",
}


def test_head_flood_returns_a_rule():
    text = " ".join("k%d:" % index for index in range(600))
    spans = Guard().spans(text)
    assert spans == [(0, len(text), "SECRET", "head_cap")]


def test_url_flood_returns_a_rule():
    text = " ".join("a://example.test/%d" % index for index in range(300))
    spans = Guard().spans(text)
    assert spans == [(0, len(text), "SECRET", "url_cap")]


def test_caps_do_not_raise_on_the_text_path():
    guard = Guard()
    session = guard.session("caps")
    for text in (" ".join("k%d:" % index for index in range(600)),
                 " ".join("a://example.test/%d" % index for index in range(300))):
        assert isinstance(guard.text(text, session), str)


def test_every_rule_is_a_four_tuple():
    guard = Guard()
    session = guard.session("shapes")
    samples = [
        "email me at a@b.test or call 0812-3456-7890",
        "api_key=Zx9fake1234abcd5678",
        "Your API key is Zx9fake1234abcd5678",
        "curl -u admin:hunter2 http://example.test",
        "Authorization: Bearer abcdef123456",
        "read /etc/passwd please",
        "a" * 131_073,
    ]
    for sample in samples:
        for span in guard.spans(sample, session):
            assert len(span) == 4, span
            assert span[2] in {"SECRET", "PII", "PATH"}, span
            assert span[3] in RULES, span


def test_ui_describes_every_rule():
    missing = {rule for rule in RULES if rule not in review_ui.PAGE}
    assert not missing, missing
    assert "path_spaced" not in review_ui.PAGE


def test_guard_has_no_bare_three_tuple_return():
    source = GUARD_SOURCE.read_text(encoding="utf-8")
    assert not re.search(r"return \[\(0,len\(text\),'SECRET'\)\]", source)


def test_cli_auth_scan_stays_linear():
    import time

    guard = Guard()
    for text in ("curl " * 20_000, "curl -u x " * 5_000, "mysql " * 20_000):
        started = time.monotonic()
        guard.spans(text)
        assert time.monotonic() - started < 1, text[:16]
