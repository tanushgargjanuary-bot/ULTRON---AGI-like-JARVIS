# Use ULTRON with Antigravity CLI

This guide keeps the terminal workflow simple. You can speak to the agent in normal sentences. You do not need to remember complex Git commands to ask it to work, but the agent must follow the repository rules and leave a handoff behind.

## 1. Open ULTRON in the terminal

Open PowerShell and go to the ULTRON repository folder:

```powershell
cd "C:\path\to\ULTRON---AGI-like-JARVIS"
agy
```

Run **agy** from the repository root, not from a random parent folder. Antigravity CLI discovers the root AGENTS.md rules and the project skill under .agents/skills/. Follow Google's [Antigravity CLI setup guide](https://antigravity.google/docs/cli/tutorial/) if agy is not installed or the command is not found.

This uses a local working copy of the repository. Git is needed for local branches, commits, and pushes. If Git is not installed, the agent may still edit files, but it cannot complete the normal Git workflow until Git is available.

## 2. Start a task

Use plain language. For example:

> Continue ULTRON from the repository handoff. Read the current next actions, inspect the live branch and file changes, then complete the highest-priority safe task. Follow all project rules and update the handoff before you stop.

The agent must read:

1. docs/specifications/SYSTEM_OVERVIEW.md — the project handoff.
2. docs/NEXT_CHECKPOINTS.md — the dated next-action list.
3. AGENTS.md and WORKING-PHILOSOPHY.md — the project rules.
4. DECISIONS.md — the owner's choices.
5. The newest entries in docs/engineering/SESSION_LOG.md and log.txt.

It must then run python scripts/agent_workspace.py and inspect the actual changes. The written notes do not replace a live GitHub check.

## 3. Let the agent close the task

The project has an always-on rule in AGENTS.md. Before its final reply, the agent must use the session-handoff skill and update the repository records. This applies even when the task is blocked or unfinished.

The skill is also a CLI slash command:

```text
/ultron-session-handoff
```

Use that command as a manual fallback when the agent has not done the closeout. After adding or changing a skill while the CLI is running, use /skills reload or start a new conversation so the CLI refreshes its skill list.

The agent must record what changed, what tests ran, what failed or was skipped, what remains unknown, and the first next action. It must save those records in the repo, not only in the chat. Medium and large work must also refresh the canonical handoff and next actions.

## 4. Handy CLI commands

| Command | What it does |
|---|---|
| /diff | Review the files changed by the agent |
| /resume | Continue an earlier Antigravity CLI conversation |
| /context | Inspect the current context use |
| /usage | Inspect CLI usage |
| /ultron-session-handoff | Run ULTRON's end-of-task record procedure |

/resume is useful, but it is not the project's long-term memory. The repository handoff must still work when a different agent, model, machine, or fresh conversation takes over.

## 5. What is saved between agents

- Current project state and architecture: docs/specifications/SYSTEM_OVERVIEW.md.
- Next tasks and blockers: docs/NEXT_CHECKPOINTS.md.
- Owner decisions: DECISIONS.md.
- Work history and test evidence: docs/engineering/SESSION_LOG.md and log.txt.
- Permanent rules: AGENTS.md and docs/AGENT_MAINTENANCE.md.

Follow the branching and PR policy in `AGENTS.md` and `DECISIONS.md` (authorized small, low-risk edits may be committed directly on `main`, while medium/large tasks use a dedicated branch and pull request). Commit the work and its handoff records together, and do not leave the only copy of important work in an uncommitted local file.

## Notes on memory use

The CLI lets you work in a terminal instead of keeping the full Antigravity desktop app open. This change does not measure or guarantee a particular RAM saving; actual memory use depends on the CLI version, model, tools, and other running processes.

## Official Antigravity references

- [CLI tutorial](https://antigravity.google/docs/cli/tutorial/)
- [CLI commands](https://antigravity.google/docs/cli/reference)
- [Rules and automatic discovery](https://antigravity.google/docs/rules/)
- [Skills and CLI skill paths](https://antigravity.google/docs/skills)

## 6. Herdr + Headless `opencode run` Orchestration Workflow

When running in Herdr as Lead Architect:

1. **Pre-flight & Workspace:** Verify `git`, `uv`, `hc`, `gh auth status`, and `opencode models`. Keep a clean workspace at `C:\dev\ultron` (outside OneDrive) and sync dependencies with `uv`.
2. **Route & Sandbox:** Small, low-risk edits (1 module, no policy/API/workflow change) may run directly on `main` in `C:\dev\ultron`. Medium/large tasks use a dedicated branch and sibling worktree (`C:\dev\ultron-<folder>`).
3. **File-Based Handoff:** Write exact line-by-line instructions to `task_blueprint.md` in the active workspace, then delegate typing to a headless worker (`opencode run --auto`).
4. **Coherent Review & Cleanup:** Read `task_result.md` and `git diff`, then delete `task_blueprint.md` and `task_result.md` before committing.
5. **Sequential Gates:** Run `uv run python scripts/fast_verify.py`, `uv run python scripts/verify.py`, `uv run python scripts/proof_gate.py`, and `git diff --check` one at a time.
6. **Handoff & Atomic Commit:** Update `docs/engineering/SESSION_LOG.md` and `log.txt` (newest-first) via `/ultron-session-handoff`, then commit implementation and handoff docs together.
