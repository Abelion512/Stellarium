#!/usr/bin/env python3
"""Unit tests for check_cross_plugin.violations."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_cross_plugin import violations  # noqa: E402


def test_single_plugin_passes():
    files = ["plugins/aero/runtime/engine.py", "plugins/aero/docs/USAGE.md"]
    assert violations(files, []) == []


def test_two_plugins_fail():
    files = ["plugins/aero/runtime/engine.py", "plugins/nebula/guard.py"]
    problems = violations(files, [])
    assert len(problems) == 1
    assert "aero" in problems[0] and "nebula" in problems[0]


def test_cross_plugin_label_overrides():
    files = ["plugins/aero/runtime/engine.py", "plugins/nebula/guard.py"]
    assert violations(files, ["cross-plugin"]) == []


def test_root_and_scripts_changes_do_not_count():
    files = ["AGENTS.md", "scripts/check-plugin", ".github/workflows/ci.yml"]
    assert violations(files, []) == []


def test_empty_diff_passes():
    assert violations([], []) == []
