"""False-positive reductions: checksum/context-gated bare numbers, structure
and dict-key checks, narrower path continuation, and per-line cap containment.

All values are synthetic local fixtures.
"""
import json

import pytest

from nebula.guard import MARKER, Guard


def _masked(text):
    return Guard().request({'m': text}, session_id='fp-reductions')['request']['m']


@pytest.mark.parametrize('text', [
    'total 2800000000000000 rupiah',
    'unix_ms 1700000000000 done',
    'order 1234567890123456 shipped',
])
def test_benign_bare_numbers_unchanged(text):
    assert _masked(text) == text


def test_context_card_number_masked():
    out = _masked('card 4111 1111 1111 1111')
    assert '4111 1111 1111 1111' not in out
    assert '4111111111111111' not in out
    assert '<HG:' in out


def test_bare_luhn_number_masked_without_context():
    # 1234567899000008 is Luhn-valid; its NIK month segment digits[8:10]='99'
    # fails structure, and 'code ... end' carries no context word, so only the
    # checksum can mask it here.
    out = _masked('code 1234567899000008 end')
    assert '1234567899000008' not in out
    assert '<HG:' in out


def test_norek_context_number_masked():
    out = _masked('norek 1234567890123456')
    assert '1234567890123456' not in out
    assert '<HG:' in out


def test_contextual_number_masked_despite_invalid_structure():
    out = _masked('NIK 3201019999990001')
    assert '3201019999990001' not in out
    assert '<HG:' in out


def test_bare_nik_structure_number_masked():
    out = _masked('3201011705900001')
    assert '3201011705900001' not in out
    assert '<HG:' in out


def test_structure_values_without_secret_stay():
    request = {'id': '1234567890123456', 'type': 'message', 'model': 'synthetic',
               'messages': [{'role': 'user', 'content': 'hi'}]}
    out = Guard().request(request, session_id='fp-structure')['request']
    assert out['id'] == '1234567890123456'
    assert out['type'] == 'message'
    assert MARKER not in json.dumps(out)


def test_path_like_dict_key_without_secret_stays():
    out = Guard().request({'/some/key': 'v'}, session_id='fp-dict-key')['request']
    assert MARKER not in json.dumps(out)
    assert out['/some/key'] == 'v'


@pytest.mark.parametrize('key', ['a@b.test', '0812-3456-7890'])
def test_pii_dict_key_withholds_dict(key):
    out = Guard().request({key: 'v'}, session_id='fp-dict-pii')['request']
    assert out == MARKER
    assert key not in str(out)


def test_path_continuation_stops_at_and_or():
    out = _masked('/tmp/outside-x and/or done')
    assert 'and/or done' in out


def test_path_continuation_swallows_extensionless_dir():
    out = _masked('/outside/My Documents/subdir end')
    assert 'Documents/subdir' not in out
    assert ' end' in out


def test_oversize_multiline_masks_phone_per_line():
    # ~2000 lines under the 4096-line per-line cap, padded past the oversize bound.
    lines = [('benign line %d ' % index) + ('p' * 64) for index in range(2000)]
    lines[1000] = 'call 0812-3456-7890'
    text = '\n'.join(lines) + '\ntail line'
    assert len(text) > 131_072
    assert len(text.splitlines()) < 4096
    guard = Guard()
    out = guard.text(text, guard.session('fp-oversize'))
    assert '0812-3456-7890' not in out
    assert 'benign line 0' in out
    assert 'tail line' in out
    assert MARKER not in out


def test_oversize_pem_withheld_whole():
    guard = Guard()
    text = '-----BEGIN PRIVATE KEY-----\n' + 'A' * 140_000
    assert guard.text(text, guard.session('fp-pem')) == MARKER


def test_dense_line_withheld_without_losing_tail():
    guard = Guard()
    # ' and ' separators stop _path_end merging the paths into one span, so
    # this line still exceeds the span cap and must be withheld per line.
    dense = ' and '.join('/etc/f%d' % index for index in range(600))
    out = guard.text(dense + '\nbenign tail', guard.session('fp-dense'))
    assert 'benign tail' in out
    assert MARKER in out


def test_at_flood_falls_back_per_line():
    guard = Guard()
    out = guard.text(('a@b.test x ' * 300) + '\nbenign tail', guard.session('fp-at'))
    assert 'benign tail' in out


def test_oversize_last_line_json_without_newline_masked():
    lines = [('benign line %d ' % index) + ('p' * 64) for index in range(2000)]
    lines.append('{"name":"api_key","value":"Zx9fake1234abcd5678"}')
    text = '\n'.join(lines)
    assert len(text) > 131_072
    assert len(text.splitlines()) < 4096
    guard = Guard()
    out = guard.text(text, guard.session('fp-last-json'))
    assert 'Zx9fake1234abcd5678' not in out
    assert 'benign line 0' in out
    assert out != MARKER


def test_oversize_neighbour_line_number_context_masked():
    lines = [('benign line %d ' % index) + ('p' * 64) for index in range(2000)]
    lines[1000] = 'rekening tujuan berikut'
    lines[1001] = '1234567890123456'
    text = '\n'.join(lines) + '\ntail line'
    assert len(text) > 131_072
    guard = Guard()
    out = guard.text(text, guard.session('fp-neighbour'))
    assert '1234567890123456' not in out
    assert 'rekening tujuan berikut' in out
    assert MARKER not in out


def test_oversize_split_pem_header_withheld_whole():
    guard = Guard()
    text = '-----BEGIN PRIVATE\nKEY-----\n' + ('A' * 140_000)
    assert len(text) > 131_072
    assert guard.text(text, guard.session('fp-split-pem')) == MARKER


def test_over_line_cap_oversize_withheld_whole():
    lines = [('line %d ' % index) + ('p' * 32) for index in range(4100)]
    text = '\n'.join(lines)
    assert len(text) > 131_072
    guard = Guard()
    assert guard.text(text, guard.session('fp-line-cap')) == MARKER


def test_crlf_oversize_multiline_masks_phone_per_line():
    lines = [('benign line %d ' % index) + ('p' * 64) for index in range(2000)]
    lines[1000] = 'call 0812-3456-7890'
    text = '\r\n'.join(lines) + '\r\ntail line'
    assert len(text) > 131_072
    assert len(text.splitlines()) < 4096
    guard = Guard()
    out = guard.text(text, guard.session('fp-crlf'))
    assert '0812-3456-7890' not in out
    assert 'benign line 0' in out
    assert MARKER not in out


def test_single_line_trailing_newline_oversize_withheld():
    guard = Guard()
    assert guard.text(('a' * 140_000) + '\n', guard.session('fp-single-line')) == MARKER
