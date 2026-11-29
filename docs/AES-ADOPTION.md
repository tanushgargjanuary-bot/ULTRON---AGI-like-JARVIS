# AES adoption — ULTRON

**Profile:** Advanced  
**AES contract:** 1.0.0  
**AOC runtime:** Not enabled by this adoption.

## Purpose

Use the common AES task, handoff, verification, and risk vocabulary while preserving ULTRON's stricter evidence-first engineering rules and existing agent workflow.

## Authority and precedence

1. The owner's current explicit instructions and recorded decisions in `DECISIONS.md`.
2. Root `AGENTS.md`, `WORKING-PHILOSOPHY.md`, `GATEKEEPERS.md`, and the mandatory maintenance procedure.
3. The canonical handoff in `docs/specifications/SYSTEM_OVERVIEW.md` and the live action list in `docs/NEXT_CHECKPOINTS.md`.
4. Existing tests, proof gates, release/update controls, and archive protections.
5. The AES manifest and generic AES/AOC guidance.

AES is additive. The rule that every claim needs evidence remains the highest engineering principle. Do not infer permission from a task lease, branch, agent registration, capability declaration, or conversation.

## Task contract

Each task must declare objective, acceptance criteria, allowed paths, protected paths, risk, dependencies, base revision, and verification plan. Keep one active task per worker until the repository's test and workspace model proves safe parallelism. Use an isolated worktree for parallel or risky work. Reservations are advisory, not a sandbox.

## Protected decisions

- Never bypass, weaken, or relabel the proof gate to make a feature appear verified.
- Do not make autonomous self-modification, change the referee, alter release/update behavior, or install startup persistence without explicit owner approval.
- Do not expose provider credentials or run owner-device sensor checks without consent.
- Preserve archive tags, branch protection, and the permanent `main` integration branch. Follow the existing guarded archive process.
- Do not delete branches, tags, data, or user files without explicit approval.
- Do not treat hosted CI as evidence for owner hardware, real providers, audio, camera, display, GPU, or interactive workflows.

## Verification and handoff

Use the repository's mandatory `/ultron-session-handoff` procedure before ending meaningful work. Record exact commits, tests, CI runs, failures, skipped checks, unverified claims, and the next action. Keep the canonical handoff and next checkpoints current. Never claim Antigravity CLI, RAM savings, or live device integration is verified until tested on the owner's machine.

## Integration boundary

This adoption adds only a manifest, an adoption guide, and a reference from the existing agent rules. It does not enable AOC, install harness configuration, alter application code, or grant write permission. Native harness connectivity, lifecycle adapters, workspace isolation, and production host trust remain separate gates.
