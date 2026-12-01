---
name: ultron-session-handoff
description: Completes ULTRON's mandatory end-of-task closeout. Use before finishing any meaningful repository task, including blocked or partial work, so another agent can continue without the previous chat.
---

# ULTRON session handoff

This skill is the last step of every meaningful ULTRON engineering task. Do not wait for the owner to ask. The repository is the durable memory; the chat is not.

## 1. Inspect the final work

1. Read the Git status, current branch, current commit, and full diff, including staged and untracked files.
2. Inspect every changed path. Check for unrelated edits, secrets, personal data, generated artifacts, and accidental deletions.
3. Compare the implementation with the request, DECISIONS.md, AGENTS.md, and the relevant tests.

## 2. Update the records

Use the impact-based map in docs/AGENT_MAINTENANCE.md. Do not rewrite unrelated files.

Always for meaningful repository work:
- Add a dated entry to docs/engineering/SESSION_LOG.md.
- Add a concise newest-first entry to log.txt.

Also update the relevant files when the facts changed:
- docs/specifications/SYSTEM_OVERVIEW.md: current architecture, capabilities, evidence, limitations, branch/PR state, and important next actions.
- docs/NEXT_CHECKPOINTS.md: ordered next tasks, exact blockers, owner decisions, and verification state.
- DECISIONS.md: only when the owner made or changed a durable decision. Never infer consent from silence.
- GATEKEEPERS.md: when proof status or capability claims changed.
- Topic guides, ARCHITECTURE.md, readme.md, and docs/INDEX.md: only when their content or navigation changed.
- docs/MAP.md: regenerate with python scripts/map.py --write when Python module/test paths, docstrings, or their mapping changed. Never edit it by hand.
- CHANGELOG.md: for a user-visible feature, behavior, or release-worthy fix. A documentation-only workflow change does not automatically need a product changelog entry.

For medium/large work, new blockers, changed PR/branch/CI state, or changed next actions, refresh both the canonical handoff and next checkpoints. Mark snapshots with the date and exact commit inspected. A snapshot is not live data; the next agent must re-read GitHub and the current branch.

## 3. Record evidence honestly

For every check, say one of: passed, failed, skipped, not run, or blocked. Include the exact command and relevant output or CI run URL. Do not count partial/skipped as passing. Do not claim a platform, device, provider, or live workflow was tested unless it was.

For branch/PR state, record the branch name, exact SHA when known, PR number/state, and required-check status. Recheck current GitHub state rather than copying an earlier snapshot.

For unfinished work, record:
- What was completed.
- What remains.
- The exact files/branch/commit involved.
- The test or check that is failing or still needed.
- The first next command or action.
- Any owner decision or permission still required.

Do not hide a failure by closing the task, weakening a test, or describing it as environmental without evidence.

## 4. Validate the handoff

1. Check every new or changed documentation link and path.
2. Run focused tests and the required quality gates from docs/TEST_AUTOMATION.md and WORKING-PHILOSOPHY.md. For Python changes, keep docs/MAP.md current.
3. Re-read the handoff and next-action list as a new agent. They must answer: What is ULTRON? What is true now? What changed? What passed? What failed or is unknown? What should I do next?
4. Review git diff --check, git status --short, and the final diff. Commit only intentional changes. Include the required records with the implementation in the same coherent change/PR.
5. If commit/push is blocked, leave the records in the working tree and say exactly what is not committed or published. Never pretend another agent can see unpushed local files.

## 5. Final message to the owner

Use simple, short words. State what changed, what was tested, what remains unverified, and the next action. Do not paste the entire handoff into chat. Link to the repository records. Do not finish with a question when the next action is already clear.

## Manual use

Antigravity CLI exposes this workspace skill as the slash command shown below. The root AGENTS.md rule makes the closeout mandatory even when the owner does not type it:

```text
/ultron-session-handoff
```
