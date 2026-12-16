"""Output-stage parenthetical patterns, retargeted to Guard (stateless engine deleted)."""
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nebula.guard import PAREN_CRED_RE, PAREN_LABEL_RE, redact_output


def test_paren_label_prefilter_matches_full_pattern():
    for label in ("app email", "pass email", "client id", "api key", "auth", "auth token",
                  "access_token", "access token", "ACCESS-TOKEN", "private_key", "Private-Key",
                  "secret_key", "SECRET KEY", "passphrase", "PassPhrase", "pwd", "PWD",
                  "webhook secret", "sudo password", "password nya", "pw", "secrets",
                  "credentials", "token", "apikey", "email", "user name", "user", "apppass"):
        text = f"value one two ({label})"
        assert PAREN_CRED_RE.search(text), label
        assert PAREN_LABEL_RE.search(text), label


def test_output_stage_paren_and_plain():
    assert "hunter2" not in redact_output("admin (username) / hunter2 (password nya)")
    try:
        import agent.redact  # the core redactor is an explicit runtime dependency
    except ImportError:
        assert redact_output("just a normal answer (see above)") == "[OUTPUT_WITHHELD:redactor_unavailable]"
    else:
        assert redact_output("just a normal answer (see above)") is None


def _fake_redactor(monkeypatch, func):
    agent = types.ModuleType("agent")
    redact = types.ModuleType("agent.redact")
    redact.redact_sensitive_text = func
    agent.redact = redact
    monkeypatch.setitem(sys.modules, "agent", agent)
    monkeypatch.setitem(sys.modules, "agent.redact", redact)


def test_paren_layer1_masks_with_working_redactor(monkeypatch):
    _fake_redactor(monkeypatch, lambda text: text)
    assert redact_output("admin (username) / hunter2 (password nya)") == "*** (username) *** (password nya)"


def test_new_paren_labels_mask_end_to_end(monkeypatch):
    _fake_redactor(monkeypatch, lambda text: text)
    for label in ("access_token", "private_key", "secret_key", "passphrase", "pwd"):
        assert redact_output(f"hunter2 ({label})") == f"*** ({label})", label


def test_redact_output_invalid_text_is_withheld():
    assert redact_output(None) == "[OUTPUT_WITHHELD:invalid_text]"
    assert redact_output(123) == "[OUTPUT_WITHHELD:invalid_text]"


def test_redact_output_redactor_failure_is_withheld(monkeypatch):
    def boom(text):
        raise RuntimeError("synthetic redactor failure")
    _fake_redactor(monkeypatch, boom)
    assert redact_output("just a normal answer") == "[OUTPUT_WITHHELD:redactor_failed]"
