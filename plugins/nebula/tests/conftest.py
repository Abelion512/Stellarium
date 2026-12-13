"""Make the standalone plugin package importable from the monorepo checkout."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


@pytest.fixture(autouse=True)
def review_queue_in_tmp(tmp_path, monkeypatch):
    """Point the review queue at a temporary directory for every test."""
    monkeypatch.setenv("NEBULA_REVIEW_DIR", str(tmp_path / "nebula-review"))
