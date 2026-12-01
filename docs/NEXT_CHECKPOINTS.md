# ULTRON — current next actions

> **Baseline reset — 2026-12-01 (after PR #56 and #58).** Verified live after PR #56 merged. This section supersedes the stale 2026-12-01 snapshot above; recheck GitHub before acting.
>
> - `main`: `bbc20a558f0ac720c7dc4c4988bd0673688b8209` (PR #56, reminder scheduler wording). The merge is verified on GitHub; post-merge Actions results were not returned by the workflow query, so do not claim post-merge CI is green.
> - Protected branch checks read live: `fast offline gate`, `linux — suite and instruments`, and `windows — the machine the claims are about`. Do not bypass them.
> - Open work reviewed: PR #58 routing (#3), PR #59 unified undo (#5), PR #21 situation-awareness/skills, PR #41 dependency ceilings.
> - PR #58 merged as `45302d1` (routing, vision-capability sync and spoken refusal handling). Post-merge fast, Linux and Windows checks were running at this update; verify their final conclusions before relying on the merge.
> - PR #59 is **not approved for merge**: `core/undo.py` snapshots a path and later reopens it for undo without rejecting symlinks or pinning the resolved inode/path. A path replaced with a symlink can redirect the restore/unlink outside the original target. Require symlink-safe path identity, atomic restore, and adversarial tests before integration.
> - PR #21 contains useful read-only situation awareness and bounded skill-document loading. GitHub rejected the merge after PR #58 with a merge-conflict response; its branch was left untouched. Rebase against current main, preserve the retired OwnerFiles deletion, regenerate `docs/MAP.md`, and rerun all required checks.
> - PR #41 broadens major dependency upper bounds (`google-genai <4`, `Pillow <14`, `opencv-python <6`, `cryptography <51`). Fresh-install CI passed on its branch, but compatibility review is still required; keep owner approval for dependency-policy changes.
> - Hosted CI is not owner-machine evidence. Real microphone/camera, UI, desktop-control, provider credentials, model routing/failover, Windows/Linux install, and recovery workflows still need an owner-machine smoke pass.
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

### 1. Re-scope issue #3 before touching the router

[Issue #3](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/issues/3) opens with "`core/routing.py` is built, tested, and never called". At `85428e0` that is no longer true: `main.py` builds a `RoutingTable` and a `RoutedLLM` for the pipeline engine, and `core/routing_runtime.py` imports from `core.routing` directly. The issue's other named file, `core/intent_router`, is not in the tree.

- Decide what actually remains. The live path (`_engine_mode() != "pipeline"`) sets `_routing_runtime = None`, so routing covers the pipeline engine only.
- The issue's proof asks for a console or `verification/` line naming the model each request took. That line was not found in this read; it is the part still worth doing.
- Do not close the issue on this reading alone. The owner wrote it.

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


## Follow-up after routing integration

- PR #21 was refreshed by its author onto current main (`45302d1`), so the prior merge-conflict blocker is gone. Its latest head `8f3df52` fixes the fast-gate finding: an extra blank line at EOF in `docs/engineering/SESSION_LOG.md`. Re-run/confirm fast, Linux and Windows checks before merging.
- PR #60's Linux suite and fast gate passed; Windows suite was still running at the latest check. Merge only after Windows succeeds.
- PR #41 is 48 commits behind current main. Its old CI passed, but it needs a fresh rebase and current Linux/Windows/fast plus fresh-install matrix before integration. Its dependency changes broaden major ceilings; preserve the measured PyQt6 <6.12 limit.
- PR #59 remains blocked by undo path/symlink identity risk and CodeFactor/static-analysis findings. Do not merge as-is.
