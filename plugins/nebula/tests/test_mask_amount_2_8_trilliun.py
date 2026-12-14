"""Large-amount masking variant: "2.8 triliun" (Indonesian trillion).

Current Guard behavior: prose amounts in everyday separator forms stay
unchanged; a bare 16+-digit numeric run is masked as PII on the outgoing
request wire. The caller's request is never mutated. (The stateless
stateless helper that also covered this was deleted; Guard is the
only masking engine now.)
"""

import json

import pytest

from nebula.guard import Guard

# 2.8 triliun written without separators becomes a long numeric run that the
# 16-19 digit NUMBER detector treats as PII. Synthetic value, not a real figure.
TRILLIUN_DIGITS = "2800000000000000"  # gitleaks:allow (synthetic masking variant)

BENIGN_AMOUNT_TEXTS = [
    "Anggaran Rp2,8 triliun telah dipakai.",
    "Anggaran Rp 2.800.000.000.000 telah dipakai.",
    "Amount Rp2.8 triliun spent.",
]


@pytest.mark.parametrize("text", BENIGN_AMOUNT_TEXTS)
def test_benign_2_8_trilliun_amounts_stay_unchanged(text):
    guard = Guard()
    assert guard.text(text, guard.session("trilliun-benign")) == text


@pytest.mark.parametrize("text", [TRILLIUN_DIGITS, f"Anggaran {TRILLIUN_DIGITS} rupiah"])
def test_numeric_2_8_trilliun_run_masked_on_guard_wire(text):
    request = {"model": "synthetic", "messages": [{"role": "user", "content": text}]}
    result = Guard().required_policy(
        "request", request=request, session_id="trilliun-variant")
    assert result["allow"] is True
    wire = json.dumps(result["request"], ensure_ascii=False)
    assert TRILLIUN_DIGITS not in wire
    assert "<HG:" in wire
    assert request["messages"][0]["content"] == text
