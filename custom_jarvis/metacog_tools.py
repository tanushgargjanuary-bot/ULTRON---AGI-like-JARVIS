"""custom_jarvis/metacog_tools.py — the metacognitive tools, as tools.

The ledger in `custom_jarvis/metacog.py` is the arithmetic. These are the handles
the assistant actually reaches for, so that "how sure are you, and why" has an
answer that comes from a record instead of from tone of voice.

Thirteen tools, four jobs:

    before a claim      record_prediction, open_predictions
    after the fact      resolve_prediction
    before a task       recall_lessons, choose_strategy, self_review
    after a task        record_lesson, record_attempt
    deciding            decide (rank candidate actions by expected value)
    anytime             calibration_report, coverage_report
    evolution           meta_tool_opportunities, build_meta_tool

The radar reads only bounded local tool-name patterns. Its builder installs a
read-only JSON skill pack after approval; it never generates or executes source.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from custom_jarvis.decision import choose as choose_action
from custom_jarvis.metacog import Ledger
from custom_jarvis.tools import ToolRegistry, ToolResult


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)[:8000]


def _register_meta_tool_opportunities(registry, knowledge, current_tool_names):
    @registry.register(
        name="meta_tool_opportunities",
        description=(
            "Use it when repeated multi-step work may be worth turning into a reusable meta-tool. "
            "Reads local aggregate tool-name patterns only; it never reads task text, arguments or outputs."
        ),
        category="metacognition",
        parameters={
            "type": "object",
            "properties": {"limit": {"type": "integer"}},
            "required": [],
        },
    )
    def meta_tool_opportunities(limit: int = 5) -> ToolResult:
        if knowledge is None:
            return ToolResult(False, error="Workflow-pattern storage is not connected.")
        from custom_jarvis.meta_tool_radar import find_opportunities, make_pack
        from custom_jarvis.skills import SKILL_BY_ID

        patterns = knowledge.workflow_patterns(limit=500)
        tool_names = current_tool_names()
        candidates = find_opportunities(
            patterns,
            tool_names,
            skills=tuple(SKILL_BY_ID.values()),
            limit=max(1, min(int(limit or 5), 5)),
        )
        for candidate in candidates:
            if candidate["buildable"]:
                try:
                    candidate["proposed_pack"] = make_pack(candidate, tool_names)
                except (TypeError, ValueError) as error:
                    candidate["buildable"] = False
                    candidate["blockers"] = [str(error)]
        data = {
            "patterns_observed": len(patterns),
            "minimum_successful_repeats": 3,
            "minimum_success_rate": 0.8,
            "candidates": candidates,
            "privacy": (
                "Local only. Stores registered tool names, attempt/success counts and durations; no goals, "
                "arguments, paths, outputs, file contents or user messages."
            ),
        }
        return ToolResult(True, output=_json(data), data=data)


def _register_build_meta_tool(registry, knowledge, pack_directory, current_tool_names):
    @registry.register(
        name="build_meta_tool",
        description=(
            "Use it when the owner has reviewed a buildable radar candidate and its exact proposed pack. "
            "Installs a read-only JSON skill recipe in local state only; the full pack is shown for approval. "
            "It does not invoke GitHub shipping."
        ),
        category="metacognition",
        parameters={
            "type": "object",
            "properties": {
                "candidate_id": {"type": "string"},
                "pack": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "title": {"type": "string"},
                        "purpose": {"type": "string"},
                        "steps": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "tool": {"type": "string"},
                                    "args": {
                                        "type": "object",
                                        "properties": {"path": {"type": "string"}},
                                    },
                                },
                                "required": ["tool", "args"],
                            },
                        },
                    },
                    "required": ["id", "title", "purpose", "steps"],
                },
            },
            "required": ["candidate_id", "pack"],
        },
    )
    def build_meta_tool(candidate_id: str, pack: Dict[str, Any]) -> ToolResult:
        if knowledge is None or pack_directory is None:
            return ToolResult(False, error="The local skill-pack store is not connected.")
        from custom_jarvis import skillpacks
        from custom_jarvis.meta_tool_radar import find_opportunities, make_pack
        from custom_jarvis.skills import SKILL_BY_ID

        patterns = knowledge.workflow_patterns(limit=500)
        tool_names = current_tool_names()
        candidates = find_opportunities(
            patterns,
            tool_names,
            skills=tuple(SKILL_BY_ID.values()),
            limit=500,
        )
        candidate = next(
            (row for row in candidates if row["candidate_id"] == str(candidate_id)),
            None,
        )
        if candidate is None:
            return ToolResult(
                False,
                error="That candidate is stale or no longer qualifies. Refresh the opportunity report.",
            )
        if not candidate["buildable"]:
            return ToolResult(
                False,
                error="This sequence has no reviewed safe argument template: "
                      + "; ".join(candidate["blockers"]),
            )
        try:
            expected_pack = make_pack(candidate, tool_names)
        except (TypeError, ValueError) as error:
            return ToolResult(False, error=str(error))
        if not isinstance(pack, dict) or pack != expected_pack:
            return ToolResult(
                False,
                error="The proposed pack changed. Refresh the opportunity report and approve its exact pack.",
            )
        installed = skillpacks.install(expected_pack, pack_directory, tool_names)
        if not installed["ok"]:
            return ToolResult(False, output=installed["note"], error=installed["note"],
                              data=installed)
        data = {
            "installed": True,
            "id": installed["id"],
            "steps": len(expected_pack["steps"]),
            "observed_attempts": candidate["attempts"],
            "observed_successful_repeats": candidate["successful_repeats"],
            "observed_success_rate": candidate["success_rate"],
            "confidence_lower_bound": candidate["confidence_lower_bound"],
            "code_generated": False,
            "read_only": True,
            "scope": "local_state_only",
            "shipped_to_github": False,
        }
        return ToolResult(True, output=_json(data), data=data)


def register_metacog_tools(
    registry: ToolRegistry,
    ledger: Optional[Ledger] = None,
    *,
    knowledge=None,
    pack_directory=None,
    available_tools=None,
) -> None:
    """Attach the metacognitive tools. Idempotent: a second call does nothing."""
    if registry.get("calibration_report"):
        return
    ledger = ledger or Ledger("metacog.json")

    def current_tool_names():
        if available_tools is not None:
            return list(available_tools)
        return [row.get("name", "") for row in registry.list_tools()]

    def register(name: str, description: str,
                 properties: Dict[str, Any], required: List[str]):
        return registry.register(
            name=name,
            description=description,
            category="metacognition",
            parameters={"type": "object", "properties": properties, "required": required},
        )

    @register(
        "record_prediction",
        "Record a claim with the confidence you are stating it at, so it can be "
        "scored later. Use it before answering anything that could be wrong.",
        {
            "claim": {"type": "string", "description": "The claim, in one sentence"},
            "confidence": {"type": "number", "description": "0.0 to 1.0"},
            "domain": {"type": "string", "description": "Topic, e.g. windows or python"},
        },
        ["claim", "confidence"],
    )
    def record_prediction(claim: str, confidence: float, domain: str = "general") -> ToolResult:
        try:
            row = ledger.record_prediction(claim, confidence, domain)
        except ValueError as exc:
            return ToolResult(False, error=str(exc))
        return ToolResult(True, output=_json(row), data=row)

    @register(
        "resolve_prediction",
        "Finish a recorded prediction with what actually happened: correct, "
        "partly, or wrong. This is the only way the record becomes evidence.",
        {
            "id": {"type": "string", "description": "The prediction id"},
            "outcome": {"type": "string", "description": "correct | partly | wrong"},
        },
        ["id", "outcome"],
    )
    def resolve_prediction(id: str, outcome: str) -> ToolResult:
        try:
            row = ledger.resolve_prediction(id, outcome)
        except ValueError as exc:
            return ToolResult(False, error=str(exc))
        return ToolResult(True, output=_json(row), data=row)

    @register(
        "open_predictions",
        "List predictions that have not been resolved yet — the questions this "
        "assistant still owes an answer to.",
        {
            "domain": {"type": "string"},
            "limit": {"type": "integer"},
        },
        [],
    )
    def open_predictions(domain: str = "", limit: int = 10) -> ToolResult:
        rows = ledger.open_predictions(domain, max(1, min(int(limit or 10), 50)))
        return ToolResult(True, output=_json(rows), data=rows)

    @register(
        "calibration_report",
        "How reliable this assistant has been: accuracy, an honest lower bound, "
        "Brier score and confidence buckets. Set days to measure recent calibration.",
        {
            "domain": {"type": "string", "description": "Empty means every domain"},
            "days": {"type": "integer", "description": "Optional resolution window, 1 to 3650 days"},
        },
        [],
    )
    def calibration_report(domain: str = "", days: int | None = None) -> ToolResult:
        try:
            report = ledger.calibration(domain, days)
        except ValueError as exc:
            return ToolResult(False, error=str(exc))
        return ToolResult(True, output=_json(report), data=report)

    @register(
        "coverage_report",
        "Show which supplied domains have no evidence, only unresolved predictions, "
        "or resolved evidence. Supply the domains you want checked.",
        {
            "domains": {
                "type": "array",
                "items": {"type": "string"},
                "description": "One to 50 domain names, e.g. windows, planning, browser",
            },
        },
        ["domains"],
    )
    def coverage_report(domains: List[str]) -> ToolResult:
        try:
            report = ledger.coverage(domains)
        except ValueError as exc:
            return ToolResult(False, error=str(exc))
        return ToolResult(True, output=_json(report), data=report)

    @register(
        "record_lesson",
        "Store one mistake and the rule that prevents it. A lesson without a rule "
        "is a diary entry and is refused.",
        {
            "trigger": {"type": "string", "description": "The situation it applies to"},
            "mistake": {"type": "string", "description": "What went wrong"},
            "rule": {"type": "string", "description": "What to do instead, next time"},
            "domain": {"type": "string"},
        },
        ["trigger", "mistake", "rule"],
    )
    def record_lesson(trigger: str, mistake: str, rule: str, domain: str = "general") -> ToolResult:
        try:
            row = ledger.record_lesson(trigger, mistake, rule, domain)
        except ValueError as exc:
            return ToolResult(False, error=str(exc))
        return ToolResult(True, output=_json(row), data=row)

    @register(
        "recall_lessons",
        "Rank the stored rules against a task about to be attempted. Call this "
        "before repeating work that has failed before.",
        {
            "task": {"type": "string", "description": "What you are about to do"},
            "limit": {"type": "integer"},
        },
        ["task"],
    )
    def recall_lessons(task: str, limit: int = 5) -> ToolResult:
        rows = ledger.lessons_for(task, max(1, min(int(limit or 5), 20)))
        return ToolResult(True, output=_json(rows), data=rows)

    @register(
        "record_attempt",
        "Record which strategy was used for a task type and whether it worked, so "
        "the next attempt can be chosen on evidence.",
        {
            "task_type": {"type": "string", "description": "e.g. test_failure_triage"},
            "strategy": {"type": "string", "description": "e.g. read_stack_trace_first"},
            "success": {"type": "boolean"},
        },
        ["task_type", "strategy", "success"],
    )
    def record_attempt(task_type: str, strategy: str, success: bool) -> ToolResult:
        try:
            row = ledger.record_attempt(task_type, strategy, bool(success))
        except ValueError as exc:
            return ToolResult(False, error=str(exc))
        return ToolResult(True, output=_json(row), data=row)

    @register(
        "choose_strategy",
        "Pick the strategy with the best honest record for this task type. An "
        "untried strategy is preferred once, before trusting the rest.",
        {
            "task_type": {"type": "string"},
            "options": {"type": "array", "items": {"type": "string"}},
        },
        ["task_type"],
    )
    def choose_strategy(task_type: str, options: Optional[List[str]] = None) -> ToolResult:
        row = ledger.choose_strategy(task_type, options)
        return ToolResult(True, output=_json(row), data=row)

    @register(
        "self_review",
        "The pre-flight check on itself: calibration, the lessons that apply to "
        "this task, and the confidence buckets where it is overconfident.",
        {"task": {"type": "string", "description": "The task about to start"}},
        [],
    )
    def self_review(task: str = "") -> ToolResult:
        report = ledger.self_review(task)
        return ToolResult(True, output=_json(report), data=report)

    @register(
        "decide",
        "Rank the actions you are considering, by expected value: stated chance "
        "times value, minus cost, minus the risk tier. Returns the best one, or "
        "an honest refusal when every option is worth less than it costs.",
        {
            "options": {
                "type": "array",
                "description": "Each option: name, p (0-1), value, cost, risk",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "p": {"type": "number", "description": "chance of success, 0-1"},
                        "value": {"type": "number"},
                        "cost": {"type": "number"},
                        "risk": {"type": "string",
                                 "description": "routine, guarded, confirm or blocked"},
                    },
                    "required": ["name", "p"],
                },
            },
        },
        ["options"],
    )
    def decide(options: List[Dict[str, Any]]) -> ToolResult:
        try:
            result = choose_action(options)
        except (TypeError, ValueError) as error:
            return ToolResult(False, output="", error=str(error))
        return ToolResult(True, output=_json(result), data=result)

    _register_meta_tool_opportunities(registry, knowledge, current_tool_names)
    _register_build_meta_tool(registry, knowledge, pack_directory, current_tool_names)
