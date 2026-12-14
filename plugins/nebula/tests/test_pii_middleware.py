"""Output-stage parenthetical patterns, retargeted to Guard (stateless engine deleted)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nebula.guard import PAREN_CRED_RE, PAREN_LABEL_RE, redact_output


def test_paren_label_prefilter_matches_full_pattern():
    for label in ("app email", "pass email", "client id", "api key", "auth", "auth token",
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
