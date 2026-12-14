"""The historical validation harness takes its corpus on stdin, not as a path."""
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "validation" / "run_matrix.py"
# A `guard.*` row stops at the retired-target branch before any guard call, so
# it exercises the harness alone. The other rows drive the mask and output
# branches the harness spends most of its lines on.
RETIRED_ROW = {"id": "synthetic-1", "plugin": "guard.retired", "category": "synthetic",
               "severity": "low", "expected": {}, "input": "synthetic"}
MASK_ROW = {"id": "synthetic-2", "plugin": "mask", "category": "pii", "severity": "high",
            "expected": {"must_not_contain": ["sample@example.com"], "minimum_replacements": 1},
            "input": "contact sample@example.com today"}
MASK_DICT_ROW = {"id": "synthetic-3", "plugin": "mask", "category": "pii", "severity": "medium",
                 "expected": {"must_equal_input": True},
                 "input": {"model": "synthetic", "messages": [{"role": "user", "content": "nothing sensitive"}]}}
# No `must_not_introduce_error`: without a Hermes runtime the guard withholds
# plain output ([GUARD_WITHHELD]), so that expectation would make the status
# depend on the environment instead of on the branch this row exercises.
OUTPUT_ROW = {"id": "synthetic-4", "plugin": "output.synthetic", "category": "out", "severity": "low",
              "expected": {}, "input": "plain output text"}


def run(corpus: str):
    return subprocess.run([sys.executable, str(SCRIPT)], input=corpus,
                          capture_output=True, text=True, check=False)


def run_bytes(corpus: bytes):
    return subprocess.run([sys.executable, str(SCRIPT)], input=corpus,
                          capture_output=True, check=False)


def corpus_text(*rows):
    return "".join(json.dumps(row) + "\n" for row in (rows or (RETIRED_ROW,)))


def results_path(stderr: str) -> Path:
    return Path(next(line for line in stderr.splitlines()
                     if line.startswith("results: ")).split("results: ", 1)[1])


def test_corpus_on_stdin_is_hashed_and_summarised():
    corpus = corpus_text()
    result = run(corpus)
    assert result.returncode == 0, result.stderr
    results = results_path(result.stderr)
    try:
        summary = json.loads(result.stdout)
        assert summary["total"] == 1
        assert summary["status"] == {"retired_target": 1}
        assert summary["source_sha256"] == hashlib.sha256(corpus.encode()).hexdigest()
    finally:
        shutil.rmtree(results.parent, ignore_errors=True)


def test_mask_and_output_branches_are_covered():
    result = run(corpus_text(MASK_ROW, MASK_DICT_ROW, OUTPUT_ROW))
    assert result.returncode == 0, result.stderr
    results = results_path(result.stderr)
    try:
        summary = json.loads(results.read_text(encoding="utf-8"))
        assert summary["total"] == 3
        assert set(summary["by_plugin"]) == {"mask", "output.synthetic"}
        rows = {row["id"]: row for row in summary["rows"]}
        assert rows["synthetic-2"]["status"] == "pass", rows["synthetic-2"]
        assert "sample@example.com" not in rows["synthetic-2"]["actual"]
        assert rows["synthetic-3"]["status"] == "pass", rows["synthetic-3"]
        assert rows["synthetic-4"]["status"] == "pass", rows["synthetic-4"]
        assert isinstance(rows["synthetic-4"]["actual"], str)
        assert "remaining_sentinels" in rows["synthetic-4"]
    finally:
        shutil.rmtree(results.parent, ignore_errors=True)


def test_results_land_in_a_directory_only_the_invoking_user_can_read():
    result = run(corpus_text())
    assert result.returncode == 0, result.stderr
    results = results_path(result.stderr)
    try:
        assert results.is_file()
        if os.name == "posix":
            assert stat.S_IMODE(results.parent.stat().st_mode) == 0o700
        assert json.loads(results.read_text(encoding="utf-8"))["source_sha256"]
    finally:
        shutil.rmtree(results.parent, ignore_errors=True)


def test_trailing_blank_lines_are_skipped():
    result = run(corpus_text() + "\n\n")
    assert result.returncode == 0, result.stderr
    results = results_path(result.stderr)
    try:
        assert json.loads(result.stdout)["total"] == 1
    finally:
        shutil.rmtree(results.parent, ignore_errors=True)


def test_a_malformed_line_names_itself_and_writes_nothing():
    result = run(corpus_text() + "not json\n")
    assert result.returncode != 0
    assert "corpus line 2 is not JSON" in result.stderr
    assert "results: " not in result.stderr


def test_invalid_utf8_names_itself_and_writes_nothing():
    result = run_bytes(corpus_text().encode() + b"\xff\xfe\n")
    assert result.returncode != 0
    assert b"corpus is not valid UTF-8" in result.stderr
    assert b"results: " not in result.stderr


def test_empty_stdin_is_refused():
    result = run("")
    assert result.returncode != 0
    assert "usage:" in result.stderr


def test_harness_takes_no_path_argument():
    source = SCRIPT.read_text(encoding="utf-8")
    assert "sys.argv" not in source
    assert "/tmp" not in source
