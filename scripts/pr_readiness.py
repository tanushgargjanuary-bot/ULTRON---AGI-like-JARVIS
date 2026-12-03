"""Audit a pull request's promotion readiness without merging or guessing.

Run: python scripts/pr_readiness.py <PR_NUMBER>
Optional: --rerun-failed retries only failed/cancelled Actions runs after the report.
Requires GitHub CLI authentication and read access. Reruns require Actions write access.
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
    """Run a command without a shell; preserve stderr for actionable failures."""
    return subprocess.run(
        args, cwd=cwd, text=True, encoding="utf-8", errors="replace",
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )


def gh_json(*args: str) -> Any:
    result = command(["gh", *args])
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"gh {' '.join(args)} failed")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"GitHub CLI returned invalid JSON for {args[0]}") from error


def map_is_current() -> tuple[bool, str]:
    """Compare the committed module map with the generator's in-memory output."""
    try:
        from scripts.map import report
        generated, problems = report()
        current = (ROOT / "docs" / "MAP.md").read_text(encoding="utf-8")
    except (OSError, ImportError, ValueError) as error:
        return False, f"could not calculate generated map: {error}"
    expected = generated + "\n"
    if problems:
        return False, f"module map reports {len(problems)} organisation gap(s)"
    return current == expected, "docs/MAP.md matches scripts/map.py" if current == expected else "docs/MAP.md is stale; run python scripts/map.py --write"


def audit(pr_number: int) -> dict[str, Any]:
    """Collect PR metadata and check states for one immutable head SHA."""
    pr = gh_json(
        "pr", "view", str(pr_number), "--json",
        "number,state,isDraft,mergeable,baseRefName,headRefName,headRefOid,reviewDecision,url",
    )
    checks = gh_json(
        "pr", "checks", str(pr_number), "--json",
        "name,state,bucket,link,workflow,startedAt,completedAt",
    )
    findings: list[Finding] = []
    if pr.get("state") != "OPEN":
        findings.append(Finding("BLOCK", "PR state", f"Expected OPEN, got {pr.get('state')}"))
    if pr.get("isDraft"):
        findings.append(Finding("BLOCK", "Draft status", "PR is still a draft"))
    if pr.get("baseRefName") != "main":
        findings.append(Finding("BLOCK", "Base branch", f"Expected main, got {pr.get('baseRefName')}"))
    if pr.get("mergeable") not in (True, "MERGEABLE"):
        findings.append(Finding("BLOCK", "Mergeability", f"GitHub reports mergeability as {pr.get('mergeable')}"))
    if pr.get("reviewDecision") in ("CHANGES_REQUESTED", "REVIEW_REQUIRED"):
        findings.append(Finding("BLOCK", "Review decision", str(pr["reviewDecision"])))

    by_name: dict[str, list[dict[str, Any]]] = {}
    for check in checks:
        by_name.setdefault(str(check.get("name", "")), []).append(check)
    for required in REQUIRED_CHECKS:
        matches = by_name.get(required, [])
        if not matches:
            findings.append(Finding("PENDING", required, "No result attached to this PR head"))
            continue
        latest = matches[-1]
        state = str(latest.get("state", "UNKNOWN")).upper()
        bucket = str(latest.get("bucket", "")).lower()
        url = str(latest.get("link") or "")
        if bucket == "pass" or state in ("SUCCESS", "NEUTRAL", "SKIPPED"):
            # SKIPPED is not evidence for a required platform test.
            if state == "SKIPPED":
                findings.append(Finding("BLOCK", required, "Required check was skipped", url))
            else:
                findings.append(Finding("PASS", required, state, url))
        elif bucket in ("fail", "cancel") or state in ("FAILURE", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED"):
            findings.append(Finding("BLOCK", required, state, url))
        else:
            findings.append(Finding("PENDING", required, state, url))

    current, map_detail = map_is_current()
    findings.append(Finding("PASS" if current else "BLOCK", "Generated module map", map_detail))
    diff = command(["git", "diff", "--check", "origin/main...HEAD"])
    if diff.returncode:
        findings.append(Finding("BLOCK", "Whitespace/conflict markers", diff.stdout + diff.stderr))
    else:
        findings.append(Finding("PASS", "Whitespace/conflict markers", "git diff --check passed"))

    return {
        "pr": pr,
        "head_sha": pr.get("headRefOid"),
        "checks": checks,
        "findings": [asdict(item) for item in findings],
        "ready": all(item.status == "PASS" for item in findings),
    }


def rerun_failed(pr_number: int, report: dict[str, Any]) -> list[str]:
    """Retry only completed failed/cancelled runs; never dispatch duplicate full workflows."""
    urls = []
    seen: set[str] = set()
    for check in report["checks"]:
        bucket = str(check.get("bucket", "")).lower()
        link = str(check.get("link") or "")
        if bucket not in ("fail", "cancel") or not link or link in seen:
            continue
        seen.add(link)
        # gh accepts a run URL or run ID. A check link may instead be a job URL;
        # derive the run URL only from a recognised Actions URL shape.
        marker = "/actions/runs/"
        if marker not in link:
            continue
        match = re.search(r"/actions/runs/(\\d+)", link)
        if not match:
            continue
        run_id = match.group(1)
        result = command(["gh", "run", "rerun", run_id, "--failed"])
        if result.returncode:
            urls.append(f"FAILED {run_id}: {result.stderr.strip()}")
        else:
            urls.append(f"REQUESTED {run_id}")
    return urls


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pr", type=int, help="pull request number")
    parser.add_argument("--rerun-failed", action="store_true",
                        help="retry only failed/cancelled jobs after auditing; never rerun passing jobs")
    args = parser.parse_args(argv)
    try:
        report = audit(args.pr)
        if args.rerun_failed:
            report["reruns"] = rerun_failed(args.pr, report)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if report["ready"] else 1
    except (RuntimeError, OSError) as error:
        print(f"PR readiness audit failed closed: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
