import json
from nebula.guard import Guard,TOKEN,MARKER,withheld_marker


def _stale_token(g):
    out=g.request({'messages':[{'role':'user','content':'Username=Abelion'}]},session_id='a')['request']
    token=TOKEN.search(str(out))[0]
    return token[:-2]+('0' if token[-2]!='0' else '1')+'>'


def test_unknown_placeholder_is_redacted_and_turn_survives():
    g=Guard();stale=_stale_token(g)
    req={'messages':[{'role':'user','content':'echo '+stale}]}
    out=json.dumps(g.request(req,session_id='a')['request'])
    assert stale not in out
    assert '<redacted>' in out
    assert g.required_policy('request',request=req,session_id='a').get('allow') is True


def test_marker_carries_rule_name_never_value():
    assert withheld_marker('[OUTPUT_WITHHELD:pii_label]')=='[GUARD_WITHHELD:pii_label]'
    assert withheld_marker('[OUTPUT_WITHHELD:field_name] trailing ] junk')=='[GUARD_WITHHELD:field_name]'
    assert withheld_marker('[OUTPUT_WITHHELD:]')==MARKER
    assert withheld_marker('[OUTPUT_WITHHELD:   ]')==MARKER
    assert withheld_marker('plain text')==MARKER
    assert withheld_marker(None)==MARKER
