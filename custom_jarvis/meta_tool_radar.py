"""Find repeated tool workflows that can become safe, reusable meta-tool skills.

The radar mines attempted planner runs and per-step outcomes. It stores registered tool
names, attempt/success counters and elapsed seconds, never task goals, arguments, paths,
outputs or file contents.
It can build only a JSON skill pack from reviewed static argument templates. Packs
remain read-only and the install action stays behind the existing approval gate.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Iterable

from core.numerics import wilson_lower
from custom_jarvis.addon_runtime import INSPECTION_TOOLS
from custom_jarvis.skills import SKILL_BY_ID

MIN_SUCCESSFUL_REPEATS = 3
MIN_SUCCESS_RATE = 0.8
MAX_STEPS = 8

# Only arguments that are safe and meaningful without learning user-specific values.
# Tools with variable arguments are reported as blocked, never guessed.
SAFE_ARGUMENTS = {
    "project_snapshot": {"path": "@workspace"},
    "measure_code": {"path": "@workspace"},
    "background_status": {},
    "vision_capability_status": {},
    "ship_status": {},
}

SELF_REFERENTIAL = frozenset({"meta_tool_opportunities", "build_meta_tool"})


def _identity(names: tuple[str, ...]) -> tuple[str, str]:
    encoded = json.dumps(list(names), ensure_ascii=True, separators=(",", ":"))
    digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    return digest[:16], "meta_" + digest[:12]


def _contains(candidate: tuple[str, ...], existing: tuple[str, ...]) -> bool:
    if len(candidate) > len(existing):
        return False
    return any(
        existing[start:start + len(candidate)] == candidate
        for start in range(len(existing) - len(candidate) + 1)
    )


def _skill_sequences(skills) -> list[tuple[str, ...]]:
    sequences = []
    for skill in skills:
        calls = getattr(skill, "calls", ())
        sequence = tuple(
            str(call[0]) for call in calls
            if isinstance(call, (tuple, list)) and len(call) >= 1
        )
        if sequence:
            sequences.append(sequence)
    return sequences


def _candidate_names(row: dict[str, Any]) -> tuple[str, ...] | None:
    raw_tools = row.get("tools")
    if not isinstance(raw_tools, list) or not 2 <= len(raw_tools) <= MAX_STEPS:
        return None
    names = tuple(str(name) for name in raw_tools)
    if any(
        not name or name not in INSPECTION_TOOLS or name in SELF_REFERENTIAL
        for name in names
    ):
        return None
    return names


def _candidate_counts(row: dict[str, Any]) -> tuple[int, int, float] | None:
    attempts = int(row.get("attempts", row.get("occurrences", 0)))
    successes = int(row.get("successes", row.get("occurrences", 0)))
    if attempts < MIN_SUCCESSFUL_REPEATS or successes < MIN_SUCCESSFUL_REPEATS:
        return None
    if successes > attempts:
        return None
    success_rate = successes / attempts
    if success_rate < MIN_SUCCESS_RATE:
        return None
    return attempts, successes, success_rate


def _candidate_blockers(names: tuple[str, ...], known: set[str]) -> list[str]:
    blockers = []
    if len(set(names)) != len(names):
        blockers.append(
            "A tool repeats; its different arguments were not stored, so a safe recipe cannot be inferred."
        )
    for name in names:
        if name not in known:
            blockers.append(f"Tool '{name}' is not available in this build.")
        if name not in SAFE_ARGUMENTS:
            blockers.append(f"Tool '{name}' has no reviewed default argument template.")
    return blockers


def _candidate_from_row(row, known, existing_sequences, seen):
    if not isinstance(row, dict):
        return None
    names = _candidate_names(row)
    if names is None or any(_contains(names, sequence) for sequence in existing_sequences):
        return None
    candidate_id, skill_id = _identity(names)
    if candidate_id in seen or skill_id in SKILL_BY_ID:
        return None
    counts = _candidate_counts(row)
    if counts is None:
        return None
    attempts, successes, success_rate = counts
    seen.add(candidate_id)
    blockers = _candidate_blockers(names, known)
    average_seconds = float(row.get("average_seconds", 0.0))
    if not math.isfinite(average_seconds) or average_seconds < 0:
        average_seconds = 0.0
    lower = wilson_lower(successes, attempts)
    priority = round(successes * (len(names) - 1) * lower * success_rate, 3)
    return {
        "candidate_id": candidate_id,
        "skill_id": skill_id,
        "tools": list(names),
        "attempts": attempts,
        "successful_repeats": successes,
        "success_rate": round(success_rate, 4),
        "confidence_lower_bound": round(lower, 4),
        "mean_execution_seconds": round(average_seconds, 3),
        "priority_score": priority,
        "risk_tier": "read_only",
        "buildable": not blockers,
        "blockers": blockers,
    }


def find_opportunities(
    patterns: Iterable[dict[str, Any]],
    available_tools: Iterable[str],
    *,
    skills=None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Return repeated sequences not already covered by a skill.

    Three successful occurrences are the discovery floor, not a claim of high
    reliability. The Wilson lower bound is included to show how uncertain a
    small sample remains. The priority score is a ranking heuristic, not ROI.
    """
    known = {str(name) for name in (available_tools or ())}
    current_skills = list(SKILL_BY_ID.values() if skills is None else skills)
    existing_sequences = _skill_sequences(current_skills)
    candidates = []
    seen = set()
    for row in patterns or ():
        candidate = _candidate_from_row(row, known, existing_sequences, seen)
        if candidate is not None:
            candidates.append(candidate)
    candidates.sort(
        key=lambda row: (
            not row["buildable"],
            -row["priority_score"],
            -row["successful_repeats"],
            row["tools"],
        )
    )
    return candidates[:max(1, min(int(limit or 10), 20))]


def _validated_candidate(candidate: dict[str, Any]) -> tuple[tuple[str, ...], str]:
    if not isinstance(candidate, dict) or not candidate.get("buildable"):
        raise ValueError("Only a buildable opportunity can become a meta-tool.")
    if candidate.get("blockers"):
        raise ValueError("A candidate with unresolved blockers cannot be built.")
    try:
        attempts = int(candidate.get("attempts", 0))
        successes = int(candidate.get("successful_repeats", 0))
        success_rate = float(candidate.get("success_rate", 0.0))
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("Candidate evidence is malformed.") from error
    if attempts < MIN_SUCCESSFUL_REPEATS or successes < MIN_SUCCESSFUL_REPEATS:
        raise ValueError("A meta-tool needs at least three attempts and three successes.")
    if successes > attempts or not MIN_SUCCESS_RATE <= success_rate <= 1.0:
        raise ValueError("Candidate success counts or success rate are invalid.")
    if not math.isclose(success_rate, successes / attempts, abs_tol=0.0001):
        raise ValueError("Candidate success rate does not match its evidence.")
    names = tuple(candidate.get("tools") or ())
    if not 2 <= len(names) <= MAX_STEPS:
        raise ValueError("A meta-tool must contain 2-8 reviewed steps.")
    candidate_id, skill_id = _identity(names)
    if candidate.get("candidate_id") != candidate_id or candidate.get("skill_id") != skill_id:
        raise ValueError("Candidate identity does not match its tool sequence.")
    if skill_id in SKILL_BY_ID:
        raise ValueError("A skill with this identity already exists.")
    if len(set(names)) != len(names):
        raise ValueError("Repeated tools need reviewed argument templates before building.")
    return names, skill_id


def _pack_steps(names: tuple[str, ...]) -> list[dict[str, Any]]:
    steps = []
    for name in names:
        if name not in INSPECTION_TOOLS or name not in SAFE_ARGUMENTS:
            raise ValueError(f"Tool '{name}' is not covered by a safe argument template.")
        steps.append({"tool": name, "args": dict(SAFE_ARGUMENTS[name])})
    return steps


def make_pack(candidate: dict[str, Any], available_tools: Iterable[str]) -> dict:
    """Create a validated read-only skill pack from one unchanged candidate."""
    names, skill_id = _validated_candidate(candidate)
    pack = {
        "id": skill_id,
        "title": ("Auto: " + " + ".join(name.replace("_", " ") for name in names))[:80],
        "purpose": (
            "A read-only recipe for a tool sequence with at least three successful occurrences."
        ),
        "steps": _pack_steps(names),
    }
    from custom_jarvis import skillpacks

    problems = skillpacks.validate(pack, available_tools)
    if problems:
        raise ValueError("Generated recipe failed validation: " + "; ".join(problems))
    return pack
