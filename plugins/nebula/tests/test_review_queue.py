"""The review queue is a bounded, purgeable record of what the guard masked.

Every test runs with ``NEBULA_REVIEW_DIR`` pointed at a temporary directory
(see ``conftest.py``), so a suite run never writes into a real Hermes home.
"""
import json
import os
import stat

from nebula import review_queue
from nebula.guard import Guard


def _records():
    path = review_queue.queue_path()
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def _request(g, content, session='s1', **extra):
    payload = {'messages': [{'role': 'user', 'content': content}]}
    payload.update(extra)
    return g.request(payload, session_id=session)['request']


def test_candidates_carry_rule_span_and_context():
    g = Guard()
    out = _request(g, 'email me at a@b.test or call 0812-3456-7890')
    assert 'a@b.test' not in str(out) and '0812-3456-7890' not in str(out)
    rows = {row['rule']: row for row in _records()}
    assert {'email', 'phone'} <= set(rows)
    email = rows['email']
    assert email['span'] == 'a@b.test'
    assert email['kind'] == 'PII'
    assert email['field'] == ''
    assert len(email['session']) == 24
    assert len(email['value_sha256']) == 64
    assert len(email['id']) == 16
    assert email['ts'].endswith('Z')
    # One line of context, with the other candidate on that line masked.
    assert 'a@b.test' in email['context']
    assert '0812-3456-7890' not in email['context']
    assert '[HG]' in email['context']


def test_same_rule_and_value_is_recorded_once():
    g = Guard()
    for _ in range(3):
        _request(g, 'write to a@b.test')
    assert len([row for row in _records() if row['rule'] == 'email']) == 1


def test_field_key_candidate_keeps_the_field_name():
    g = Guard()
    _request(g, 'hello', password='hunter2')
    rows = _records()
    assert any(row['rule'] == 'field_key' and row['field'] == 'password'
               and row['span'] == 'hunter2' and row['kind'] == 'SECRET' for row in rows)


def test_benign_text_records_nothing():
    g = Guard()
    _request(g, 'hello there, nothing private here')
    assert _records() == []


def test_record_cap_drops_new_candidates_instead_of_growing(monkeypatch):
    monkeypatch.setattr(review_queue, 'MAX_RECORDS', 2)
    g = Guard()
    for index in range(5):
        _request(g, f'write to user{index}@b.test')
    assert len(_records()) == 2


def test_byte_cap_stops_the_file_from_growing(monkeypatch):
    monkeypatch.setattr(review_queue, 'MAX_BYTES', 1)
    g = Guard()
    _request(g, 'write to a@b.test')
    assert _records() == []


def test_queue_file_and_directory_are_owner_only():
    g = Guard()
    _request(g, 'write to a@b.test')
    path = review_queue.queue_path()
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(path.parent).st_mode) == 0o700


def test_purge_removes_one_verdict_record():
    g = Guard()
    _request(g, 'write to a@b.test and call 0812-3456-7890')
    rows = _records()
    assert len(rows) == 2
    assert review_queue.purge(rows[0]['id']) == 1
    left = _records()
    assert len(left) == 1 and left[0]['id'] == rows[1]['id']


def test_session_end_purges_that_session_only():
    g = Guard()
    _request(g, 'write to a@b.test', session='s1')
    _request(g, 'write to c@d.test', session='s2')
    assert len(_records()) == 2
    g.close(session_id='s1')
    left = _records()
    assert len(left) == 1 and left[0]['span'] == 'c@d.test'


def test_unusable_queue_path_never_raises_and_still_masks(tmp_path, monkeypatch):
    blocker = tmp_path / 'not-a-directory'
    blocker.write_text('x', encoding='utf-8')
    monkeypatch.setenv('NEBULA_REVIEW_DIR', str(blocker))
    g = Guard()
    out = _request(g, 'mail a@b.test')
    assert 'a@b.test' not in str(out)
    assert review_queue.record(kind='PII', rule='email', value='x@y.test') is None


def test_records_come_back_oldest_first():
    g = Guard()
    _request(g, 'mail a@b.test')
    _request(g, 'mail c@d.test')
    rows = review_queue.records()
    assert len(rows) == 2
    assert [row['span'] for row in rows] == ['a@b.test', 'c@d.test']


def test_expired_records_are_purged():
    g = Guard()
    _request(g, 'mail a@b.test')
    path = review_queue.queue_path()
    rows = _records()
    assert rows
    for row in rows:
        row['ts'] = '2020-01-01T00:00:00Z'
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
    review_queue._STATE.path = None  # pylint: disable=protected-access
    assert review_queue.purge_expired(3600) == len(rows)
    assert review_queue.records() == []


def test_fresh_records_survive_expiry():
    g = Guard()
    _request(g, 'mail a@b.test')
    assert review_queue.purge_expired(3600) == 0
    assert len(review_queue.records()) == 1


def test_restore_puts_a_purged_record_back():
    g = Guard()
    _request(g, 'mail a@b.test')
    row = review_queue.records()[0]
    assert review_queue.purge(row['id']) == 1
    assert review_queue.records() == []
    assert review_queue.restore(row) is True
    assert [item['id'] for item in review_queue.records()] == [row['id']]


def test_restore_refuses_a_record_that_is_already_queued():
    g = Guard()
    _request(g, 'mail a@b.test')
    row = review_queue.records()[0]
    assert review_queue.restore(row) is True
    assert len(review_queue.records()) == 1
