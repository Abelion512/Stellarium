"""The historical validation harness takes its corpus on stdin, not as a path."""
import hashlib
import json
import shutil
import stat
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "validation" / "run_matrix.py"
# A `guard.*` row stops at the retired-target branch before any guard call, so
# these tests exercise the harness itself without a Hermes runtime.
ROW = {"id": "synthetic-1", "plugin": "guard.retired", "category": "synthetic",
       "severity": "low", "expected": {}, "input": "synthetic"}


def run(corpus: str):
    return subprocess.run([sys.executable, str(SCRIPT)], input=corpus,
                          capture_output=True, text=True, check=False)


def corpus_text():
    return json.dumps(ROW) + "\n"


def results_path(stderr: str) -> Path:
    return Path(next(line for line in stderr.splitlines()
                     if line.startswith("results: ")).split("results: ", 1)[1])


def test_corpus_on_stdin_is_hashed_and_summarised():
    corpus = corpus_text()
    result = run(corpus)
    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary["total"] == 1
    assert summary["status"] == {"retired_target": 1}
    assert summary["source_sha256"] == hashlib.sha256(corpus.encode()).hexdigest()


def test_results_land_in_a_directory_only_the_invoking_user_can_read():
    result = run(corpus_text())
    assert result.returncode == 0, result.stderr
    results = results_path(result.stderr)
    try:
        assert results.is_file()
        assert stat.S_IMODE(results.parent.stat().st_mode) == 0o700
        assert json.loads(results.read_text(encoding="utf-8"))["source_sha256"]
    finally:
        shutil.rmtree(results.parent, ignore_errors=True)


def test_empty_stdin_is_refused():
    result = run("")
    assert result.returncode != 0
    assert "usage:" in result.stderr


def test_harness_takes_no_path_argument():
    source = SCRIPT.read_text(encoding="utf-8")
    assert "sys.argv" not in source
    assert "/tmp" not in source
