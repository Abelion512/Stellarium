"""Values under non-string mapping keys must not bypass request masking.

Current Guard behavior (retargeted from the former stateless engine, which
rescanned such values): a mapping with a non-string key is withheld whole,
so the value never reaches the provider and required mode denies the request.
"""
import copy
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
Guard = importlib.import_module("nebula.guard").Guard

CANARY = "SyntheticNonStringKeySecretZ9x7Q5v3"


def test_value_under_integer_key_is_withheld():
    request = {"messages": [{"role": "user", "content": "ordinary"}],
               "extra_body": {7: "api_key: " + CANARY}}
    before = copy.deepcopy(request)
    result = Guard().request(request, session_id="non-string-key")
    assert CANARY not in str(result["request"])
    assert result["request"]["extra_body"] == "[GUARD_WITHHELD]"
    assert result["request"]["messages"] == before["messages"]
    assert request == before


def test_non_string_key_denied_in_required_mode():
    request = {"model": "m", "messages": [{"role": "user", "content": "ordinary"}],
               "extra_body": {7: CANARY}}
    result = Guard().required_policy("request", request=request, session_id="non-string-required")
    assert result["allow"] is False
    assert CANARY not in str(result)
