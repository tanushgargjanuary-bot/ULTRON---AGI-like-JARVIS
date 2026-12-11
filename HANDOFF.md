> **Current handover:** [`docs/specifications/SYSTEM_OVERVIEW.md`](docs/specifications/SYSTEM_OVERVIEW.md). This file preserves older phase notes; its status counts and CI results are historical.

build 1.2.36 · 2026-11-07

The documents a new agent needs, and one new page: `WORKING-PHILOSOPHY.md` - the one rule,
how we talk, how a change is made, what is never allowed, how we debug, and the checklist
before a push. `docs/specifications/SYSTEM_OVERVIEW.md` is the same thing applied to today: what
stands, what is open, three commands, and ten traps that already cost time.

Corrected rather than appended: `GATEKEEPERS.md` still said "there is no CI, so nothing has
ever run on Windows". Both were false. `docs/engineering/HISTORICAL_JOURNEY.md` stopped at 1.2.17 and now runs
to 1.2.36. `DECISIONS.md` carries the 1.2.33-1.2.35 decisions (tool schema as a provider
contract, a close code is not a diagnosis, a crash leaves a file). `docs/MAINTAINERS.md`
is filled from the owner's own recorded words, with the last section left empty for him.

Build 1.2.35 closed the fault that made the assistant blame his API key for a malformed tool
list; `docs/CONNECTION.md` is the plain-words page for it.

State: 1,737 tests OK (skipped=8), 10.8 MB / 547 files, gate 22 / 13 / 0 on Linux without
hardware, both CI jobs green.

build 1.2.24 · 2026-11-06

Both performance levers are closed and the gate explains itself.

- Warm connection: `providers/connections.py`; 10 conns/6.805 ms -> 1 conn/0.558 ms (`scripts/bench_connection.py`).
- Prompt: 16,620 chars (~4,155 tokens) measured by `scripts/profile_turn.py`; `PromptBudget` in `tests/test_performance_budget.py` stops growth at 20,000.
- `core/sidecar.py` restores the sidecar's executable bit, so a lost bit can no longer hide the Go watcher.
- `scripts/proof_gate.py` prints why claims are open: Windows 4, audio or display 3, keys 3, hardware 1, packages 1, your voice 1.
- State: HEAD green, 1,388 tests OK (skipped=6), gate 16 / 13 / 0.
- Open: one unreproduced Qt teardown segfault seen once inside verify; loop id is in the async key, so a reconnect in a new loop gets a new pool rather than a stale one.

# HANDOFF — Ultron (built on MARK LVI)

> The assistant is named **Ultron**. Upstream application: MARK LVI by FatihMakes (CC BY-NC 4.0); that
> attribution and licence stay. It answers to "Ultron", "Jarvis" and "Mark" without correcting the user.

**Purpose of this file:** let a *different* AI (or a future me) pick this project up in one read, without
re-opening old conversations and without breaking anything the user already decided.

**Written:** 2026-11-05 · **Author of the current baseline:** previous Arena session
**Current artifact:** `ultron.zip` (see workspace `release.txt` for size / file count / SHA256)
**Active source:** `mark-jarvis/` · **Upstream:** FatihMakes/Mark-LVI @ `0101e540ac4b16cc3a862d9979e08fefcc1c7a01` · **License:** CC BY-NC 4.0

---

## 0. The one-paragraph brief

MARK is a working voice assistant on Windows (PyQt6 HUD, avatar, Gemini Live or any OpenAI-compatible
provider). On top of it we ported a namespaced, deterministic evidence/repair engine (`custom_jarvis/`)
plus consent-first, human-approved preference memory. That baseline is built and offline-verified.
The **next stage is designed but not built**: reviewed self-improvement (propose → approve → isolate →
test → approve → activate), native role-based sub-agents, background desktop operation, risk-tiered
consent, and multi-provider routing. **The user has not authorised implementation.** Do not write code
for it until they say so explicitly.

---

## 1. Rules of engagement (non-negotiable)

1. **No implementation without explicit permission.** The user repeatedly said "discussion only". If in
   doubt, ask. Do not "just prototype it".
2. **Never weaken a test or an assertion** to make something pass. Baseline must hold at
   ≥ 209 tests, 312 ported assertions, 10 exact-anchor mutation gates, 15/15 seeded mutations.
3. **Never bypass the safety path**: `ControlledRegistry.execute`, `EvidenceEngine.prepare_args`,
   `core/custom_gate.dispatch`, `core/confirm.request`. Approval tokens come from the UI, never the model.
4. **No `exec`/`eval`** of model-produced source. Adapters only via `AdapterProgram`.
5. **Preserve CRLF** in `main.py`, `core/prompt.txt`, `actions/proactive.py`, `run.bat` and other files
   created with CRLF — the project is Windows-first.
6. **Do not silently persist inferred preferences, personality, health or mood.** Only approved enums.
7. **RAM warnings stay disabled.** Meter and on-request status stay. Do not re-enable nagging.
8. **Do not claim capabilities you cannot demonstrate.** No AGI language, no "zero issues", no
   "100×", no test-count-as-proof. Windows behaviour is unverified until run on Windows.
9. **Respect licences.** Upstream is CC BY-NC 4.0 and non-commercial; keep attribution to FatihMakes.
   Anything pulled from GitHub needs separate licence and security review, and is never auto-executed.
10. **Do not download large models or add heavy dependencies** without the user's informed consent.

---

## 2. Current state — what exists and is verified
