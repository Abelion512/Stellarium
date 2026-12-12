"""Synthetic-only tests for the merge gate decision logic."""
import unittest
from unittest.mock import patch

import merge_gate
from merge_gate import EXPECTED_SOURCES, evaluate, is_bot, latest_review_states

DETAILS_BASE = "https://example.invalid/acme/widgets/actions/runs/"


def check(name: str, status: str = "completed", conclusion: str = "success", slug: str = "github-actions", run: int = 1) -> dict:
    return {"name": name, "status": status, "conclusion": conclusion,
            "app": {"slug": slug},
            "details_url": DETAILS_BASE + str(run) + "/job/2"}


def pr(**changes) -> dict:
    value = {"draft": False, "mergeable": True,
             "user": {"login": "author"}, "head": {"sha": "a" * 40}}
    value.update(changes)
    return value


def workflows_for(checks: list[dict]) -> dict[str, str]:
    mapping = {}
    for index, item in enumerate(checks, 1):
        name = item["name"]
        source = EXPECTED_SOURCES.get(name)
        if source and source[0] == "workflow":
            mapping[str(index)] = source[1][0]
    return mapping


def green_inputs():
    checks = []
    run = 1
    for name, (kind, _value) in EXPECTED_SOURCES.items():
        checks.append(check(name, slug=(_value if kind == "app" else "github-actions"), run=run))
        run += 1
    threads = [{"id": "t1", "isResolved": True, "path": "a.py"}]
    reviews = [
        {"user": {"login": "reviewer", "type": "User"}, "state": "APPROVED",
         "commit_id": "a" * 40, "submitted_at": "2026-01-01T00:00:00Z"},
        {"user": {"login": "author", "type": "User"}, "state": "APPROVED",
         "commit_id": "a" * 40, "submitted_at": "2026-01-01T00:00:01Z"},
        {"user": {"login": "sourcery-ai[bot]", "type": "Bot"}, "state": "APPROVED",
         "commit_id": "a" * 40, "submitted_at": "2026-01-01T00:00:02Z"},
    ]
    return checks, threads, reviews


class MergeGateTest(unittest.TestCase):
    def test_green_when_all_conditions_met(self):
        ok, reasons = evaluate(pr(), *green_inputs(), workflows=workflows_for(green_inputs()[0]))
        self.assertTrue(ok, reasons)
        self.assertEqual(reasons, [])

    def test_run_re_accepts_singular_and_plural_job_paths(self):
        for url in ("/actions/runs/123/job/456", "/actions/runs/123/jobs/456"):
            with self.subTest(url=url):
                match = merge_gate.RUN_RE.search(url)
                self.assertIsNotNone(match)
                self.assertEqual(match.group(1), "123")

    def test_plural_jobs_details_url_is_trusted(self):
        checks, threads, reviews = green_inputs()
        checks[0]["details_url"] = DETAILS_BASE + "1/jobs/2"
        ok, reasons = evaluate(pr(), checks, threads, reviews, workflows=workflows_for(checks))
        self.assertTrue(ok, reasons)

    def test_missing_author_login_blocks(self):
        checks, threads, reviews = green_inputs()
        for user in ({"login": None}, {}, None):
            with self.subTest(user=user):
                ok, reasons = evaluate(pr(user=user), checks, threads, reviews,
                                       workflows=workflows_for(checks))
                self.assertFalse(ok)
                self.assertTrue(any("author" in reason for reason in reasons))

    def test_skipped_review_app_checks_are_allowed(self):
        checks, threads, reviews = green_inputs()
        for name in merge_gate.REVIEW_APP_CHECKS:
            item = next((entry for entry in checks if entry["name"] == name), None)
            if item is None:
                checks.append(check(name, conclusion="skipped", slug="socketdev", run=len(checks) + 1))
            else:
                item["conclusion"] = "skipped"
        ok, reasons = evaluate(pr(), checks, threads, reviews, workflows=workflows_for(checks))
        self.assertTrue(ok, reasons)

    def test_failed_pending_and_untrusted_checks_block(self):
        checks, threads, reviews = green_inputs()
        checks[0]["conclusion"] = "failure"
        ok, reasons = evaluate(pr(), checks, threads, reviews, workflows=workflows_for(green_inputs()[0]))
        self.assertFalse(ok)
        self.assertTrue(any("Validate PR title" in reason for reason in reasons))
        checks[0] = check("Validate PR title", status="in_progress", conclusion=None)
        ok, reasons = evaluate(pr(), checks, threads, reviews, workflows=workflows_for(green_inputs()[0]))
        self.assertFalse(ok)
        self.assertTrue(any("status=in_progress" in reason for reason in reasons))
        checks, threads, reviews = green_inputs()
        checks[0]["details_url"] = DETAILS_BASE + "999/job/2"
        ok, reasons = evaluate(pr(), checks, threads, reviews, workflows=workflows_for(green_inputs()[0]))
        self.assertFalse(ok)
        self.assertTrue(any("untrusted" in reason for reason in reasons))

    def test_own_gate_job_is_ignored_but_lookalikes_are_not(self):
        checks, threads, reviews = green_inputs()
        base = len(checks)
        own = check("evaluate", status="in_progress", conclusion=None, run=900)
        own_failed = check("evaluate", conclusion="failure", run=901)
        flows = workflows_for(checks)
        flows["900"] = merge_gate.GATE_WORKFLOW
        flows["901"] = merge_gate.GATE_WORKFLOW
        ok, reasons = evaluate(pr(), checks + [own, own_failed], threads, reviews, workflows=flows)
        self.assertTrue(ok, reasons)
        self.assertEqual(len(checks), base)
        other = check("evaluate", conclusion="failure", run=902)
        flows["902"] = ".github/workflows/other.yml"
        ok, reasons = evaluate(pr(), checks + [other], threads, reviews, workflows=flows)
        self.assertFalse(ok)
        forged = check("evaluate", conclusion="failure", slug="evil-app", run=900)
        ok, reasons = evaluate(pr(), checks + [forged], threads, reviews, workflows=flows)
        self.assertFalse(ok)
        ok, reasons = evaluate(pr(), checks + [own_failed], threads, reviews, workflows=flows,
                               changed_files={merge_gate.GATE_WORKFLOW})
        self.assertFalse(ok)

    def test_changed_files_keep_rename_sources_and_fail_closed_when_capped(self):
        listing = [{"filename": "new/merge-gate.yml", "previous_filename": merge_gate.GATE_WORKFLOW},
                   {"filename": "a.py"}]
        with patch.object(merge_gate, "api_pages", return_value=listing), \
                patch.object(merge_gate, "repo_path", side_effect=lambda suffix: suffix):
            paths, destinations = merge_gate.load_changed_files(1)
        self.assertEqual(paths, {"new/merge-gate.yml", merge_gate.GATE_WORKFLOW, "a.py"})
        # Previous name is non-docs, so it is the effective classification path.
        self.assertEqual(destinations, {merge_gate.GATE_WORKFLOW, "a.py"})
        capped = [{"filename": "f" + str(index)} for index in range(merge_gate.FILES_API_LIMIT)]
        with patch.object(merge_gate, "api_pages", return_value=capped), \
                patch.object(merge_gate, "repo_path", side_effect=lambda suffix: suffix):
            with self.assertRaises(merge_gate.GateError):
                merge_gate.load_changed_files(1)

    def test_missing_check_blocks(self):
        checks, threads, reviews = green_inputs()
        ok, reasons = evaluate(pr(), checks[1:], threads, reviews, workflows=workflows_for(green_inputs()[0]))
        self.assertFalse(ok)
        self.assertTrue(any("missing check" in reason for reason in reasons))

    def test_unresolved_thread_blocks(self):
        checks, threads, reviews = green_inputs()
        threads[0]["isResolved"] = False
        ok, reasons = evaluate(pr(), checks, threads, reviews, workflows=workflows_for(green_inputs()[0]))
        self.assertFalse(ok)
        self.assertTrue(any("unresolved review thread" in reason for reason in reasons))

    def test_changes_requested_and_missing_human_approval_block(self):
        checks, threads, _ = green_inputs()
        ok, reasons = evaluate(pr(), checks, threads, [], workflows=workflows_for(green_inputs()[0]))
        self.assertFalse(ok)
        self.assertTrue(any("no human approval" in reason for reason in reasons))
        reviews = [{"user": {"login": "reviewer", "type": "User"}, "state": "CHANGES_REQUESTED",
                    "commit_id": "a" * 40, "submitted_at": "2026-01-01T00:00:00Z"}]
        ok, reasons = evaluate(pr(), checks, threads, reviews, workflows=workflows_for(green_inputs()[0]))
        self.assertFalse(ok)
        self.assertTrue(any("changes requested by reviewer" in reason for reason in reasons))

    def test_stale_or_bot_approval_does_not_count(self):
        checks, threads, _ = green_inputs()
        reviews = [
            {"user": {"login": "reviewer", "type": "User"}, "state": "APPROVED",
             "commit_id": "b" * 40, "submitted_at": "2026-01-01"},
            {"user": {"login": "helper[bot]", "type": "Bot"}, "state": "APPROVED",
             "commit_id": "a" * 40, "submitted_at": "2026-01-02"},
        ]
        ok, reasons = evaluate(pr(), checks, threads, reviews, workflows=workflows_for(green_inputs()[0]))
        self.assertFalse(ok)
        self.assertTrue(any("no human approval" in reason for reason in reasons))

    def test_latest_review_state_wins(self):
        states = latest_review_states([
            {"user": {"login": "a"}, "state": "CHANGES_REQUESTED", "commit_id": "a" * 40, "submitted_at": "2026-01-01"},
            {"user": {"login": "a"}, "state": "APPROVED", "commit_id": "b" * 40, "submitted_at": "2026-01-02"},
            {"user": {"login": "b"}, "state": "APPROVED", "commit_id": "b" * 40, "submitted_at": "2026-01-01"},
            {"user": {"login": "b"}, "state": "DISMISSED", "commit_id": "b" * 40, "submitted_at": "2026-01-02"},
        ])
        self.assertEqual(states, {"a": ("APPROVED", "b" * 40)})

    def test_bot_detection(self):
        self.assertTrue(is_bot({"type": "Bot", "login": "x"}))
        self.assertTrue(is_bot({"type": "User", "login": "x[bot]"}))
        self.assertFalse(is_bot({"type": "User", "login": "reviewer"}))

    def test_draft_conflict_and_pending_mergeability_block(self):
        checks, threads, reviews = green_inputs()
        ok, reasons = evaluate(pr(draft=True, mergeable=False), checks, threads, reviews, workflows=workflows_for(green_inputs()[0]))
        self.assertFalse(ok)
        self.assertTrue(any("draft" in reason for reason in reasons))
        self.assertTrue(any("merge conflict" in reason for reason in reasons))
        ok, reasons = evaluate(pr(mergeable=None), checks, threads, reviews, workflows=workflows_for(green_inputs()[0]))
        self.assertFalse(ok)
        self.assertTrue(any("not computed yet" in reason for reason in reasons))

    def test_skipped_conclusion_blocks(self):
        checks, threads, reviews = green_inputs()
        checks[0]["conclusion"] = "skipped"
        ok, reasons = evaluate(pr(), checks, threads, reviews, workflows=workflows_for(green_inputs()[0]))
        self.assertFalse(ok)
        self.assertTrue(any("Validate PR title" in reason for reason in reasons))

    def test_latest_attempt_keeps_only_newest_check(self):
        old = check("Validate PR title", conclusion="failure", run=7)
        old["started_at"] = "2026-01-01T00:00:00Z"
        new = check("Validate PR title", conclusion="success", run=7)
        new["started_at"] = "2026-01-02T00:00:00Z"
        seen = merge_gate.latest_checks([old, new])
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0]["conclusion"], "success")

    def test_successful_rerun_of_failed_check_is_green(self):
        checks, threads, reviews = green_inputs()
        failed = dict(checks[0])
        failed["conclusion"] = "failure"
        failed["started_at"] = "2026-01-01T00:00:00Z"
        success = dict(checks[0])
        success["started_at"] = "2026-01-02T00:00:00Z"
        checks = [failed, success] + checks[1:]
        ok, reasons = evaluate(pr(), checks, threads, reviews, workflows=workflows_for(green_inputs()[0]))
        self.assertTrue(ok, reasons)

    def test_latest_failure_blocks(self):
        old = check("Validate PR title", conclusion="success", run=7)
        old["started_at"] = "2026-01-01T00:00:00Z"
        new = check("Validate PR title", conclusion="failure", run=7)
        new["started_at"] = "2026-01-02T00:00:00Z"
        seen = merge_gate.latest_checks([old, new])
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0]["conclusion"], "failure")
        checks, threads, reviews = green_inputs()
        ok, reasons = evaluate(pr(), [old, new] + checks[1:], threads, reviews,
                               workflows=workflows_for(checks))
        self.assertFalse(ok)
        self.assertTrue(any("check Validate PR title" in reason for reason in reasons))

    def test_distinct_workflow_checks_with_same_name_cannot_hide_failure(self):
        checks, threads, reviews = green_inputs()
        first = check("build (3.11)", run=10)
        second = check("build (3.11)", conclusion="failure", run=11)
        checks = [item for item in checks if item["name"] != "build (3.11)"] + [first, second]
        workflows = workflows_for(checks)
        workflows["10"] = workflows["11"] = ".github/workflows/pylint.yml"
        ok, reasons = evaluate(pr(), checks, threads, reviews, workflows=workflows)
        self.assertFalse(ok)
        self.assertTrue(any("untrusted or unsuccessful check: build (3.11)" in reason
                            for reason in reasons))

    def test_forged_workflow_check_is_untrusted(self):
        checks, threads, reviews = green_inputs()
        checks[0]["app"] = {"slug": "not-github-actions"}
        ok, reasons = evaluate(pr(), checks, threads, reviews, workflows=workflows_for(checks))
        self.assertFalse(ok)
        self.assertTrue(any("untrusted or unsuccessful check" in reason for reason in reasons))

    def test_pr_modified_workflow_cannot_satisfy_gate(self):
        checks, threads, reviews = green_inputs()
        ok, reasons = evaluate(pr(), checks, threads, reviews, workflows=workflows_for(checks),
                               changed_files=frozenset({".github/workflows/pr-title.yml"}))
        self.assertFalse(ok)
        self.assertTrue(any("untrusted or unsuccessful check: Validate PR title" in reason
                            for reason in reasons))

    def test_skipped_conditional_job_is_allowed(self):
        checks, threads, reviews = green_inputs()
        label = next(item for item in checks if item["name"] == "label")
        label["conclusion"] = "skipped"
        ok, reasons = evaluate(pr(), checks, threads, reviews, workflows=workflows_for(checks))
        self.assertTrue(ok, reasons)

    def _dynamic(self, checks):
        dynamic = [check("plugin (plugins/nebula)", run=901),
                   check("Real Hermes E2E (NousResearch/hermes-agent@abc123)", run=902)]
        flows = workflows_for(checks + dynamic)
        flows["901"] = merge_gate.CI
        flows["902"] = ".github/workflows/e2e.yml"
        return dynamic, flows

    def test_absent_dynamic_checks_block_non_docs_diff(self):
        checks, threads, reviews = green_inputs()
        ok, reasons = evaluate(pr(), checks, threads, reviews, workflows=workflows_for(checks),
                               changed_files={"plugins/nebula/plugin.py"})
        self.assertFalse(ok)
        self.assertTrue(any("plugin (plugins/" in reason for reason in reasons), reasons)
        self.assertTrue(any("Real Hermes E2E (" in reason for reason in reasons), reasons)

    def test_docs_only_diff_does_not_require_dynamic_checks(self):
        checks, threads, reviews = green_inputs()
        ok, reasons = evaluate(pr(), checks, threads, reviews, workflows=workflows_for(checks),
                               changed_files={"docs/MERGE_GATE.md", "README.md", "assets/logo.png"})
        self.assertTrue(ok, reasons)

    def test_present_trusted_dynamic_checks_satisfy_non_docs_diff(self):
        checks, threads, reviews = green_inputs()
        dynamic, flows = self._dynamic(checks)
        ok, reasons = evaluate(pr(), checks + dynamic, threads, reviews, workflows=flows,
                               changed_files={"plugins/nebula/plugin.py"})
        self.assertTrue(ok, reasons)

    def test_untrusted_dynamic_check_does_not_satisfy(self):
        checks, threads, reviews = green_inputs()
        dynamic, flows = self._dynamic(checks)
        flows["901"] = ".github/workflows/other.yml"
        ok, reasons = evaluate(pr(), checks + dynamic, threads, reviews, workflows=flows,
                               changed_files={"plugins/nebula/plugin.py"})
        self.assertFalse(ok)
        self.assertTrue(any("plugin (plugins/" in reason for reason in reasons), reasons)

    def test_root_readme_only_diff_does_not_require_dynamic_checks(self):
        checks, threads, reviews = green_inputs()
        ok, reasons = evaluate(pr(), checks, threads, reviews, workflows=workflows_for(checks),
                               changed_files={"README.md"})
        self.assertTrue(ok, reasons)

    def test_doc_to_doc_rename_does_not_require_dynamic_checks(self):
        # Genuine doc rename: previous name is docs too, so the effective
        # classification path is the docs destination.
        checks, threads, reviews = green_inputs()
        ok, reasons = evaluate(
            pr(), checks, threads, reviews, workflows=workflows_for(checks),
            changed_files={"docs/old.md", "docs/nebula.md"},
            destination_files={"docs/nebula.md"})
        self.assertTrue(ok, reasons)

    def test_code_to_docs_rename_requires_dynamic_checks(self):
        # Code renamed to a docs path: the loader's effective path is the
        # non-docs previous name, so matrix checks stay required.
        checks, threads, reviews = green_inputs()
        ok, reasons = evaluate(
            pr(), checks, threads, reviews, workflows=workflows_for(checks),
            changed_files={"plugins/nebula/x.py", "docs/x.md"},
            destination_files={"plugins/nebula/x.py"})
        self.assertFalse(ok)
        self.assertTrue(any("plugin (plugins/" in reason for reason in reasons), reasons)
        self.assertTrue(any("Real Hermes E2E (" in reason for reason in reasons), reasons)

    def test_loader_effective_path_for_renames(self):
        cases = [
            ({"filename": "docs/x.md", "previous_filename": "plugins/nebula/x.py"},
             "plugins/nebula/x.py"),
            ({"filename": "docs/b.md", "previous_filename": "docs/a.md"}, "docs/b.md"),
            ({"filename": "README.md", "previous_filename": "docs/a.md"}, "README.md"),
            ({"filename": "docs/x.md"}, "docs/x.md"),
        ]
        for item, effective in cases:
            with self.subTest(item=item):
                with patch.object(merge_gate, "api_pages", return_value=[item]), \
                        patch.object(merge_gate, "repo_path", side_effect=lambda suffix: suffix):
                    paths, destinations = merge_gate.load_changed_files(1)
                self.assertEqual(destinations, {effective})
                self.assertTrue({item["filename"], effective} <= paths)

    def test_renamed_workflow_still_counts_as_changed_for_trust(self):
        # Tamper checks keep seeing the old path even when the destination
        # is a docs path.
        checks, threads, reviews = green_inputs()
        ok, reasons = evaluate(
            pr(), checks, threads, reviews, workflows=workflows_for(checks),
            changed_files={".github/workflows/pr-title.yml", "docs/pr-title.md"},
            destination_files={"docs/pr-title.md"})
        self.assertFalse(ok)
        self.assertTrue(any("untrusted or unsuccessful check: Validate PR title" in reason
                            for reason in reasons), reasons)


class MergeGateApiTest(unittest.TestCase):
    """Synthetic API responses only: no network calls."""

    def test_graphql_errors_raise(self):
        with patch.object(merge_gate, "repo", return_value="o/r"), \
             patch.object(merge_gate, "api_request", return_value={"errors": [{"message": "boom"}]}):
            with self.assertRaises(merge_gate.GateError):
                merge_gate.load_threads(1)

    def test_graphql_missing_repository_raises(self):
        for payload in ({"data": {}}, {"data": {"repository": {"pullRequest": None}}}):
            with patch.object(merge_gate, "repo", return_value="o/r"), \
                 patch.object(merge_gate, "api_request", return_value=payload):
                with self.assertRaises(merge_gate.GateError):
                    merge_gate.load_threads(1)

    def test_publish_updates_existing_check(self):
        with patch.object(merge_gate, "repo_path", side_effect=lambda suffix: suffix), \
             patch.object(merge_gate, "gate_checks", return_value=[{"id": 42}]), \
             patch.object(merge_gate, "api_request") as request:
            merge_gate.publish("a" * 40, True, [], "https://example.test")
            method, path = request.call_args.args[:2]
            self.assertEqual(method, "PATCH")
            self.assertIn("42", path)

    def test_publish_creates_when_no_existing_check(self):
        with patch.object(merge_gate, "repo_path", side_effect=lambda suffix: suffix), \
             patch.object(merge_gate, "gate_checks", return_value=[]), \
             patch.object(merge_gate, "api_request") as request:
            merge_gate.publish("a" * 40, True, [], "https://example.test")
            self.assertEqual(request.call_args.args[0], "POST")

    def test_blocking_result_posts_when_update_unavailable(self):
        with patch.object(merge_gate, "repo_path", side_effect=lambda suffix: suffix), \
             patch.object(merge_gate, "gate_check_ids", side_effect=merge_gate.GateError("list down")), \
             patch.object(merge_gate, "api_request") as request:
            merge_gate.publish_blocking("a" * 40, "API down")
            self.assertEqual(request.call_args.args[0], "POST")
            self.assertEqual(request.call_args.args[2]["conclusion"], "failure")

    def test_read_failure_publishes_blocking_result(self):
        payload = pr(head={"sha": "a" * 40}, base={"ref": "main"}, state="open")
        with patch.object(merge_gate, "load_pr", return_value=payload), \
             patch.object(merge_gate, "publish_pending"), \
             patch.object(merge_gate, "load_checks", side_effect=merge_gate.GateError("API down")), \
             patch.object(merge_gate, "publish_blocking") as blocking:
            with self.assertRaises(merge_gate.GateError):
                merge_gate.run_one(1)
            blocking.assert_called_once()
            self.assertEqual(blocking.call_args.args[0], "a" * 40)
            self.assertIn("evaluation failed", blocking.call_args.args[1])

    def test_lookup_failure_publishes_blocking_with_known_sha(self):
        with patch.object(merge_gate, "load_pr", side_effect=merge_gate.GateError("lookup down")), \
             patch.object(merge_gate, "publish_blocking") as blocking:
            with self.assertRaises(merge_gate.GateError):
                merge_gate.run_one(1, "a" * 40)
            blocking.assert_called_once()
            self.assertEqual(blocking.call_args.args[0], "a" * 40)
            self.assertEqual(blocking.call_args.args[2], 1)

    def test_gate_is_marked_pending_before_evaluation(self):
        payload = pr(head={"sha": "a" * 40}, base={"ref": "main"}, state="open")
        calls = []
        with patch.object(merge_gate, "load_pr", return_value=payload), \
             patch.object(merge_gate, "publish_pending",
                          side_effect=lambda *a: calls.append("pending")), \
             patch.object(merge_gate, "load_checks",
                          side_effect=lambda *a: calls.append("read") or []), \
             patch.object(merge_gate, "load_threads", return_value=[]), \
             patch.object(merge_gate, "load_reviews", return_value=[]), \
             patch.object(merge_gate, "load_changed_files", return_value=(set(), set())), \
             patch.object(merge_gate, "publish", side_effect=lambda *a: calls.append("publish")):
            merge_gate.run_one(1)
        self.assertEqual(calls, ["pending", "read", "publish"])

    def test_publish_keys_check_to_pr(self):
        with patch.object(merge_gate, "repo_path", side_effect=lambda suffix: suffix), \
             patch.object(merge_gate, "gate_checks", return_value=[]), \
             patch.object(merge_gate, "api_request") as request:
            merge_gate.publish("a" * 40, True, [], "https://example.test", 51)
            self.assertEqual(request.call_args.args[2]["external_id"], "pr-51")

    def test_main_continues_after_one_pr_error(self):
        with patch.object(merge_gate, "targets", return_value=[(1, None), (2, None)]), \
             patch.object(merge_gate, "run_one",
                          side_effect=[merge_gate.GateError("bad"), True]) as runner:
            self.assertEqual(merge_gate.main(["--auto"]), 2)
            self.assertEqual(runner.call_count, 2)

    def _targets(self, event, payload, open_pulls):
        import json, os, tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump(payload, handle)
        env = {"GITHUB_EVENT_NAME": event, "GITHUB_EVENT_PATH": handle.name}
        try:
            with patch.dict(os.environ, env), \
                 patch.object(merge_gate, "open_pull_targets", return_value=open_pulls):
                return merge_gate.targets()
        finally:
            os.unlink(handle.name)

    def test_listed_pull_requests_are_used(self):
        payload = {"check_run": {"head_sha": "b" * 40, "pull_requests": [{"number": 7}]}}
        self.assertEqual(self._targets("check_run", payload, [(9, "c" * 40)]), [(7, "b" * 40)])

    def test_fork_check_run_finds_pr_by_head_sha(self):
        payload = {"check_run": {"head_sha": "b" * 40, "pull_requests": []}}
        opens = [(9, "c" * 40), (30, "b" * 40)]
        self.assertEqual(self._targets("check_run", payload, opens), [(30, "b" * 40)])

    def test_unrelated_check_run_targets_nothing(self):
        payload = {"check_run": {"head_sha": "d" * 40, "pull_requests": []}}
        self.assertEqual(self._targets("check_run", payload, [(30, "b" * 40)]), [])

    def test_fork_workflow_run_from_pull_request_target_sweeps_open_prs(self):
        # Such a run reports the base SHA, so only the event type identifies it.
        payload = {"workflow_run": {"head_sha": "e" * 40, "event": "pull_request_target",
                                    "pull_requests": []}}
        opens = [(9, "c" * 40), (30, "b" * 40)]
        self.assertEqual(self._targets("workflow_run", payload, opens), opens)

    def test_workflow_run_from_push_does_not_sweep(self):
        payload = {"workflow_run": {"head_sha": "e" * 40, "event": "push", "pull_requests": []}}
        self.assertEqual(self._targets("workflow_run", payload, [(30, "b" * 40)]), [])

    def test_non_main_base_is_skipped(self):
        payload = pr(base={"ref": "release/1.0"}, state="open")
        with patch.object(merge_gate, "load_pr", return_value=payload), \
             patch.object(merge_gate, "publish") as published:
            self.assertTrue(merge_gate.run_one(1))
            published.assert_not_called()


if __name__ == "__main__":
    unittest.main()
