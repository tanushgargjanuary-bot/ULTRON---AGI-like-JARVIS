# ULTRON — current next actions

> **Current operating snapshot — 2026-11-30.** Live state checked after PR #52 merged. Recheck before acting.
>
> - `main` at start of AES adoption: `5029b1208ea30da3e1bb45da3d1e468feedde39e`.
> - PR #52 (Antigravity CLI handoff) merged as that commit. PR #53 (AES task-contract adoption) is open; head `ce27e69401fb15f389a6d0cd66a6886d445e4d0e`; fast branch checks were in progress at the time of this snapshot.
> - Latest main fast gate passed [46303920330](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/actions/runs/46303920330); archive check passed [46303720345](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/actions/runs/46303720345); full verify [46303720340](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/actions/runs/46303720340) was still running.
> - PR #21 remains open but is 106 commits behind main and its verify run failed; do not merge as-is. PR #41 remains open, is 82 commits behind, and is not mergeable; its Pillow 13 update drops Python 3.10 support and its broad SDK/dependency ranges need compatibility review.
> - Owner-machine hardware/provider checks remain unverified. No AOC MCP runtime or native harness adapter is enabled by the AES adoption.
>
**Historical snapshot date:** 2026-11-29
**Main commit inspected:** `51990d545e27354cea134a50d89f83f7f1f60b27`
**Permanent integration branch:** `main`
**Important:** this is a dated snapshot. Re-read live branches, PRs, protection and Actions before acting.

## Current health

The main commit inspected above passed all four relevant hosted checks:

| Check | Run | Result |
|---|---:|---|
| Full Linux and Windows verification | [46242605315](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/actions/runs/46242605315) | Passed |
| Fast branch gate | [46242605365](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/actions/runs/46242605365) | Passed |
| Native Rust build | [46242605335](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/actions/runs/46242605335) | Passed |
| Archive check | [46242605320](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/actions/runs/46242605320) | Passed |

This is hosted evidence only. It does not prove the owner's real audio, camera, display, GPU, provider keys, or interactive Windows setup.

## First: finish the work already in progress

### 1. Inspect the documentation/comment pass branch

Branch: `arena/8c75f708-ultron-agi-like-jarvis` (9 commits ahead of the main commit inspected here).

- Its two latest fast-gate runs failed because `docs/MAP.md` was stale, not because the gate reported a Python test or Ruff failure: [46246535160](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/actions/runs/46246535160) and [46247247149](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/actions/runs/46247247149).
- First fetch and inspect the live branch tip and the full diff. Do not assume the branch is unchanged from those runs.
- If Python module docstrings or module/test mappings changed, run `python scripts/map.py --write`, inspect the generated diff, then run `python scripts/fast_verify.py` and the relevant full checks.
- Do not merge until required checks pass on the final branch head. Keep the branch focused and preserve its work.

### 2. Reassess computer-awareness PR #21

[PR #21](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/pull/21) adds a read-only view of running apps and a loader for written skills. It has 2 commits and 22 changed files, but its recorded base was `252a299`, then 105 commits behind the main commit inspected here.

- Re-read the live PR and compare it with current main.
- Identify which parts are still useful and which overlap with newer code.
- Rebase or rebuild only after reviewing conflicts and tests. Do not merge the old head as-is.
- The Minecraft live-session check described in that PR was not completed in its original work session.

### 3. Review Dependabot PR #41 separately

[PR #41](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/pull/41) proposes updates to google-genai, Pillow, OpenCV, cryptography and Ruff. It is a bot PR and is outside the standing permission to merge agent-authored PRs. Review compatibility and the real install checks; the owner decides whether to accept it.

## Agent continuity and Antigravity CLI

- Root `AGENTS.md` is the always-on project rule file read by Antigravity CLI.
- Workspace skill: `.agents/skills/ultron-session-handoff/SKILL.md`.
- Manual command in the CLI: `/ultron-session-handoff`.
- Start and use the terminal agent as described in [AGY_CLI.md](AGY_CLI.md).
- Every meaningful engineering task must leave a session-log entry and concise engineering-log entry. Medium/large work or changed project state must refresh this page and the canonical handoff. The final chat response is not a substitute for repository records.

## Repository snapshot

At the time of this audit, the branch list contained `main`, `arena/8c75f708-ultron-agi-like-jarvis`, `arena/850afbc9-ultron-agi-like-jarvis`, `dependabot/pip/python-all-28a362de89`, and `feat/computer-use-skills`. Twelve protected archive tags remained. Main protection required:

- `fast offline gate`
- `linux — suite and instruments`
- `windows — the machine the claims are about`

Re-read the branch list, PRs, ruleset and protection before using this snapshot. Do not delete a branch outside the guarded archive process.

## Rules for the next agent

1. Read the [canonical handoff](specifications/SYSTEM_OVERVIEW.md), this file, `AGENTS.md`, `WORKING-PHILOSOPHY.md`, `DECISIONS.md`, and `docs/AGENT_MAINTENANCE.md`.
2. Run `python scripts/agent_workspace.py` and inspect full changes and uncommitted work before editing.
3. Re-check the live main SHA, branches, PRs, required checks and latest Actions. This document is a snapshot, not live data.
4. Work on `main` for small, low-risk, non-parallel work when authorized. Use a short-lived branch when isolation or rollback risk justifies it.
5. Do not weaken tests, merge an external PR, delete a branch, download models, add dependencies, or change referee files without the required owner permission.
6. Run focused tests, the fast gate, the full gate and applicable native/install checks. State skipped and unverified checks clearly.
7. Finish the task using `/ultron-session-handoff` or the same skill instructions. Update repository records before the final reply.

## Done recently

- The Rust helper builds on Windows through the native-build workflow.
- The optional freeze watch is implemented, disabled by default, and records stalls without restarting ULTRON.
- The web client and phone/web remote dashboard were removed at the owner's request.
- Root-level durable handoff and agent-maintenance rules remain the source of project continuity.
