"""The review queue's edge cases: permissions, short writes, caps, undo and rollback.

Each test runs with ``NEBULA_REVIEW_DIR`` pointed at a temporary directory by the
suite's conftest, so nothing here touches a real Hermes home.
"""
import http.client
import json
import math
import os
import stat
import threading
import time
import urllib.request
from unittest.mock import patch

import pytest

from nebula import review_queue, review_ui
from nebula.guard import Guard


def _rows():
    path = review_queue.queue_path()
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def _request(guard, content, session='s1'):
    return guard.request({'messages': [{'role': 'user', 'content': content}]}, session_id=session)['request']


def test_existing_permissions_are_tightened():
    path = review_queue.queue_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o777)
    path.write_text(json.dumps({'id': 'old', 'rule': 'email', 'span': 'x@y.test',
                                'ts': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}) + '\n',
                    encoding='utf-8')
    os.chmod(path, 0o666)
    assert review_queue.record(kind='PII', rule='phone', value='0812-3456-7890') is not None
    assert stat.S_IMODE(os.stat(path).st_mode) == review_queue.FILE_MODE
    assert stat.S_IMODE(os.stat(path.parent).st_mode) == review_queue.DIR_MODE


def test_a_short_write_still_writes_the_whole_row(monkeypatch):
    real_write = os.write

    def tiny_write(handle, data):
        return real_write(handle, bytes(data[:1]))

    monkeypatch.setattr(review_queue.os, 'write', tiny_write)
    assert review_queue.record(kind='PII', rule='email', value='a@b.test') is not None
    assert _rows(), 'the row must be complete, not truncated'


def test_ttl_is_capped_at_the_documented_ceiling(monkeypatch):
    monkeypatch.setenv(review_queue.ENV_TTL, '999999')
    assert review_queue.ttl_seconds() == review_queue.MAX_TTL_HOURS * 3600


def test_an_unparsable_stamp_counts_as_expired():
    path = review_queue.queue_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'id': 'bad', 'rule': 'email', 'span': 'a@b.test', 'ts': 'nonsense'}) + '\n',
                    encoding='utf-8')
    assert review_queue.purge_expired() == 1
    assert _rows() == []


def test_dedupe_keeps_one_row_per_session():
    first = review_queue.record(kind='PII', rule='email', value='a@b.test', session='one')
    second = review_queue.record(kind='PII', rule='email', value='a@b.test', session='two')
    assert first and second and first != second
    assert review_queue.record(kind='PII', rule='email', value='a@b.test', session='one') is None
    review_queue.purge_session('one')
    assert [row['session'] for row in _rows()] == ['two']


def test_a_denied_request_takes_its_candidates_off_disk():
    guard = Guard()
    payload = {'messages': [{'role': 'user', 'content': 'mail a@b.test'},
                            {'role': 'user', 'content': [{'type': 'image_url',
                                                          'image_url': {'url': 'data:image/png;base64,AAAA'}}]}]}
    verdict = guard.required_policy('request', request=payload)
    assert verdict['allow'] is False
    assert _rows() == [], 'a rolled-back request must not leave candidates behind'


def test_an_evicted_session_takes_its_candidates_off_disk():
    guard = Guard()
    guard.limits = (guard.limits[0], guard.limits[1], guard.limits[2], 0.0)
    _request(guard, 'mail a@b.test', session='evict-me')
    assert _rows()
    time.sleep(0.01)
    guard.session('other')  # any call sweeps expired sessions
    assert _rows() == []


def test_a_structural_key_candidate_is_recorded():
    guard = Guard()
    guard.request({'role': 'a@b.test'}, session_id='structural')
    rules = {row['rule'] for row in _rows()}
    assert 'structural_key' in rules


def test_an_attached_curl_credential_is_masked():
    guard = Guard()
    out = _request(guard, 'curl -uadmin:pw123 http://h')
    assert 'admin:pw123' not in str(out)
    out = _request(guard, 'curl -url http://h -u admin:pw123')
    assert 'admin:pw123' not in str(out)


def test_line_context_stays_centred_on_a_late_candidate():
    guard = Guard()
    line = ' ' * 120 + 'note api_key=Zx9fake1234abcd5678 trailing words here'
    guard.request({'messages': [{'role': 'user', 'content': line}]}, session_id='context')
    context = next(row['context'] for row in _rows() if row['rule'] == 'field_name')
    assert len(context) <= review_queue.MAX_CONTEXT
    assert 'api_key' in context


def test_card_reports_a_sub_hour_remainder_in_minutes():
    now = time.time()
    row = {'id': 'x', 'rule': 'email', 'span': 'a@b.test', 'kind': 'PII', 'context': '',
           'field': '', 'ts': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now - 60))}
    card = review_ui._card(row)  # pylint: disable=protected-access
    assert card['ttl_seconds'] > 0
    assert card['expires_in_minutes'] >= 1


def test_undo_window_is_bounded():
    review_ui._UNDO.clear()  # pylint: disable=protected-access
    guard = Guard()
    _request(guard, 'mail a@b.test')
    record_id = _rows()[0]['id']
    assert review_ui.verdict(record_id, 'safe')
    review_ui._UNDO[-1]['undone_at'] = time.time() - review_ui.UNDO_WINDOW_SECONDS - 1  # pylint: disable=protected-access
    assert review_ui.undo() is False
    assert _rows() == []


def test_a_failed_undo_keeps_the_row_for_a_retry():
    review_ui._UNDO.clear()  # pylint: disable=protected-access
    guard = Guard()
    _request(guard, 'mail a@b.test')
    record_id = _rows()[0]['id']
    assert review_ui.verdict(record_id, 'safe')
    with patch.object(review_queue, 'restore', return_value=False):
        assert review_ui.undo() is False
    assert len(review_ui._UNDO) == 1  # pylint: disable=protected-access
    assert review_ui.undo() is True
    assert [row['id'] for row in _rows()] == [record_id]


def test_an_out_of_range_port_falls_back_to_the_default(monkeypatch):
    monkeypatch.setenv(review_ui.ENV_PORT, '99999')
    with patch.object(review_ui.http_server, 'HTTPServer') as server:
        review_ui.make_server()
    assert server.call_args[0][0][1] == review_ui.DEFAULT_PORT


@pytest.fixture(name='live')
def _live_server():
    review_ui._UNDO.clear()  # pylint: disable=protected-access
    httpd = review_ui.make_server('127.0.0.1', 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield httpd.server_address[1]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_an_oversized_content_length_is_refused(live):
    connection = http.client.HTTPConnection('127.0.0.1', live, timeout=10)
    try:
        connection.putrequest('POST', '/api/verdict')
        connection.putheader('Content-Length', '100000000')
        connection.endheaders()
        response = connection.getresponse()
        assert response.status == 400
    finally:
        connection.close()


def test_the_cards_endpoint_survives_a_reload(live):
    with urllib.request.urlopen('http://127.0.0.1:%d/api/cards' % live, timeout=5) as response:
        payload = json.loads(response.read().decode('utf-8'))
    assert payload['cards'] == []
    assert payload['can_undo'] == 0


def test_only_a_loopback_host_is_served():
    assert review_ui.host_allowed('127.0.0.1:8765')
    assert review_ui.host_allowed('localhost:8765')
    assert review_ui.host_allowed('[::1]:8765')
    assert not review_ui.host_allowed('evil.example:8765')
    assert not review_ui.host_allowed('')


def test_a_withheld_payload_becomes_a_reviewable_candidate():
    guard = Guard()
    guard.request({'messages': [{'role': 'user', 'content': 'x' * 131_074}]}, session_id='big')
    row = next(item for item in _rows() if item['rule'] == 'oversize_text')
    assert len(row['span']) == review_queue.MAX_SPAN
    assert 'withheld whole' in row['context']


def _pending():
    path = review_queue._pending_path()  # pylint: disable=protected-access
    if not path.is_file():
        return []
    return [json.loads(line).get('session') or json.loads(line)['record']
            for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def test_a_failed_purge_is_retried_on_the_next_operation(monkeypatch):
    review_queue.record(kind='PII', rule='email', value='a@b.test', session='doomed')
    working_write = review_queue._write  # pylint: disable=protected-access

    def broken_write(path, rows):
        raise OSError('disk gone')

    monkeypatch.setattr(review_queue, '_write', broken_write)
    assert review_queue.purge_session('doomed') == 0
    assert _pending() == ['doomed'], 'the nonce must survive the failed rewrite'

    monkeypatch.setattr(review_queue, '_write', working_write)
    review_queue.purge_expired()  # any queue operation retries the pending purge
    assert _pending() == []
    assert _rows() == []


def test_pending_purges_are_bounded():
    for index in range(review_queue.MAX_PENDING + 5):
        assert review_queue.defer_purge('session-%d' % index)
    pending = _pending()
    assert len(pending) == review_queue.MAX_PENDING
    assert 'session-0' not in pending
    assert pending[-1] == 'session-%d' % (review_queue.MAX_PENDING + 4)


def test_close_writes_down_a_purge_it_cannot_finish(monkeypatch):
    guard = Guard()
    _request(guard, 'mail a@b.test', session='closing')
    assert _rows()
    working_write = review_queue._write  # pylint: disable=protected-access

    def broken_write(path, rows):
        raise OSError('disk gone')

    monkeypatch.setattr(review_queue, '_write', broken_write)
    guard.close('closing')
    assert _pending(), 'close must leave the nonce behind when the rewrite fails'
    stranded = _pending()[0]

    monkeypatch.setattr(review_queue, '_write', working_write)
    _request(Guard(), 'mail c@d.test', session='next')  # the next operation retries it
    assert _pending() == []
    assert all(row['session'] != stranded for row in _rows())


def test_a_rolled_back_request_purges_even_after_the_window_wraps(monkeypatch):
    from nebula import guard as guard_module

    monkeypatch.setattr(guard_module, 'RECORD_WINDOW', 8)
    guard = Guard()
    session = guard.session('long-lived')
    snapshot = guard._snapshot_session(session)  # pylint: disable=protected-access
    for index in range(20):
        guard._record(session, kind='PII', rule='email', value='user%d@b.test' % index)  # pylint: disable=protected-access
    assert len(session.recent) == 8, 'the window must actually wrap for this test to mean anything'
    assert session.recent[0][0] > 1, 'the oldest retained id is past the snapshot'
    guard._restore_session(session, snapshot)  # pylint: disable=protected-access
    assert _rows() == [], 'a rollback must not leave candidates behind when the window wrapped'


def test_a_row_with_an_unusable_position_does_not_raise():
    path = review_queue.queue_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    rows = [{'id': 'a', 'pos': 'not-a-number', 'ts': now, 'span': 'x', 'rule': 'email'},
            {'id': 'b', 'pos': 3, 'ts': now, 'span': 'y', 'rule': 'phone'}]
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
    # The unusable row keeps its file position (index 0) instead of sorting anywhere else.
    assert [row['id'] for row in review_queue.records()] == ['a', 'b']


def test_a_huge_position_does_not_kill_the_cards_endpoint():
    path = review_queue.queue_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    rows = [{'id': 'huge', 'pos': int('9' * 401), 'ts': now, 'span': 'x', 'rule': 'email'},
            {'id': 'small', 'pos': 1, 'ts': now, 'span': 'y', 'rule': 'phone'}]
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
    # float() refuses a 401-digit integer; the row falls back to its file position, so it
    # stays first instead of raising through the cards endpoint.
    assert [row['id'] for row in review_queue.records()] == ['huge', 'small']
    assert len(review_ui.cards()) == 2


def test_a_boolean_position_falls_back_to_the_file_index():
    path = review_queue.queue_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    rows = [{'id': 'row%d' % index, 'pos': index, 'ts': now, 'span': 'x', 'rule': 'email'}
            for index in range(5)]
    rows.append({'id': 'bool', 'pos': True, 'ts': now, 'span': 'y', 'rule': 'phone'})
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
    # float(True) is 1.0, which would put the last row second; the fallback keeps it last.
    assert [row['id'] for row in review_queue.records()][-1] == 'bool'
    assert [row['id'] for row in review_queue.records()][:5] == ['row%d' % index for index in range(5)]


def test_a_failed_rollback_purge_is_deferred(monkeypatch):
    guard = Guard()
    session = guard.session('rollback')
    snapshot = guard._snapshot_session(session)  # pylint: disable=protected-access
    guard._record(session, kind='PII', rule='email', value='a@b.test')  # pylint: disable=protected-access
    working_write = review_queue._write  # pylint: disable=protected-access

    def broken_write(path, rows):
        raise OSError('disk gone')

    monkeypatch.setattr(review_queue, '_write', broken_write)
    guard._restore_session(session, snapshot)  # pylint: disable=protected-access
    assert _pending(), 'a purge that failed must be written down'

    monkeypatch.setattr(review_queue, '_write', working_write)
    review_queue.purge_expired()
    assert _rows() == []


def test_a_failed_rollback_defers_only_the_rolled_back_record(monkeypatch):
    guard = Guard()
    session = guard.session('live')
    kept = guard._record(session, kind='PII', rule='email', value='kept@b.test')  # pylint: disable=protected-access
    snapshot = guard._snapshot_session(session)  # pylint: disable=protected-access
    rolled = guard._record(session, kind='PII', rule='phone', value='0812-3456-7890')  # pylint: disable=protected-access
    working_write = review_queue._write  # pylint: disable=protected-access

    def broken_write(path, rows):
        raise OSError('disk gone')

    monkeypatch.setattr(review_queue, '_write', broken_write)
    guard._restore_session(session, snapshot)  # pylint: disable=protected-access
    assert _pending() == [rolled], 'only the rolled-back id is deferred, not the session'

    monkeypatch.setattr(review_queue, '_write', working_write)
    review_queue.purge_expired()
    assert [row['id'] for row in _rows()] == [kept], 'the row staged before the snapshot stays' 


def test_a_bad_stamp_never_puts_infinity_on_the_wire():
    card = review_ui._card({'id': 'x', 'ts': 'nonsense', 'span': 'a', 'rule': 'email'})  # pylint: disable=protected-access
    assert math.isfinite(card['age_hours'])
    assert math.isfinite(card['expires_in_hours'])
    json.dumps(card, allow_nan=False)
