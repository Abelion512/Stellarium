#!/usr/bin/env python3
"""Unit tests for check_change_coverage.violations."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_change_coverage import violations  # noqa: E402


def test_code_test_and_doc_change_passes():
    files = [
        "plugins/aero/runtime/engine.py",
        "plugins/aero/tests/test_engine.py",
        "plugins/aero/docs/USAGE.md",
    ]
    assert violations(files, []) == []


def test_code_change_without_tests_fails():
    files = ["plugins/aero/runtime/engine.py", "plugins/aero/docs/USAGE.md"]
    problems = violations(files, [])
    assert len(problems) == 1
    assert "tests" in problems[0]


def test_code_change_without_docs_fails():
    files = ["plugins/aero/runtime/engine.py", "plugins/aero/tests/test_engine.py"]
    problems = violations(files, [])
    assert len(problems) == 1
    assert "docs" in problems[0]


def test_verification_doc_counts():
    files = [
        "plugins/aero/runtime/engine.py",
        "e2e/aero.spec.mjs",
        "plugins/aero/docs/VERIFICATION.md",
    ]
    assert violations(files, []) == []


def test_test_only_change_passes():
    assert violations(["plugins/aero/tests/test_engine.py"], []) == []


def test_non_python_change_passes():
    assert violations(["plugins/aero/skills/aero/SKILL.md"], []) == []


def test_js_code_change_without_tests_fails():
    files = ["plugins/aero/desktop/src/index.mjs", "plugins/aero/docs/USAGE.md"]
    problems = violations(files, [])
    assert len(problems) == 1
    assert "tests" in problems[0]


def test_ts_fixture_change_passes():
    assert violations(["plugins/aero/fixtures/transcript-directives.ts"], []) == []


def test_no_doc_needed_label_does_not_waive_tests():
    files = ["plugins/aero/runtime/engine.py"]
    problems = violations(files, ["no-doc-needed"])
    assert len(problems) == 1
    assert "tests" in problems[0]
    assert "no-doc-needed" not in problems[0]


def test_no_doc_needed_label_waives_only_docs():
    files = [
        "plugins/aero/runtime/engine.py",
        "plugins/aero/tests/test_engine.py",
    ]
    assert violations(files, ["no-doc-needed"]) == []


def test_plugin_local_e2e_counts():
    files = [
        "plugins/aero/runtime/engine.py",
        "plugins/aero/e2e/test_x.py",
        "plugins/aero/docs/USAGE.md",
    ]
    assert violations(files, []) == []


def test_root_e2e_for_other_plugin_does_not_count():
    files = [
        "plugins/aero/runtime/engine.py",
        "e2e/nebula.spec.mjs",
        "plugins/aero/docs/USAGE.md",
    ]
    problems = violations(files, [])
    assert len(problems) == 1
    assert "tests" in problems[0]
