> **Live snapshot — 2026-12-02, cost-meter and undo follow-up review.** Recheck GitHub before acting; this is a dated record, not live branch state.
>
> - Current `main` inspected: `6c643f503ea16ae7e41f92e5c8c4b02d583bf9b1`.
> - PR #66 (`feat/persistent-quota-ledger`, head `29619ca5faad2fa0b44d4f86c009be8c0e24941f)) has green fast, Linux and Windows checks on its inspected head. It is 1 commit behind current main; the overlapping `docs/CAPABILITIES.md` and generated `docs/MAP.md` changes need reconciliation. Do not merge as-is.
> - PR #67 (`feat/model-cost-meter`, head `8f8fc03c1530dab6a3b70c15aa8614b66f98c434)) is stacked on #66. Its fast check and Reviewdog passed; it has no full main-based matrix yet.
> - PR #68 ([integration validation](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/pull/68)) contains #66 + #67 + cost-meter fixes. Its code revision before handoff documentation is `c922778cebdcb04e01a7a943879c23911d0815ac`. It targets main for combined validation, but GitHub reports it not mergeable; the initial comparison was 85 commits ahead / 1 behind. `docs/CAPABILITIES.md` has since been reconciled with current main. No Actions runs were returned for its inspected head. No local tests were run in this environment.
> - Cost-meter defects fixed on the PR #68 branch: a single request crossing both configured warning and 100% cap now emits both events; Gemini Live and routed-runtime callers iterate all events; custom warning thresholds (1–100) survive ledger reload. Regression tests cover both cases.
> - PR #63 remains draft. Linux and Windows checks passed on its inspected head, but file undo still has a TOCTOU race: final unlink/replace operations resolve pathnames after identity checks. Keep it blocked. A secure fix needs directory-handle-relative operations and a verified Windows equivalent, or a deliberate fail-closed policy.
> - `docs/MAP.md` is generated and is now stale after the Python line changes in the cost fix. Do not hand-edit it. Run `python scripts/map.py --write` in a full checkout before treating the handoff as complete.
> - Hosted CI is not owner-machine proof. Microphone, camera, display, provider billing, spoken warnings and desktop-control checks remain for the owner's PC.
>
> **Next actions:** reconcile PR #66 with main and regenerate the map; obtain full CI on the combined stack; review and resolve all remaining PR #67/#68 findings; then fix PR #63 with race-safe operations and deterministic Linux/Windows tests.
>
---

> **Live baseline — 2026-12-01, after PR #41.** Re-read live GitHub state before every new task.
>
> - `main`: `08f748de66c38976c463dbeb4c8bb89e5a661bc7`.
> - Merged: PR #21 (`b1929db`, situation awareness and written skills), #58 (`45302d1`, typed route switching, vision synchronization and spoken refusals), #59 (`12587dc`, unified undo), #60 (`4439f05`, handoff refresh), #62 (`de18074`, Actions dependencies), and #41 (`08f748d`, Python dependency updates).
> - PR #21, #58, #59 and #60 have successful post-merge fast, Linux and Windows required checks. PR #62 and #41 were merged after their PR-head matrices passed; their post-merge Linux/Windows/fresh-install runs were still in progress at this snapshot. Check the merge-commit runs before claiming post-merge CI is green.
> - Dependency update #41 changes the allowed ceilings for google-genai, Pillow, OpenCV and cryptography and updates Ruff. The measured PyQt6 ceiling remains `<6.12`. Its PR-head Linux/Windows and fresh-install Python 3.11–3.13 checks passed.
> - **Undo security follow-up:** PR #59 is merged, but its original file undo path still had symlink/path-replacement weaknesses. Draft PR #63 adds symlink-component rejection, target/parent identity checks, atomic file replacement and adversarial tests. It is not ready to merge: the initial fast gate failed because `docs/MAP.md` was stale; the map was refreshed, but the first fast gate failed on stale generated-map formatting; the map was corrected, and a new fast gate plus Linux/Windows checks were queued on the latest code head. Results must be checked before promotion. A remaining concurrent TOCTOU review is required. Do not describe undo as fully race-safe.
> - Only open PR at this snapshot: [#63](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/pull/63), draft security follow-up. PR #41 and #62 are merged.
> - Required `main` checks remain `fast offline gate`, `linux — suite and instruments`, and `windows — the machine the claims are about`. Never bypass them.
> - Hosted CI does not prove owner-machine operation. Real microphone/camera, UI/desktop-control, provider credentials, model routing/failover, installation and recovery still need owner-machine smoke tests.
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

[Issue #3](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/issues/3) opens with "`core/routing.py` is built, tested, and never called". At `0f8e7b1`, `main.py` builds `RoutingTable` and `RoutedLLM` for the pipeline engine, and passes the runtime to `PipelineEngine`. `core/gemini.py` and `actions/dev_agent.py` also request configured critic and evolution providers. The issue's other named intent-router module is not in the tree.

- Decide what actually remains. The live path (`_engine_mode() != "pipeline"`) sets `_routing_runtime = None`, so routing covers the pipeline engine only.
- `RoutedLLM.select` and `RoutedLLM.chat` print and log `ROUTE: purpose=… model=…`. `tests/test_routing_runtime.py` checks the conversation, evolution and critic routes and their model lines. A new regression test checks that `main.py` keeps `RoutedLLM` connected to `PipelineEngine`.
- `python -m unittest tests.test_routing_runtime -v` passed 17 tests on branch `feat/issue3-routing-proof`.
- Local branch `feat/issue3-routing-proof` is based on `0f8e7b1`. Its proof and map-output changes are committed as `c39f482`; documentation changes are committed separately. No hosted CI result exists yet.
- `python scripts/verify.py` ran 3,044 tests (44 skipped), 108 provider/UI checks, 1,000 offline stress scenarios and 15/15 seeded mutations. The map step then failed because the Windows CP1252 console could not print a Unicode arrow. After fixing that output path, four map tests, a direct map run, and the 6/6 fast gate passed. The full verifier was not rerun after this fix.
- The code selects configured purpose slots. It does not measure provider prices or infer which model is cheapest. The issue's remaining cost claim needs the owner's provider/account details and an explicit choice of how a “cheap request” is identified. Do not close or call it cost-aware until this is resolved and `python scripts/verify.py` passes on the final change.

### Branch scope: `feat/issue3-routing-proof`

- Purpose: document and prove the existing issue #3 routing wiring, plus fix the Windows console encoding failure found by the local verifier. No product runtime behavior changed.
- Changed files: `tests/test_routing_runtime.py`, `tests/test_map_claims.py`, `tests/test_proof_gate.py`, `tests/test_suite_assistant.py`, `scripts/map.py`, `CHANGELOG.md`, `log.txt`, `docs/MAP.md`, `docs/NEXT_CHECKPOINTS.md`, `docs/specifications/SYSTEM_OVERVIEW.md`, `docs/engineering/SESSION_LOG.md`.
- Evidence: `python -m unittest tests.test_routing_runtime tests.test_map_claims tests.test_proof_gate tests.test_suite_assistant` passed 175 tests; `git diff --check` passed; `python scripts/map.py` and `python scripts/map.py --write` passed; `python scripts/fast_verify.py` passed 6/6 checks with 368 Python files parsed and no provider requests. A temporary removal of `self._routing_runtime = llm` made `test_application_wires_the_router_into_the_pipeline` fail, then `main.py` was restored.
- Earlier full verifier on this tree before the map fix: 3,044 tests (44 skipped), 108/108 provider/UI checks, 1,000/1,000 stress scenarios, 15/15 seeded mutations; map stage failed on CP1252 output.
- Remaining: hosted CI on this branch, live provider routing, rerun full `python scripts/verify.py` after the final commit, and owner definition of “cheap request.”
- Next step for the next agent: review the diff, run the focused checks above, commit if coherent, then push/open a PR only with owner approval.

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
