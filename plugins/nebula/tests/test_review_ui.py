"""The card stack reads the queue and takes verdicts: safe or redact.

Every test runs with ``NEBULA_REVIEW_DIR`` pointed at a temporary directory
(see ``conftest.py``), and each one gets its own server on port 0.
"""
import json
import threading
import urllib.error
import urllib.request

import pytest

from nebula import review_queue, review_ui
from nebula.guard import Guard


def _request(g, content, session='s1'):
    payload = {'messages': [{'role': 'user', 'content': content}]}
    return g.request(payload, session_id=session)['request']


@pytest.fixture(name='base')
def _server_base():
    review_ui._UNDO.clear()  # pylint: disable=protected-access
    httpd = review_ui.make_server('127.0.0.1', 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield 'http://127.0.0.1:%d' % httpd.server_address[1]
    finally:
        httpd.shutdown()
        httpd.server_close()


def _get(url):
    with urllib.request.urlopen(url, timeout=5) as response:
        return response.status, response.read().decode('utf-8')


def _post(url, payload):
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def test_page_is_a_card_stack(base):
    status, body = _get(base + '/')
    assert status == 200
    assert 'nebula review' in body
    assert 'pointerdown' in body and 'ArrowRight' in body


def test_cards_show_the_span_the_context_and_the_guess(base):
    g = Guard()
    _request(g, 'email me at a@b.test')
    status, body = _get(base + '/api/cards')
    assert status == 200
    cards = json.loads(body)['cards']
    assert len(cards) == 1
    assert cards[0]['span'] == 'a@b.test'
    assert cards[0]['rule'] == 'email'
    assert cards[0]['context']
    assert cards[0]['expires_in_hours'] > 0


def test_safe_verdict_takes_the_record_out_of_the_queue(base):
    g = Guard()
    _request(g, 'email me at a@b.test')
    card = json.loads(_get(base + '/api/cards')[1])['cards'][0]
    status, body = _post(base + '/api/verdict', {'id': card['id'], 'verdict': 'safe'})
    assert status == 200 and body['ok'] is True
    assert json.loads(_get(base + '/api/cards')[1])['cards'] == []
    assert review_queue.records() == []


def test_redact_verdict_takes_the_record_out_too(base):
    g = Guard()
    _request(g, 'email me at a@b.test')
    card = json.loads(_get(base + '/api/cards')[1])['cards'][0]
    status, body = _post(base + '/api/verdict', {'id': card['id'], 'verdict': 'redact'})
    assert status == 200 and body['ok'] is True
    assert review_queue.records() == []


def test_undo_puts_the_last_verdict_back(base):
    g = Guard()
    _request(g, 'email me at a@b.test')
    card = json.loads(_get(base + '/api/cards')[1])['cards'][0]
    _post(base + '/api/verdict', {'id': card['id'], 'verdict': 'safe'})
    status, body = _post(base + '/api/undo', {})
    assert status == 200 and body['ok'] is True
    cards = json.loads(_get(base + '/api/cards')[1])['cards']
    assert [item['id'] for item in cards] == [card['id']]


def test_unknown_verdict_and_unknown_id_are_refused(base):
    g = Guard()
    _request(g, 'email me at a@b.test')
    card = json.loads(_get(base + '/api/cards')[1])['cards'][0]
    assert _post(base + '/api/verdict', {'id': card['id'], 'verdict': 'maybe'})[0] == 409
    assert _post(base + '/api/verdict', {'id': 'nope', 'verdict': 'safe'})[0] == 409
    assert len(review_queue.records()) == 1


def test_undo_with_nothing_to_undo_is_refused(base):
    assert _post(base + '/api/undo', {})[0] == 409


def test_json_body_cannot_open_a_tag():
    payload = {"span": "</script><img src=x onerror=alert(1)>", "amp": "a&b"}
    raw = review_ui.json_body(payload)
    assert "<" not in raw and ">" not in raw
    assert "&" not in raw
    assert json.loads(raw) == payload


def test_responses_are_not_sniffable(base):
    request = urllib.request.Request(base + "/", headers={"Accept": "text/html"})
    with urllib.request.urlopen(request, timeout=5) as response:
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"
    request = urllib.request.Request(base + "/api/cards")
    with urllib.request.urlopen(request, timeout=5) as response:
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert "<" not in response.read().decode("utf-8")


def test_queued_markup_arrives_escaped(base):
    guard = Guard()
    guard.request({'messages': [{'role': 'user', 'content': 'api_key=</script><img src=x>'}]},
                  session_id='markup')
    with urllib.request.urlopen(base + '/api/cards', timeout=5) as response:
        raw = response.read().decode('utf-8')
    assert '<img' not in raw and '</script>' not in raw
    cards = json.loads(raw)['cards']
    assert cards, 'the candidate should be queued'
    assert review_ui.wire('</script>') == '&lt;/script&gt;'
