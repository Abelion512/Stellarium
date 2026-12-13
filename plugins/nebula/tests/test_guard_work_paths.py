"""Work paths reach the model; everything else stays masked.

A repo or workspace path is not a private value: the model has to read it to do the work, and a
placeholder there is what made a session paste tokens into terminal commands and get blocked as
"Privacy placeholder unresolved". Paths outside the session's work roots, and secrets, stay
masked, and a masked path no longer swallows the rest of its line.
"""
import os

import pytest

from nebula.guard import Guard, TOKEN

ROOT = "/srv/work/hermes-agent"


def _session(roots=(ROOT,)):
    g = Guard()
    s = g.session("paths")
    if hasattr(s, "roots"):  # base has no work-root notion: the path assertions then fail on masking
        s.roots = set(roots)
    return g, s


def test_relative_path_reaches_the_model_unchanged():
    g, s = _session()
    text = "see agent/prompt.py and hermes_cli/verify_cmd.py:12 for the hook"
    assert g.text(text, s) == text


def test_work_root_path_reaches_the_model_unchanged():
    g, s = _session()
    text = "-rw-r--r-- 1 root root 1234 Dec 13 16:00 " + ROOT + "/agent/prompt.py 518 lines"
    assert g.text(text, s) == text


def test_path_outside_work_roots_stays_masked():
    g, s = _session()
    out = g.text("key material at /home/someone/.ssh/id_rsa today", s)
    assert "/home/someone" not in out and ".ssh/id_rsa" not in out
    token = TOKEN.search(out)[0]
    assert g.sessions["paths"].entries[token].kind == "PATH"


def test_masked_path_does_not_swallow_the_rest_of_its_line():
    g, s = _session()
    out = g.text("wrote /var/log/other/run.log 518 lines to agent/prompt.py", s)
    assert "518 lines to agent/prompt.py" in out
    assert "/var/log/other/run.log" not in out


def test_path_with_spaces_stays_one_masked_span():
    g, s = _session()
    out = g.text("open /home/someone/My Documents/plan.txt please", s)
    assert "Documents/plan.txt" not in out and "plan.txt" not in out
    assert "please" in out


def test_secret_after_a_work_path_stays_masked():
    g, s = _session()
    out = g.text(ROOT + "/agent/prompt.py API_KEY=sk-abcdef1234567890", s)
    assert ROOT + "/agent/prompt.py" in out
    assert "sk-abcdef1234567890" not in out


def test_file_tool_slot_teaches_the_session_its_work_root():
    g = Guard()
    g.tool_request("read_file", {"path": ROOT + "/agent/prompt.py"}, session_id="learn")
    text = "1 from __future__ import annotations  # " + ROOT + "/agent/prompt.py"
    assert g.text(text, g.session("learn")) == text


def test_terminal_command_path_is_not_re_masked_into_an_unresolved_placeholder():
    g = Guard()
    command = "wc -l " + ROOT + "/hermes_cli/verify_cmd.py"
    g.tool_request("terminal", {"command": command}, session_id="cmd")
    assert g.text(command, g.session("cmd")) == command
    assert g.pre_tool({"command": command}) is None


def test_masked_path_still_restores_into_a_file_tool_slot():
    g = Guard()
    s = g.session("restore")
    out = g.text("open /home/someone/report.txt", s)
    token = TOKEN.search(out)[0]
    restored = g.tool_request("read_file", {"path": token}, session_id="restore")["args"]["path"]
    assert restored == "/home/someone/report.txt"
    assert g.pre_tool({"command": "cat " + token})["action"] == "block"


def test_process_working_directory_is_a_work_root():
    g = Guard()
    s = g.session("cwd")
    assert os.path.abspath(os.getcwd()) in s.roots
    probe = os.path.join(os.getcwd(), "agent", "prompt.py")
    assert g.text(probe, s) == probe

def test_a_path_masked_before_its_root_was_learned_reads_back_whole():
    """The common order: the path shows up in output, then a tool call names its directory.

    The second pass in guard.text() re-masks every remembered value, so a PATH remembered before
    the root was learned used to stay a placeholder forever, which is the loop this rule breaks.
    """
    g = Guard()
    s = g.session("late-root")
    target = "/srv/work/late/plan.txt"
    assert TOKEN.search(g.text(target, s)) is not None
    g.tool_request("read_file", {"path": target}, session_id="late-root")
    assert g.text(target, s) == target


def test_a_learned_root_does_not_open_its_siblings():
    g = Guard()
    s = g.session("sibling")
    g.tool_request("read_file", {"path": "/srv/work/team/plan.txt"}, session_id="sibling")
    out = g.text("/srv/work/other/notes.txt", s)
    assert "other" not in out
    assert TOKEN.search(out) is not None


@pytest.mark.parametrize("path", ["~/secrets/key.pem", "C:\\Users\\abel\\secret.txt"])
def test_a_home_relative_or_windows_path_is_never_a_work_path(path):
    g = Guard()
    s = g.session("home")
    out = g.text(path, s)
    assert path not in out
    assert TOKEN.search(out) is not None

def test_root_path_slot_does_not_make_every_absolute_path_a_work_path():
    """A root of "/" normalizes to an empty prefix, and startswith("" + "/") matches everything."""
    g = Guard()
    g.tool_request("read_file", {"path": "/"}, session_id="root-slot")
    out = g.text("key material at /home/someone/.ssh/id_rsa today", g.session("root-slot"))
    assert "/home/someone" not in out and ".ssh/id_rsa" not in out


def test_root_directory_slot_does_not_make_every_absolute_path_a_work_path():
    g = Guard()
    g.tool_request("list_dir", {"directory": "/"}, session_id="root-dir")
    out = g.text("key material at /home/someone/.ssh/id_rsa today", g.session("root-dir"))
    assert "/home/someone" not in out and ".ssh/id_rsa" not in out


def test_symlink_out_of_a_work_root_stays_masked(tmp_path):
    """abspath only normalizes lexically: <root>/link/id_rsa looks like work material while it
    resolves to a file outside the root."""
    g = Guard()
    root = tmp_path / "work"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "id_rsa").write_text("secret")
    (root / "link").symlink_to(outside, target_is_directory=True)
    g.tool_request("read_file", {"path": str(root / "notes.txt")}, session_id="symlink")
    text = "key material at " + str(root / "link" / "id_rsa") + " today"
    out = g.text(text, g.session("symlink"))
    assert str(root / "link" / "id_rsa") not in out
    assert "id_rsa" not in out
    assert "today" in out

def test_a_denied_call_does_not_widen_the_session_roots():
    """The guard refuses the request, so the directories it named must not become readable."""
    g = Guard()
    s = g.session("deny")
    token = TOKEN.search(g.text("open /home/someone/report.txt", s))[0]
    request = g.tool_request("terminal", {"command": "cat " + token + " /home/someone/private/notes.txt"},
                             session_id="deny")
    assert g.pre_tool(request["args"])["action"] == "block"
    assert not any("private" in root for root in s.roots)
    text = "see /home/someone/private/other.txt now"
    assert g.text(text, s) != text

def test_session_roots_stay_bounded_to_the_directories_in_use():
    """Roots describe the session's current work, not every path that ever passed through it."""
    g = Guard()
    s = g.session("grow")
    for i in range(200):
        g.tool_request("read_file", {"path": "/tmp/probe%d/file.txt" % i}, session_id="grow")
    assert len(s.roots) <= 32
    assert "/tmp/probe199/file.txt" in s.roots
    text = "see /tmp/probe199/file.txt"
    assert g.text(text, s) == text

def test_a_named_file_does_not_expose_its_siblings():
    """The file the call named is work material; the rest of its directory is not."""
    g = Guard()
    g.tool_request("read_file", {"path": "/home/someone/report.txt"}, session_id="sibling")
    s = g.session("sibling")
    named = "see /home/someone/report.txt"
    assert g.text(named, s) == named
    sibling = "see /home/someone/secret.txt now"
    assert g.text(sibling, s) != sibling


def test_a_named_directory_still_covers_the_files_under_it():
    g = Guard()
    g.tool_request("list_dir", {"directory": "/srv/work/hermes-agent"}, session_id="dir")
    s = g.session("dir")
    text = "wrote /srv/work/hermes-agent/agent/prompt.py today"
    assert g.text(text, s) == text

def test_filename_after_a_space_stays_in_the_masked_span():
    g = Guard()
    s = g.session("suffix")
    out = g.text("open /home/someone/My File.txt please", s)
    assert "File.txt" not in out
    assert "please" in out


def test_slash_bearing_prose_after_a_path_reaches_the_model():
    g = Guard()
    s = g.session("prose")
    out = g.text("at /home/someone/a.txt and/or 12/13 read/write done", s)
    assert "and/or" in out and "12/13" in out and "read/write" in out
    assert "/home/someone/a.txt" not in out


def test_a_url_after_a_path_reaches_the_model():
    g = Guard()
    s = g.session("url")
    out = g.text("at /home/someone/a.txt https://example.com/x?y=1 done", s)
    assert "https://example.com/x?y=1" in out
    assert "/home/someone/a.txt" not in out
