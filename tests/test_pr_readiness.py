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
            "headRefName": "feature/test", "headRefOid": "abc123",
            "reviewDecision": "APPROVED", "url": "https://example.invalid/pr/7",
        }
        self.checks = [
            {"name": name, "state": "SUCCESS", "bucket": "pass",
             "link": f"https://github.com/org/repo/actions/runs/{index}"}
            for index, name in enumerate(pr_readiness.REQUIRED_CHECKS, 10)
        ]
        self.gh = lambda *args: self.pr if args[0:2] == ("pr", "view") else self.checks

    def test_ready_requires_all_three_required_checks_and_current_map(self):
        with mock.patch.object(pr_readiness, "gh_json", side_effect=self.gh), \
             mock.patch.object(pr_readiness, "map_is_current", return_value=(True, "current")), \
             mock.patch.object(pr_readiness, "command", return_value=mock.Mock(returncode=0, stdout="", stderr="")):
            result = pr_readiness.audit(7)
        self.assertTrue(result["ready"])
        self.assertEqual(result["head_sha"], "abc123")
        self.assertEqual(sum(item["status"] == "PASS" for item in result["findings"]), 5)

    def test_missing_platform_check_is_pending_not_passed(self):
        self.checks.pop()
        with mock.patch.object(pr_readiness, "gh_json", side_effect=self.gh), \
             mock.patch.object(pr_readiness, "map_is_current", return_value=(True, "current")), \
             mock.patch.object(pr_readiness, "command", return_value=mock.Mock(returncode=0, stdout="", stderr="")):
            result = pr_readiness.audit(7)
        self.assertFalse(result["ready"])
        self.assertTrue(any(item["title"] == pr_readiness.REQUIRED_CHECKS[-1]
                            and item["status"] == "PENDING" for item in result["findings"]))

    def test_skipped_required_check_is_a_blocker(self):
        self.checks[0]["state"] = "SKIPPED"
        self.checks[0]["bucket"] = "pass"
        with mock.patch.object(pr_readiness, "gh_json", side_effect=self.gh), \
             mock.patch.object(pr_readiness, "map_is_current", return_value=(True, "current")), \
             mock.patch.object(pr_readiness, "command", return_value=mock.Mock(returncode=0, stdout="", stderr="")):
            result = pr_readiness.audit(7)
        self.assertFalse(result["ready"])
        self.assertTrue(any(item["title"] == pr_readiness.REQUIRED_CHECKS[0]
                            and item["status"] == "BLOCK" for item in result["findings"]))

    def test_merge_conflict_and_stale_map_block_promotion(self):
        self.pr["mergeable"] = "CONFLICTING"
        with mock.patch.object(pr_readiness, "gh_json", side_effect=self.gh), \
             mock.patch.object(pr_readiness, "map_is_current", return_value=(False, "stale")), \
             mock.patch.object(pr_readiness, "command", return_value=mock.Mock(returncode=0, stdout="", stderr="")):
            result = pr_readiness.audit(7)
        self.assertFalse(result["ready"])
        titles = {item["title"] for item in result["findings"] if item["status"] == "BLOCK"}
        self.assertIn("Mergeability", titles)
        self.assertIn("Generated module map", titles)

    def test_rerun_targets_only_failed_actions_runs(self):
        report = {"checks": [
            {"bucket": "pass", "link": "https://github.com/o/r/actions/runs/1"},
            {"bucket": "fail", "link": "https://github.com/o/r/actions/runs/2"},
            {"bucket": "cancel", "link": "https://github.com/o/r/actions/runs/2/job/3"},
            {"bucket": "cancel", "link": "https://example.invalid/no-run-id"},
        ]}
        with mock.patch.object(pr_readiness, "command",
                               return_value=mock.Mock(returncode=0, stdout="", stderr="")) as run:
            result = pr_readiness.rerun_failed(7, report)
        self.assertEqual(result, ["REQUESTED 2"])
        run.assert_called_once_with(["gh", "run", "rerun", "2", "--failed"])


if __name__ == "__main__":
    unittest.main()
