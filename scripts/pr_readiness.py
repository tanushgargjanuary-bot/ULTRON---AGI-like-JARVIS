"""Audit one PR's promotion readiness; never merge or guess.

Run: python scripts/pr_readiness.py <PR_NUMBER>
Optional: --rerun-failed retries only failed/cancelled Actions jobs after the report.
Requires authenticated GitHub CLI. Reruns require Actions write permission.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_CHECKS = (
    "fast offline gate",
    "linux — suite and instruments",
    "windows — the machine the claims are about",
)


@dataclass
class Finding:
    status: str
    title: str
    detail: str
    url: str = ""


def command(args: list[str], *, cwd: Path = ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, text=True, encoding="utf-8",
                          errors="replace", stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, check=False)


def gh_json(*args: str) -> Any:
    result = command(["gh", *args])
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"gh {' '.join(args)} failed")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"GitHub CLI returned invalid JSON for {args[0]}") from error


def map_is_current() -> tuple[bool, str]:
    try:
        from scripts.map import report
        generated, problems = report()
        current = (ROOT / "docs" / "MAP.md").read_text(encoding="utf-8")
    except (OSError, ImportError, ValueError) as error:
        return False, f"could not calculate generated map: {error}"
    if problems:
        return False, f"module map reports {len(problems)} organisation gap(s)"
    current_map = generated + "\n"
    if current != current_map:
        return False, "docs/MAP.md is stale; run python scripts/map.py --write"
    return True, "docs/MAP.md matches scripts/map.py"


def _pr_findings(pr: dict) -> list[Finding]:
    findings = []
    expected = (
        ("state", "OPEN", "PR state"),
        ("baseRefName", "main", "Base branch"),
    )
    for field, value, title in expected:
        if pr.get(field) != value:
            findings.append(Finding("BLOCK", title, f"Expected {value}, got {pr.get(field)}"))
    if pr.get("isDraft"):
        findings.append(Finding("BLOCK", "Draft status", "PR is still a draft"))
    if pr.get("mergeable") not in (True, "MERGEABLE"):
        findings.append(Finding("BLOCK", "Mergeability",
                                f"GitHub reports mergeability as {pr.get('mergeable')}"))
    if pr.get("reviewDecision") in ("CHANGES_REQUESTED", "REVIEW_REQUIRED"):
        findings.append(Finding("BLOCK", "Review decision", str(pr["reviewDecision"])))
    return findings


def _latest_check(matches: list[dict]) -> dict:
    """Choose the newest attempt by completion/start time, not API list order."""
    return max(matches, key=lambda item: (
        str(item.get("completedAt") or item.get("startedAt") or ""),
        str(item.get("state") or ""),
    ))


def _check_result(name: str, matches: list[dict]) -> Finding:
    if not matches:
        return Finding("PENDING", name, "No result attached to this PR head")
    latest = _latest_check(matches)
    state = str(latest.get("state", "UNKNOWN")).upper()
    bucket = str(latest.get("bucket", "")).lower()
    url = str(latest.get("link") or "")
    if state == "SKIPPED":
        return Finding("BLOCK", name, "Required check was skipped", url)
    if state in ("SUCCESS", "NEUTRAL") and bucket == "pass":
        return Finding("PASS", name, state, url)
    failures = ("FAILURE", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED")
    if bucket in ("fail", "cancel") or state in failures:
        return Finding("BLOCK", name, state, url)
    return Finding("PENDING", name, state, url)


def _check_findings(checks: list[dict]) -> list[Finding]:
    by_name: dict[str, list[dict]] = {}
    for check in checks:
        by_name.setdefault(str(check.get("name", "")), []).append(check)
    return [_check_result(name, by_name.get(name, [])) for name in REQUIRED_CHECKS]


def _additional_check_findings(checks: list[dict]) -> list[Finding]:
    failures = ("FAILURE", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED")
    grouped: dict[str, list[dict]] = {}
    for check in checks:
        grouped.setdefault(str(check.get("name", "")), []).append(check)
    findings = []
    for name, attempts in grouped.items():
        if name in REQUIRED_CHECKS:
            continue
        check = _latest_check(attempts)
        state = str(check.get("state", "UNKNOWN")).upper()
        bucket = str(check.get("bucket", "")).lower()
        if bucket in ("fail", "cancel") or state in failures:
            findings.append(Finding(
                "BLOCK", f"Additional check: {name}", state, str(check.get("link") or "")
            ))
    return findings


def refresh_map() -> None:
    result = command([sys.executable, "scripts/map.py", "--write"])
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "module-map regeneration failed")


def _local_findings(pr: dict) -> list[Finding]:
    findings = []
    head = command(["git", "rev-parse", "HEAD"])
    local_head = head.stdout.strip()
    head_matches = head.returncode == 0 and local_head == pr.get("headRefOid")
    if head_matches:
        findings.append(Finding("PASS", "Local checkout", f"HEAD is {local_head}"))
    else:
        findings.append(Finding("BLOCK", "Local checkout",
                                f"Expected PR head {pr.get('headRefOid')}, got {local_head or 'unavailable'}"))

    base = command(["git", "rev-parse", "origin/main"])
    local_base = base.stdout.strip()
    base_matches = base.returncode == 0 and local_base == pr.get("baseRefOid")
    if base_matches:
        findings.append(Finding("PASS", "Base checkout", f"origin/main is {local_base}"))
    else:
        findings.append(Finding("BLOCK", "Base checkout",
                                f"Expected PR base {pr.get('baseRefOid')}, got {local_base or 'unavailable'}; fetch main"))

    current, detail = map_is_current()
    findings.append(Finding("PASS" if current else "BLOCK", "Generated module map", detail))
    status = command(["git", "status", "--porcelain"])
    if status.returncode:
        findings.append(Finding("BLOCK", "Working tree", status.stderr.strip()))
    elif status.stdout.strip():
        findings.append(Finding("BLOCK", "Working tree",
                                "Uncommitted changes exist; review and commit them before promotion"))
    else:
        findings.append(Finding("PASS", "Working tree", "No uncommitted changes"))
    if head_matches and base_matches:
        diff = command(["git", "diff", "--check", "origin/main...HEAD"])
        if diff.returncode:
            findings.append(Finding("BLOCK", "Whitespace/conflict markers",
                                    diff.stdout + diff.stderr))
        else:
            findings.append(Finding("PASS", "Whitespace/conflict markers",
                                    "git diff --check passed"))
    return findings


def audit(pr_number: int) -> dict[str, Any]:
    pr = gh_json(
        "pr", "view", str(pr_number), "--json",
        "number,state,isDraft,mergeable,baseRefName,baseRefOid,headRefName,headRefOid,reviewDecision,url",
    )
    checks = gh_json(
        "pr", "checks", str(pr_number), "--json",
        "name,state,bucket,link,workflow,startedAt,completedAt",
    )
    findings = (_pr_findings(pr) + _check_findings(checks)
                + _additional_check_findings(checks) + _local_findings(pr))
    return {
        "pr": pr,
        "head_sha": pr.get("headRefOid"),
        "checks": checks,
        "findings": [asdict(item) for item in findings],
        "ready": all(item.status == "PASS" for item in findings),
    }


def rerun_failed(report: dict[str, Any]) -> list[str]:
    """Retry only failed/cancelled runs; passing jobs are never restarted."""
    requested = []
    seen: set[str] = set()
    grouped: dict[str, list[dict]] = {}
    for check in report["checks"]:
        grouped.setdefault(str(check.get("name", "")), []).append(check)
    for attempts in grouped.values():
        check = _latest_check(attempts)
        bucket = str(check.get("bucket", "")).lower()
        link = str(check.get("link") or "")
        state = str(check.get("state", "UNKNOWN")).upper()
        if (bucket not in ("fail", "cancel")
                and state not in ("FAILURE", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED")):
            continue
        if not link:
            continue
        match = re.search(r"/actions/runs/(\d+)", link)
        if not match:
            continue
        run_id = match.group(1)
        if run_id in seen:
            continue
        seen.add(run_id)
        result = command(["gh", "run", "rerun", run_id, "--failed"])
        if result.returncode:
            requested.append(f"FAILED {run_id}: {result.stderr.strip()}")
        else:
            requested.append(f"REQUESTED {run_id}")
    return requested


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pr", type=int, help="pull request number")
    parser.add_argument("--rerun-failed", action="store_true",
                        help="retry only failed/cancelled jobs after auditing")
    parser.add_argument("--refresh-map", action="store_true",
                        help="regenerate docs/MAP.md before auditing; changes are not committed")
    args = parser.parse_args(argv)
    try:
        if args.refresh_map:
            refresh_map()
        report = audit(args.pr)
        if args.rerun_failed:
            report["reruns"] = rerun_failed(report)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if report["ready"] else 1
    except (RuntimeError, OSError) as error:
        print(f"PR readiness audit failed closed: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
