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
    "path", "field_key", "field_key_number", "structural_key", "obfuscated_label", "span_cap", "at_flood",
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
    # (text, the rule that text must produce): a sample that stops detecting must
    # fail here instead of quietly skipping the shape check.
    samples = [
        ("email me at a@b.test", "email"),
        ("call 0812-3456-7890", "phone"),
        ("api_key=Zx9fake1234abcd5678", "field_name"),
        ("Your API key is Zx9fake1234abcd5678", "sentence_assign"),
        ("curl -u " + "admin" + ":" + "hunter2" + " http://example.test", "cli_user_password"),
        ("Bearer abcdef123456", "auth_scheme"),
        ("read /etc/passwd please", "path"),
        ("a" * 131_073, "oversize_text"),
    ]
    for sample, rule in samples:
        spans = guard.spans(sample, session)
        assert spans, sample[:24]
        for span in spans:
            assert len(span) == 4, span
            assert span[2] in {"SECRET", "PII", "PATH"}, span
            assert span[3] in RULES, span
        assert rule in {span[3] for span in spans}, (rule, spans)


def test_ui_describes_every_rule():
    guesses = dict(re.findall(r"(\w+):'([^']*)'", review_ui.PAGE))
    missing = {rule for rule in RULES if not guesses.get(rule, "").strip()}
    assert not missing, missing
    assert "path_spaced" not in review_ui.PAGE


def test_guard_has_no_bare_three_tuple_return():
    source = GUARD_SOURCE.read_text(encoding="utf-8")
    assert not re.search(r"return \[\(0,len\(text\),'SECRET'\)\]", source)


def test_cli_auth_scan_stays_linear():
    """Four times the input must not cost sixteen times the work.

    A ratio rather than a fixed wall-clock bound: the point is the growth, and a
    loaded runner should not turn this into a flaky test.
    """
    import time

    guard = Guard()

    def timed(text):
        started = time.monotonic()
        guard.spans(text)
        return time.monotonic() - started

    small = timed("curl " * 5_000)
    large = timed("curl " * 20_000)
    assert large < max(0.5, small * 10), (small, large)
    for text in ("curl -u x " * 5_000, "mysql " * 20_000):
        assert guard.spans(text) is not None
