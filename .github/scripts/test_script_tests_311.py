"""The gate must require the script-tests-311 job that CI relies on."""
import unittest

import merge_gate

CI_WORKFLOW = ".github/workflows/ci.yml"
DETAILS_BASE = "https://example.invalid/acme/widgets/actions/runs/"


def _check(name, kind, value, run):
    return {"name": name, "status": "completed", "conclusion": "success",
            "app": {"slug": value if kind == "app" else "github-actions"},
            "details_url": DETAILS_BASE + str(run) + "/job/2"}


def _green():
    checks, workflows = [], {}
    for run, (name, (kind, value)) in enumerate(merge_gate.EXPECTED_SOURCES.items(), 1):
        checks.append(_check(name, kind, value, run))
        if kind == "workflow":
            workflows[str(run)] = value[0]
    threads = [{"id": "t1", "isResolved": True, "path": "a.py"}]
    reviews = [{"user": {"login": "reviewer", "type": "User"}, "state": "APPROVED",
                "commit_id": "a" * 40, "submitted_at": "2026-01-01T00:00:00Z"}]
    return checks, workflows, threads, reviews


def _pr():
    return {"draft": False, "mergeable": True, "user": {"login": "author"},
            "head": {"sha": "a" * 40}}


class ScriptTests311ExpectedTest(unittest.TestCase):
    def test_registered_as_a_trusted_ci_check(self):
        self.assertIn("script-tests-311", merge_gate.EXPECTED_SOURCES)
        self.assertEqual(merge_gate.EXPECTED_SOURCES["script-tests-311"], ("workflow", (CI_WORKFLOW,)))

    def test_gate_is_green_with_the_check_present(self):
        checks, workflows, threads, reviews = _green()
        ok, reasons = merge_gate.evaluate(_pr(), checks, threads, reviews, workflows=workflows)
        self.assertTrue(ok, reasons)

    def test_gate_blocks_when_the_check_disappears(self):
        checks, workflows, threads, reviews = _green()
        checks = [item for item in checks if item["name"] != "script-tests-311"]
        ok, reasons = merge_gate.evaluate(_pr(), checks, threads, reviews, workflows=workflows)
        self.assertFalse(ok)
        self.assertTrue(any("script-tests-311" in reason for reason in reasons))


if __name__ == "__main__":
    unittest.main()
