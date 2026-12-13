import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from nebula.validation.run_matrix import _resolve_input_path, _resolve_output_path, _write_summary


class RunMatrixTest(unittest.TestCase):
    def test_resolve_input_path_accepts_file_in_cwd(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir).resolve()
            target = tmp / "cases.jsonl"
            target.write_text("{}\n", encoding="utf-8")
            old_cwd = Path.cwd()
            try:
                os.chdir(tmp)
                resolved = _resolve_input_path("cases.jsonl")
                self.assertEqual(resolved, target)
            finally:
                os.chdir(old_cwd)

    def test_resolve_input_path_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir).resolve()
            sub = tmp / "sub"
            sub.mkdir()
            outside = tmp / "outside.jsonl"
            outside.write_text("{}\n", encoding="utf-8")
            old_cwd = Path.cwd()
            try:
                os.chdir(sub)
                with self.assertRaises(ValueError):
                    _resolve_input_path("../outside.jsonl")
            finally:
                os.chdir(old_cwd)

    def test_resolve_output_path_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir).resolve()
            sub = tmp / "sub"
            sub.mkdir()
            old_cwd = Path.cwd()
            try:
                os.chdir(sub)
                with self.assertRaises(ValueError):
                    _resolve_output_path("../escape.json")
            finally:
                os.chdir(old_cwd)

    def test_write_summary_removes_temp_file_on_write_error(self):
        created: list[Path] = []
        real_ntf = tempfile.NamedTemporaryFile

        class FailingTempFile:
            def __init__(self, *args, **kwargs):
                self._inner = real_ntf(*args, **kwargs)
                self.name = self._inner.name
                created.append(Path(self.name))

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                self._inner.close()
                return False

            def write(self, _data):
                raise OSError("disk full")

        with mock.patch("nebula.validation.run_matrix.tempfile.NamedTemporaryFile", FailingTempFile):
            with self.assertRaises(OSError):
                _write_summary("{}", None)

        self.assertEqual(len(created), 1)
        self.assertFalse(created[0].exists())

    def test_run_matrix_cli_writes_temp_results_and_prints_summary(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            cases = tmp / "cases.jsonl"
            cases.write_text(
                json.dumps(
                    {
                        "id": "smoke-1",
                        "plugin": "mask",
                        "category": "benign",
                        "severity": "low",
                        "input": "hello world",
                        "expected": {"must_not_contain": ["SECRET"], "must_equal_input": True},
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            script = Path(__file__).resolve().parents[1] / "validation" / "run_matrix.py"
            res = subprocess.run(
                [sys.executable, str(script), "cases.jsonl"],
                cwd=tmp,
                capture_output=True,
                text=True,
                check=True,
            )
            summary = json.loads(res.stdout)
            self.assertEqual(summary["total"], 1)
            self.assertEqual(summary["status"].get("pass"), 1)

            output_lines = [
                line.removeprefix("Results written to ").strip()
                for line in res.stderr.splitlines()
                if line.startswith("Results written to ")
            ]
            self.assertEqual(len(output_lines), 1)
            output_file = Path(output_lines[0])
            try:
                self.assertTrue(output_file.is_file())
                written = json.loads(output_file.read_text(encoding="utf-8"))
                self.assertEqual(written["total"], 1)
                self.assertEqual(len(written["rows"]), 1)
                self.assertEqual(written["rows"][0]["id"], "smoke-1")
            finally:
                output_file.unlink(missing_ok=True)

    def test_run_matrix_cli_supports_explicit_output_in_cwd(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            cases = tmp / "cases.jsonl"
            cases.write_text(
                json.dumps(
                    {
                        "id": "smoke-2",
                        "plugin": "mask",
                        "category": "benign",
                        "severity": "low",
                        "input": "hello world",
                        "expected": {"must_not_contain": ["SECRET"], "must_equal_input": True},
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            script = Path(__file__).resolve().parents[1] / "validation" / "run_matrix.py"
            subprocess.run(
                [sys.executable, str(script), "cases.jsonl", "--output", "results.json"],
                cwd=tmp,
                capture_output=True,
                text=True,
                check=True,
            )
            written = json.loads((tmp / "results.json").read_text(encoding="utf-8"))
            self.assertEqual(written["total"], 1)
            self.assertEqual(written["rows"][0]["id"], "smoke-2")
