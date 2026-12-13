import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from nebula.validation.run_matrix import _resolve_input_path


class RunMatrixTest(unittest.TestCase):
    def test_resolve_input_path_accepts_file_in_cwd(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir).resolve()
            target = tmp / "cases.jsonl"
            target.write_text("{}\n", encoding="utf-8")
            old_cwd = Path.cwd()
            try:
                import os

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
                import os

                os.chdir(sub)
                with self.assertRaises(ValueError):
                    _resolve_input_path("../outside.jsonl")
            finally:
                os.chdir(old_cwd)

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
            for line in res.stderr.splitlines():
                if line.startswith("Results written to "):
                    Path(line.removeprefix("Results written to ").strip()).unlink(missing_ok=True)
