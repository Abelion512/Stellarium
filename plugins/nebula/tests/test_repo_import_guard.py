"""Repository-wide undeclared-import guard, run from nebula's suite.

The guard itself is .github/scripts/check_plugin_imports.py; the failure it catches (an
undeclared `import regex` in nebula) kills this suite at collection time, so it cannot
live here alone. CI selects plugin suites by changed paths, so a nebula-only change
never runs the copy in aero's suite; this file makes the guard run wherever nebula's
tests run. aero's suite keeps its own copy, with the self-tests for the guard.

Run: python -m pytest plugins/nebula/tests/test_repo_import_guard.py -q
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / ".github" / "scripts"))

import check_plugin_imports as guard  # noqa: E402


def test_repository_has_no_undeclared_imports():
    found = guard.violations()
    assert not found, "Undeclared plugin imports:\n" + "\n".join(found)
