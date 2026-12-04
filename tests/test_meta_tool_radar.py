"""Tests for evidence-led, privacy-minimal meta-tool discovery and building."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from custom_jarvis.knowledge import KnowledgeStore
from custom_jarvis.meta_tool_radar import SAFE_ARGUMENTS, find_opportunities, make_pack
from custom_jarvis.skillpacks import validate


class WorkflowPatternStorage(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = KnowledgeStore(Path(self.temp.name) / "knowledge.sqlite3")

    def tearDown(self):
        self.temp.cleanup()

    def test_records_unique_contiguous_sequences_without_task_data(self):
        names = ["background_status", "vision_capability_status"]
        for _ in range(3):
            self.store.observe_workflow(names, [0.2, 0.3], [True, True])
        rows = self.store.workflow_patterns()
        row = next(item for item in rows if item["tools"] == names)
        self.assertEqual(row["attempts"], 3)
        self.assertEqual(row["successes"], 3)
        self.assertEqual(row["success_rate"], 1.0)
        self.assertEqual(row["average_seconds"], 0.5)
        self.assertFalse({"goal", "arguments", "output", "path"} & set(row))

    def test_missing_success_vector_fails_closed(self):
        names = ["background_status", "vision_capability_status"]
        self.store.observe_workflow(names, [0.2, 0.3])
        row = next(item for item in self.store.workflow_patterns()
                   if item["tools"] == names)
        self.assertEqual(row["attempts"], 1)
        self.assertEqual(row["successes"], 0)
        self.assertEqual(row["success_rate"], 0.0)

    def test_invalid_name_breaks_sequence_instead_of_bridging_it(self):
        self.store.observe_workflow(
            ["background_status", "vision_capability_status", "../secret", "ship_status"]
        )
        rows = self.store.workflow_patterns()
        self.assertEqual([row["tools"] for row in rows],
                         [["background_status", "vision_capability_status"]])

    def test_mixed_duplicate_occurrences_do_not_keep_success_time(self):
        self.store.observe_workflow(
            ["background_status", "vision_capability_status",
             "background_status", "vision_capability_status"],
            [0.1, 0.2, 0.3, 0.4],
            [True, True, True, False],
        )
        row = next(item for item in self.store.workflow_patterns()
                   if item["tools"] == ["background_status", "vision_capability_status"])
        self.assertEqual(row["attempts"], 1)
        self.assertEqual(row["successes"], 0)
        self.assertEqual(row["average_seconds"], 0.0)

    def test_same_pattern_counts_once_inside_one_plan(self):
        self.store.observe_workflow(
            ["background_status", "vision_capability_status",
             "background_status", "vision_capability_status"],
            [0.1, 0.2, 0.3, 0.4],
        )
        rows = self.store.workflow_patterns()
        pair = next(item for item in rows
                    if item["tools"] == ["background_status", "vision_capability_status"])
        self.assertEqual(pair["attempts"], 1)

    def test_invalid_tool_names_are_not_stored(self):
        self.assertEqual(self.store.observe_workflow(["../secret", "valid_tool"]), 0)
        self.assertEqual(self.store.workflow_patterns(), [])

    def test_incomplete_success_vector_fails_closed(self):
        self.store.observe_workflow(
            ["background_status", "vision_capability_status"], [0.1, 0.2], [True]
        )
        row = self.store.workflow_patterns()[0]
        self.assertEqual(row["attempts"], 1)
        self.assertEqual(row["successes"], 0)

    def test_failed_step_is_counted_as_an_attempt_not_a_success(self):
        self.store.observe_workflow(
            ["background_status", "vision_capability_status"], [0.1, 0.2], [True, False]
        )
        row = self.store.workflow_patterns()[0]
        self.assertEqual(row["attempts"], 1)
        self.assertEqual(row["successes"], 0)

    def test_forget_removes_workflow_patterns(self):
        self.store.observe_workflow(["background_status", "vision_capability_status"])
        self.assertTrue(self.store.workflow_patterns())
        self.store.forget()
        self.assertEqual(self.store.workflow_patterns(), [])


class OpportunityDetection(unittest.TestCase):
    AVAILABLE = {"background_status", "vision_capability_status", "search_text", "measure_code"}

    def row(self, tools, occurrences=3):
        return {
            "tools": tools,
            "attempts": occurrences,
            "successes": occurrences,
            "average_seconds": 0.75,
        }

    def test_requires_three_completed_occurrences(self):
        self.assertEqual(
            find_opportunities([self.row(["background_status", "vision_capability_status"], 2)],
                               self.AVAILABLE, skills=[]),
            [],
        )

    def test_low_success_rate_is_not_an_opportunity(self):
        row = {
            "tools": ["background_status", "vision_capability_status"],
            "attempts": 5,
            "successes": 3,
            "average_seconds": 0.5,
        }
        self.assertEqual(
            find_opportunities([row], self.AVAILABLE, skills=[]),
            [],
        )

    def test_every_reviewed_static_template_passes_skillpack_validation(self):
        available = self.AVAILABLE | set(SAFE_ARGUMENTS)
        for name in SAFE_ARGUMENTS:
            partner = (
                "vision_capability_status"
                if name == "background_status"
                else "background_status"
            )
            with self.subTest(tool=name):
                candidate = find_opportunities(
                    [self.row([name, partner])],
                    available,
                    skills=[],
                )[0]
                self.assertTrue(candidate["buildable"], candidate["blockers"])
                pack = make_pack(candidate, available)
                self.assertEqual(validate(pack, available), [])

    def test_reports_buildable_read_only_recipe(self):
        rows = find_opportunities(
            [self.row(["background_status", "vision_capability_status"])],
            self.AVAILABLE,
            skills=[],
        )
        self.assertEqual(len(rows), 1)
        candidate = rows[0]
        self.assertTrue(candidate["buildable"])
        self.assertEqual(candidate["risk_tier"], "read_only")
        self.assertLess(candidate["confidence_lower_bound"], 1.0)
        pack = make_pack(candidate, self.AVAILABLE)
        self.assertEqual(validate(pack, self.AVAILABLE), [])
        self.assertEqual([step["tool"] for step in pack["steps"]],
                         ["background_status", "vision_capability_status"])

    def test_existing_skill_that_covers_sequence_suppresses_duplicate(self):
        skill = SimpleNamespace(calls=(
            ("background_status", {}),
            ("vision_capability_status", {}),
            ("measure_code", {"path": "@workspace"}),
        ))
        rows = find_opportunities(
            [self.row(["background_status", "vision_capability_status"])],
            self.AVAILABLE,
            skills=[skill],
        )
        self.assertEqual(rows, [])

    def test_variable_argument_tool_is_reported_but_not_built(self):
        rows = find_opportunities(
            [self.row(["search_text", "measure_code"])],
            self.AVAILABLE,
            skills=[],
        )
        self.assertEqual(len(rows), 1)
        self.assertFalse(rows[0]["buildable"])
        self.assertTrue(any("argument template" in item for item in rows[0]["blockers"]))
        with self.assertRaises(ValueError):
            make_pack(rows[0], self.AVAILABLE)

    def test_repeated_tool_is_not_given_guessed_arguments(self):
        rows = find_opportunities(
            [self.row(["background_status", "background_status"])],
            self.AVAILABLE,
            skills=[],
        )
        self.assertEqual(len(rows), 1)
        self.assertFalse(rows[0]["buildable"])
        self.assertTrue(any("repeats" in item for item in rows[0]["blockers"]))

    def test_builder_rejects_inconsistent_success_evidence(self):
        candidate = find_opportunities(
            [self.row(["background_status", "vision_capability_status"])],
            self.AVAILABLE,
            skills=[],
        )[0]
        candidate["attempts"] = 2
        with self.assertRaises(ValueError):
            make_pack(candidate, self.AVAILABLE)

    def test_candidate_identity_cannot_be_rewritten(self):
        candidate = find_opportunities(
            [self.row(["background_status", "vision_capability_status"])],
            self.AVAILABLE,
            skills=[],
        )[0]
        candidate["tools"] = ["measure_code", "background_status"]
        with self.assertRaises(ValueError):
            make_pack(candidate, self.AVAILABLE)

    def test_self_referential_radar_calls_are_ignored(self):
        rows = find_opportunities(
            [self.row(["meta_tool_opportunities", "background_status"])],
            self.AVAILABLE | {"meta_tool_opportunities"},
            skills=[],
        )
        self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
