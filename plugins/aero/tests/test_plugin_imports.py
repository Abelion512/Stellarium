"""Tests for .github/scripts/check_plugin_imports.py.

This lives in aero's suite on purpose. The failure it guards against (an undeclared
`import regex` in nebula) kills nebula's whole test suite at collection time, so a
guard living only in that suite would never report the real cause. nebula's suite
carries the same one-line guard in plugins/nebula/tests/test_repo_import_guard.py,
because CI picks plugin suites by changed paths.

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


def test_guard_scans_a_checkout_that_sits_under_a_skipped_directory_name(tmp_path):
    # CI checkouts live somewhere under the runner work dir; if any ancestor were named
    # `tests`, judging the absolute path would skip every plugin file and pass silently.
    root = _tree(tmp_path / "tests" / "checkout", {
        ".github/plugin-import-allowlist.txt": "",
        "plugins/demo/__init__.py": "import regex\n",
    })
    found = guard.violations(root)
    assert len(found) == 1
    assert "plugins/demo/__init__.py:1" in found[0]


def test_plugin_may_import_itself_by_package_name(tmp_path):
    root = _tree(tmp_path, {
        ".github/plugin-import-allowlist.txt": "",
        "plugins/aero/__init__.py": "import aero\n",
        "plugins/aero/guard.py": "import aero\n",
    })
    assert guard.violations(root) == []


def test_allowlist_path_prefix_limits_a_module_to_that_subtree(tmp_path):
    root = _tree(tmp_path, {
        ".github/plugin-import-allowlist.txt": "websockets plugins/aero/live/  # dev-only smoke\n",
        "plugins/aero/__init__.py": "",
        "plugins/aero/live/smoke.py": "import websockets\n",
        "plugins/aero/runtime.py": "import websockets\n",
    })
    found = guard.violations(root)
    assert len(found) == 1
    assert "plugins/aero/runtime.py:1" in found[0]
    assert "'websockets'" in found[0]


def test_guard_catches_constant_dynamic_imports(tmp_path):
    root = _tree(tmp_path, {
        ".github/plugin-import-allowlist.txt": "",
        "plugins/nebula/__init__.py": (
            "import importlib\n"
            "importlib.import_module('regex')\n"
            "__import__('regex')\n"
        ),
    })
    found = guard.violations(root)
    assert len(found) == 2
    assert "plugins/nebula/__init__.py:2" in found[0]
    assert "plugins/nebula/__init__.py:3" in found[1]


def test_guard_catches_dynamic_import_by_keyword(tmp_path):
    root = _tree(tmp_path, {
        ".github/plugin-import-allowlist.txt": "",
        "plugins/nebula/__init__.py": (
            "import importlib\n"
            "importlib.import_module(name='regex')\n"
        ),
    })
    found = guard.violations(root)
    assert len(found) == 1
    assert "plugins/nebula/__init__.py:2" in found[0]
    assert "'regex'" in found[0]


def test_guard_catches_dynamic_import_through_an_alias(tmp_path):
    root = _tree(tmp_path, {
        ".github/plugin-import-allowlist.txt": "",
        "plugins/nebula/__init__.py": (
            "from importlib import import_module as load\n"
            "load('regex')\n"
        ),
    })
    found = guard.violations(root)
    assert len(found) == 1
    assert "plugins/nebula/__init__.py:2" in found[0]
    assert "'regex'" in found[0]


def test_relative_dynamic_import_stays_inside_the_plugin(tmp_path):
    root = _tree(tmp_path, {
        ".github/plugin-import-allowlist.txt": "",
        "plugins/nebula/__init__.py": (
            "import importlib\n"
            "importlib.import_module('.helpers')\n"
        ),
        "plugins/nebula/helpers.py": "",
    })
    assert guard.violations(root) == []


def test_type_checking_imports_are_not_runtime_dependencies(tmp_path):
    root = _tree(tmp_path, {
        ".github/plugin-import-allowlist.txt": "",
        "plugins/demo/__init__.py": (
            "from typing import TYPE_CHECKING\n"
            "if TYPE_CHECKING:\n"
            "    import regex\n"
        ),
    })
    assert guard.violations(root) == []


def test_type_checking_does_not_hide_a_runtime_import(tmp_path):
    root = _tree(tmp_path, {
        ".github/plugin-import-allowlist.txt": "",
        "plugins/demo/__init__.py": (
            "from typing import TYPE_CHECKING\n"
            "import regex\n"
            "if TYPE_CHECKING:\n"
            "    import yaml\n"
        ),
    })
    found = guard.violations(root)
    assert len(found) == 1
    assert "plugins/demo/__init__.py:2" in found[0]


def test_bare_sibling_import_must_be_package_relative(tmp_path):
    root = _tree(tmp_path, {
        ".github/plugin-import-allowlist.txt": "",
        "plugins/nebula/__init__.py": "import guard\n",
        "plugins/nebula/guard.py": "",
    })
    found = guard.violations(root)
    assert len(found) == 1
    assert "plugins/nebula/__init__.py:1" in found[0]
    assert "from . import guard" in found[0]


def test_allowlist_scope_stops_at_a_directory_boundary(tmp_path):
    root = _tree(tmp_path, {
        ".github/plugin-import-allowlist.txt": "websockets plugins/aero/live\n",
        "plugins/aero/__init__.py": "",
        "plugins/aero/live/smoke.py": "import websockets\n",
        "plugins/aero/live_extra/smoke.py": "import websockets\n",
    })
    found = guard.violations(root)
    assert len(found) == 1
    assert "plugins/aero/live_extra/smoke.py:1" in found[0]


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
