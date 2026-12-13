"""A session's work paths stay readable; every other path stays masked, and no wider than the path.

The guard masks filesystem paths so the model never repeats a private location. A path the model
was just pointed at is work material: masking it back made the model paste a placeholder into a
terminal command, which the guard then blocked as an unresolved placeholder. These tests hold both
sides of that line, and hold the line's width: the mask covers the path, never the rest of the line.
"""
import os

import pytest

from nebula.guard import TOKEN, Guard


def _masked(text):
    return TOKEN.search(text) is not None


def test_a_path_under_the_working_directory_is_not_masked():
    g = Guard(); s = g.session('a')
    path = os.path.join(os.getcwd(), 'notes', 'plan.txt')
    assert g.text(path, s) == path


def test_a_path_outside_the_work_roots_stays_masked():
    g = Guard(); s = g.session('a')
    out = g.text('/etc/shadow', s)
    assert '/etc/shadow' not in out
    assert _masked(out)


def test_the_mask_stops_at_the_path_not_the_end_of_the_line():
    g = Guard(); s = g.session('a')
    out = g.text('/etc/passwd and then please continue', s)
    assert '/etc/passwd' not in out
    assert out.endswith(' and then please continue')


def test_a_spaced_path_is_masked_whole():
    g = Guard(); s = g.session('a')
    out = g.text('/srv/private/My Documents/plan.txt then continue', s)
    assert '/srv/private' not in out
    assert 'My Documents' not in out
    assert out.endswith(' then continue')


def test_a_tool_call_teaches_the_directory_it_names(tmp_path):
    g = Guard(); s = g.session('a')
    target = str(tmp_path / 'plan.txt')
    assert _masked(g.text(target, s)), 'a path the model was not pointed at is still private'
    g.tool_request('read_file', {'path': target}, session_id='a')
    assert g.text(target, s) == target


def test_a_shell_command_teaches_the_directory_it_names(tmp_path):
    g = Guard(); s = g.session('a')
    g.tool_request('terminal', {'command': f'ls {tmp_path}/logs'}, session_id='a')
    assert g.text(f'{tmp_path}/logs/app.log', s) == f'{tmp_path}/logs/app.log'


@pytest.mark.parametrize('path', ['~/secrets/key.pem', 'C:\\Users\\abel\\secret.txt'])
def test_a_home_relative_or_windows_path_is_never_a_work_path(path):
    g = Guard(); s = g.session('a')
    out = g.text(path, s)
    assert path not in out
    assert _masked(out)


def test_a_learned_root_does_not_open_its_siblings(tmp_path):
    g = Guard(); s = g.session('a')
    work = tmp_path / 'work'
    g.tool_request('read_file', {'path': str(work / 'plan.txt')}, session_id='a')
    sibling = str(tmp_path / 'private' / 'notes.txt')
    out = g.text(sibling, s)
    assert 'private' not in out
    assert _masked(out)
