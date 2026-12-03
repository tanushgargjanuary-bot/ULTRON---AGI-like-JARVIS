"""Regression tests for the PR readiness coordinator."""
from __future__ import annotations

import unittest
from unittest import mock

from scripts import pr_readiness


class PullRequestReadinessTests(unittest.TestCase):
    def setUp(self):
        self.pr = {
            "number": 7, "state": "OPEN", "isDraft": False,
            "mergeable": "MERGEABLE", "baseRefName": "main",
            "baseRefOid": "base123", "headRefName": "feature/test",
            "headRefOid": "abc123", "reviewDecision": "APPROVED",
            "url": "https://example.invalid/pr/7",
        }
        self.checks = [
            {"name": name, "state": "SUCCESS", "bucket": "pass",
             "link": f"https://github.com/org/repo/actions/runs/{index}"}
            for index, name in enumerate(pr_readiness.REQUIRED_CHECKS, 10)
        ]

    def gh(self, *args):
        return self.pr if args[0:2] == ("pr", "view") else self.checks

    def git(self, args, **_kwargs):
        output = {
            ("git", "rev-parse", "HEAD"): "abc123\n",
            ("git", "rev-parse", "origin/main"): "base123\n",
        }.get(tuple(args), "")
        return mock.Mock(returncode=0, stdout=output, stderr="")

    def audit(self):
        with mock.patch.object(pr_readiness, "gh_json", side_effect=self.gh), \
             mock.patch.object(pr_readiness, "map_is_current", return_value=(True, "current")), \
             mock.patch.object(pr_readiness, "command", side_effect=self.git):
            return pr_readiness.audit(7)

    def test_ready_requires_all_checks_and_exact_local_shas(self):
        result = self.audit()
        self.assertTrue(result["ready"])
        self.assertEqual(result["head_sha"], "abc123")
        self.assertEqual(sum(item["status"] == "PASS" for item in result["findings"]), 8)

    def test_missing_platform_check_is_pending_not_passed(self):
        self.checks.pop()
        result = self.audit()
        self.assertFalse(result["ready"])
        self.assertTrue(any(item["title"] == pr_readiness.REQUIRED_CHECKS[-1]
                            and item["status"] == "PENDING" for item in result["findings"]))

    def test_skipped_required_check_is_a_blocker(self):
        self.checks[0]["state"] = "SKIPPED"
        result = self.audit()
        self.assertFalse(result["ready"])
        self.assertTrue(any(item["title"] == pr_readiness.REQUIRED_CHECKS[0]
                            and item["status"] == "BLOCK" for item in result["findings"]))

    def test_failed_state_cannot_pass_from_an_inconsistent_bucket(self):
        self.checks[0]["state"] = "FAILURE"
        result = self.audit()
        self.assertFalse(result["ready"])
        self.assertTrue(any(item["title"] == pr_readiness.REQUIRED_CHECKS[0]
                            and item["status"] == "BLOCK" for item in result["findings"]))

    def test_merge_conflict_and_stale_map_block_promotion(self):
        self.pr["mergeable"] = "CONFLICTING"
        with mock.patch.object(pr_readiness, "gh_json", side_effect=self.gh), \
             mock.patch.object(pr_readiness, "map_is_current", return_value=(False, "stale")), \
             mock.patch.object(pr_readiness, "command", side_effect=self.git):
            result = pr_readiness.audit(7)
        self.assertFalse(result["ready"])
        titles = {item["title"] for item in result["findings"] if item["status"] == "BLOCK"}
        self.assertIn("Mergeability", titles)
        self.assertIn("Generated module map", titles)

    def test_wrong_local_head_blocks_audit(self):
        with mock.patch.object(pr_readiness, "gh_json", side_effect=self.gh), \
             mock.patch.object(pr_readiness, "map_is_current", return_value=(True, "current")), \
             mock.patch.object(pr_readiness, "command", side_effect=lambda args, **kwargs:
                 mock.Mock(returncode=0, stdout="wrong\n" if args[-1] == "HEAD" else "base123\n",
                           stderr="")):
            result = pr_readiness.audit(7)
        self.assertFalse(result["ready"])
        self.assertTrue(any(item["title"] == "Local checkout"
                            and item["status"] == "BLOCK" for item in result["findings"]))

    def test_additional_failing_static_check_blocks_promotion(self):
        self.checks.append({
            "name": "CodeFactor", "state": "FAILURE", "bucket": "fail",
            "link": "https://example.invalid/codefactor",
        })
        result = self.audit()
        self.assertFalse(result["ready"])
        self.assertTrue(any(item["title"] == "Additional check: CodeFactor"
                            and item["status"] == "BLOCK" for item in result["findings"]))

    def test_dirty_worktree_blocks_promotion(self):
        with mock.patch.object(pr_readiness, "gh_json", side_effect=self.gh), \
             mock.patch.object(pr_readiness, "map_is_current", return_value=(True, "current")), \
             mock.patch.object(pr_readiness, "command", side_effect=lambda args, **kwargs:
                 mock.Mock(returncode=0, stdout=" M docs/MAP.md\n" if args[-1] == "--porcelain"
                           else ("abc123\n" if args[-1] == "HEAD" else
                                 "base123\n" if args[-1] == "origin/main" else ""),
                           stderr="")):
            result = pr_readiness.audit(7)
        self.assertFalse(result["ready"])
        self.assertTrue(any(item["title"] == "Working tree"
                            and item["status"] == "BLOCK" for item in result["findings"]))

    def test_refresh_map_runs_only_the_generator(self):
        with mock.patch.object(pr_readiness, "command",
                               return_value=mock.Mock(returncode=0, stdout="", stderr="")) as run:
            pr_readiness.refresh_map()
        run.assert_called_once_with([
            pr_readiness.sys.executable, "scripts/map.py", "--write"
        ])

    def test_fast_gate_runs_on_same_repository_pr_synchronize(self):
        workflow = (pr_readiness.ROOT / ".github" / "workflows" / "fast-checks.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("pull_request.head.ref", workflow)
        self.assertIn("fast-${{ github.event_name }}-", workflow)
        self.assertIn("push and PR runs separate", workflow)
        self.assertNotIn("github.event.action != 'synchronize'", workflow)

    def test_newest_attempt_wins_independent_of_api_order(self):
        older = {
            "name": pr_readiness.REQUIRED_CHECKS[0], "state": "SUCCESS",
            "bucket": "pass", "completedAt": "2026-12-03T10:00:00Z",
        }
        newer = {
            "name": pr_readiness.REQUIRED_CHECKS[0], "state": "FAILURE",
            "bucket": "fail", "completedAt": "2026-12-03T11:00:00Z",
        }
        finding = pr_readiness._check_result(
            pr_readiness.REQUIRED_CHECKS[0], [newer, older]
        )
        self.assertEqual(finding.status, "BLOCK")

    def test_stale_failed_additional_check_does_not_block_after_new_success(self):
        checks = [
            {"name": "CodeFactor", "state": "FAILURE", "bucket": "fail",
             "completedAt": "2026-12-03T10:00:00Z"},
            {"name": "CodeFactor", "state": "SUCCESS", "bucket": "pass",
             "completedAt": "2026-12-03T11:00:00Z"},
        ]
        self.assertEqual(pr_readiness._additional_check_findings(checks), [])

    def test_rerun_targets_only_failed_actions_runs_once_per_run_id(self):
        report = {"checks": [
            {"name": "build", "state": "SUCCESS", "bucket": "pass",
             "completedAt": "2026-12-03T09:00:00Z",
             "link": "https://github.com/o/r/actions/runs/1"},
            {"name": "tests", "state": "FAILURE", "bucket": "fail",
             "completedAt": "2026-12-03T09:01:00Z",
             "link": "https://github.com/o/r/actions/runs/2"},
            {"name": "lint", "state": "CANCELLED", "bucket": "cancel",
             "completedAt": "2026-12-03T09:02:00Z",
             "link": "https://github.com/o/r/actions/runs/2/job/3"},
            {"name": "external", "state": "CANCELLED", "bucket": "cancel",
             "completedAt": "2026-12-03T09:03:00Z",
             "link": "https://example.invalid/no-run-id"},
        ]}
        with mock.patch.object(pr_readiness, "command",
                               return_value=mock.Mock(returncode=0, stdout="", stderr="")) as run:
            result = pr_readiness.rerun_failed(report)
        self.assertEqual(result, ["REQUESTED 2"])
        run.assert_called_once_with(["gh", "run", "rerun", "2", "--failed"])


if __name__ == "__main__":
    unittest.main()
