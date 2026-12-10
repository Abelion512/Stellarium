"""Tests for .github/scripts/check_plugin_imports.py.

This lives in aero's suite on purpose. The failure it guards against (an undeclared
`import regex` in nebula) kills nebula's whole test suite at collection time, so a
guard living in that suite would never run. aero's job still runs and reports the
real cause.

Run: python -m pytest plugins/aero/tests/test_plugin_imports.py -q
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / ".github" / "scripts"))

import check_plugin_imports as guard  # noqa: E402


def test_repository_has_no_undeclared_imports():
    found = guard.violations()
    assert not found, "Undeclared plugin imports:\n" + "\n".join(found)


def _tree(tmp_path: Path, files: dict) -> Path:
    for rel, body in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    return tmp_path


def test_guard_catches_the_regex_regression(tmp_path):
    root = _tree(tmp_path, {
        ".github/plugin-import-allowlist.txt": "agent\n",
        "plugins/nebula/__init__.py": "",
        "plugins/nebula/_credentials.py": "from __future__ import annotations\nimport regex as re\n",
    })
    found = guard.violations(root)
    assert len(found) == 1
    assert "plugins/nebula/_credentials.py:2" in found[0]
    assert "'regex'" in found[0]
    assert "plugin-import-allowlist.txt" in found[0]


def test_guard_accepts_stdlib_local_and_allowlisted(tmp_path):
    root = _tree(tmp_path, {
        ".github/plugin-import-allowlist.txt": "agent  # host SDK\n",
        "plugins/demo/__init__.py": "from .guard import GUARD\nimport json\n",
        "plugins/demo/guard.py": "import re\nfrom agent import hooks\nfrom . import _patterns\n",
        "plugins/demo/_patterns.py": "from urllib.parse import unquote\n",
    })
    assert guard.violations(root) == []


def test_guard_ignores_test_and_e2e_harnesses(tmp_path):
    root = _tree(tmp_path, {
        ".github/plugin-import-allowlist.txt": "",
        "plugins/demo/__init__.py": "",
        "plugins/demo/tests/test_x.py": "import pytest\n",
        "plugins/demo/e2e/conftest.py": "import abelion_e2e_support\n",
    })
    assert guard.violations(root) == []


def test_cli_exit_code_is_nonzero_on_violation(tmp_path, monkeypatch, capsys):
    root = _tree(tmp_path, {
        ".github/plugin-import-allowlist.txt": "",
        "plugins/demo/__init__.py": "import regex\n",
    })
    monkeypatch.setattr(guard, "ROOT", root)
    monkeypatch.setattr(guard, "ALLOWLIST", root / ".github" / "plugin-import-allowlist.txt")
    assert guard.main() == 1
    out = capsys.readouterr().out
    assert "regex" in out and "plugins/demo/__init__.py:1" in out
