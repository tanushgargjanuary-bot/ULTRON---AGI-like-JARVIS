# ULTRON target system architecture

**Status:** target design and migration constraints, not a claim that every component is already implemented.
**Applies to:** the existing Python desktop application, optional Linux/Windows adapters, and the Rust helper.
**Decision:** evolve ULTRON as a **modular monolith with ports-and-adapters boundaries**. Do not split it into microservices or move files merely to make the tree look clean.

## 1. Design goals

1. **User control:** the user remains the authority for consequential, privacy-sensitive, and irreversible operations.
2. **Truthful execution:** a request, an accepted command, a completed effect, and a verified result are different states.
3. **Replaceable integrations:** model vendors, speech engines, desktop APIs, and external services are adapters, not the application core.
4. **Bounded autonomy:** plans, tool calls, retries, memory, background work, and self-modification have explicit limits.
5. **Recoverability:** failures are contained; persistent writes are atomic; mutations have evidence and a recovery path where possible.
6. **Cross-platform honesty:** capability availability and proof are per-platform and per-device. A hosted Linux or Windows pass is not proof of the owner's desktop hardware.
7. **Low operational complexity:** one desktop process and a small number of justified sidecars are preferable to a distributed system.

## 2. System context

```mermaid
flowchart TB
  U[User: voice, text, approval] --> UI[Desktop host: Qt HUD]
  UI --> APP[Session runtime]
  APP --> ORCH[Conversation and task orchestration]
  ORCH --> LLM[Provider ports]
  LLM --> EXT[Hosted or local model]
  ORCH --> GW[Tool gateway]
  GW --> SAFE[Policy, confirmation, argument freeze]
  SAFE --> CAP[Capability adapters]
  CAP --> OS[OS, applications, files, browser, public services]
  CAP --> EVID[Outcome and evidence]
  EVID --> ORCH
  ORCH --> STATE[State and memory ports]
  STATE --> DISK[(Local state)]
  APP --> HEALTH[Health, diagnostics, lifecycle]
  HEALTH --> SIDE[Optional native / accessibility sidecars]
```

The model is an untrusted decision-support component. It may propose a tool name, arguments, a plan, or text. It does not grant itself authority, mark an action approved, select a workspace outside policy, or declare an effect successful.

## 3. Runtime components and ownership

| Component | Current home | Owns | Must not own |
|---|---|---|---|
| Desktop host | `main.py`, `ui.py` | Qt lifecycle, user input/output, session startup/shutdown | policy decisions, provider transport details, tool business logic |
| Application orchestration | `main.py`, `providers/engine_pipeline.py`, `custom_jarvis/service.py` | turn lifecycle, routing, cancellation, tool result handoff | OS-specific implementation or permission authority |
| Provider adapters | `providers/` | LLM/STT/TTS/audio transport and vendor normalization | tool execution, memory policy, UI imports |
| Safety kernel | `core/policy.py`, `core/custom_gate.py`, `core/confirm.py`, `core/undo.py` | risk classification, approval, immutable approved arguments, undo gate | planner decisions, model identity, provider calls |
| Capability adapters | `actions/`, `plugins/`, `core/bridges.py`, `core/ui_*.py` | bounded interactions with one OS/service/domain | self-assigned trust or bypassing the safety gateway |
| Agent/domain services | `custom_jarvis/` | planning, goal checks, bounded skills, evidence, metacognition, repair proposals | direct privileged OS access outside the registered gateway |
| Persistence adapters | `memory/`, `core/paths.py`, state stores in `custom_jarvis/` | schemas, migration, atomic writes, retention and consent | prompts as a secret store or unbounded event history |
| Native helpers | `native/`, `sidecar/`, worker scripts | narrow OS primitives that Python cannot safely or reliably provide | independent user authority, policy, or unreviewed destructive recovery |

The current repository has multiple capability sources (inline declarations, actions, plugins, bridges, and custom tools). Keep them operational during migration. The **target** is one normalized descriptor and one dispatch gateway; do not pretend that the sources are already one implementation.

`providers/engine_pipeline.py` is currently a configuration/orchestration bridge co-located in the provider package; it is not a vendor adapter. Its `memory.config_manager` dependency is a known migration seam, while imports into UI and capability implementations remain prohibited. `providers/_tests.py` is a legacy test harness, not a runtime adapter. The architecture fitness tests scope adapter rules accordingly instead of pretending these two files already satisfy the target boundary.

## 4. Canonical request lifecycle

Every model-originated operation should converge on this sequence:

1. **Receive:** normalize a provider response into a typed message/tool-call representation. Reject malformed, oversized, or unknown fields.
2. **Resolve:** resolve the requested tool against the live capability catalog. Unknown or unavailable tools fail closed.
3. **Validate:** validate the argument schema, size, path roots, target identity, and platform availability. Treat all model and external content as untrusted data.
4. **Classify:** derive risk from the central policy table and the specific action, never from plugin-supplied claims.
5. **Authorize:** execute observe/routine operations under their documented rules; request explicit human approval for guarded/sensor operations. Approval binds to an immutable snapshot of the exact tool and arguments, expires, and cannot be forged by the model.
6. **Execute:** call a bounded adapter with a timeout, cancellation contract, concurrency policy, and least privilege.
7. **Verify:** inspect the resulting state where possible. Return one of `done`, `unverified`, `failed`, `started`, or `ask`; never infer success from a request being accepted.
8. **Record:** emit a redacted audit event with correlation ID, tool, risk tier, outcome, duration, and evidence reference. Do not log secrets, raw prompts, message bodies, or file contents by default.
9. **Respond:** translate the verified outcome into the user's language. Do not convert uncertainty or a refusal into success.

The current `core.policy`, `core.custom_gate`, `core.confirm`, `core.outcome`, `core.action_audit`, and controlled custom-tool registry implement parts of this path. The architecture fitness tests protect the most important dependency directions while the gateway is consolidated.

## 5. Dependency rules

Dependencies point inward. Adapters may depend on contracts and shared primitives; the safety kernel must not depend on planners or adapters.

| From | May depend on | Must not depend on |
|---|---|---|
| `providers/` | standard library, provider contracts, small transport/formatting primitives | `main`, `ui`, `actions`, `plugins`, `custom_jarvis`, `memory` |
| Safety kernel | standard library and low-level safety primitives | `providers`, `actions`, `plugins`, `custom_jarvis`, UI or model runtime |
| `custom_jarvis/` | domain contracts, policy interfaces, persistence interfaces | Qt widgets or direct privileged OS calls bypassing the gateway |
| `actions/` and `plugins/` | capability contracts and narrow core adapters | provider internals, planner internals, direct confirmation bypasses |
| `ui.py` | application-facing interfaces and presentation models | provider SDKs, raw persistence formats, tool implementation details |

Provider-adapter, safety-kernel, and provider-contract boundaries are enforced now by `tests/test_architecture_boundaries.py`. The co-located engine pipeline has a narrower guard against UI/capability dependencies; its configuration dependency on `memory.config_manager` remains explicit migration debt. The remaining rows are migration targets and must be introduced with tests before broad refactors.

## 6. Contracts to standardize

### Capability descriptor

Converge existing tool declarations on a versioned descriptor with:

- stable name and version;
- JSON-compatible input schema and bounded output contract;
- risk classification reference (policy-owned);
- required platform/dependencies and availability reason;
- timeout, cancellation, concurrency and idempotency semantics;
- approval scope and whether the operation can be undone;
- evidence strategy and data-sensitivity classification.

A capability cannot lower its own risk, manufacture an approval, or claim verification without evidence. A missing descriptor field is a validation failure, not an implicit permission.

### Execution context

Pass an explicit immutable context rather than ambient globals: correlation ID, user-selected workspace, platform, cancellation token, approved argument digest, and redacted logger. Secrets are provided only to the adapter that needs them and are never copied into prompts or audit records.

### Outcome and evidence

Use a typed internal outcome. Preserve the current user-facing status vocabulary, but keep machine fields separate: status, operation ID, reason code, evidence references, start/end times, and retryability. Evidence references point to bounded metadata, not copied private content.

### State

Separate these stores and their retention rules:

- **Configuration:** provider choice and non-secret settings; secrets in OS credential storage where supported, otherwise a restricted local secret file.
- **User memory:** only explicitly approved facts, with inspect/edit/delete and source attribution.
- **Agent operational state:** bounded counters, lessons, checkpoints, and repair state; never silently treated as user memory.
- **Session state:** ephemeral conversation and pending approvals; expires on session termination.
- **Artifacts:** workspace-scoped files created by actions, with provenance and undo metadata where possible.

Every persistent schema has a version, migration test, size/retention limit, and atomic-write strategy. A failed read must never be interpreted as an empty store and then overwrite the old data.

## 7. Trust boundaries and threat model

| Boundary | Threat | Required control |
|---|---|---|
| Model ↔ application | prompt injection, malformed tool calls, fabricated approval | schema validation, untrusted-content framing, central policy, frozen approval arguments |
| Application ↔ OS | path traversal, wrong window, accidental destructive action | workspace/target validation, least privilege, explicit approval, undo/evidence |
| Application ↔ provider | credential leakage, runaway cost, unbounded retries | secret isolation, budgets, timeouts, bounded retries, redacted telemetry |
| Application ↔ native sidecar | protocol abuse, inherited secrets, hung process | versioned bounded IPC, allowlisted environment, timeouts, lifecycle supervision |
| Agent ↔ persistent state | corruption, unbounded growth, consent violations | schema migration, atomic writes, retention caps, approval gates |
| Self-change ↔ source tree | unsafe mutation, bypassed tests, loss of owner work | isolated worktree/scratch copy, protected-file rules, full verification, explicit confirmation, reversible apply |

Security controls must be enforced in code at the boundary. Prompt wording and documentation are supplementary, never the only control.

## 8. Reliability and performance

- No blocking network, filesystem, browser, model, or native call on the Qt UI thread.
- Every background task has an owner, cancellation path, timeout/termination rule, and observable terminal state.
- Use bounded queues and backpressure for audio, events, and tool results. Drop or coalesce stale telemetry; never silently drop approvals or execution outcomes.
- Retry only operations known to be safe/idempotent. Do not blindly retry sends, payments, writes, or other externally visible effects.
- Apply per-provider request/token/cost budgets and bounded circuit breakers. Fail over only when the operation can safely be replayed.
- Start optional subsystems lazily. A missing microphone must not disable text; a missing accessibility package must not disable the rest of the application.
- Keep UI, provider, and capability health separate. A successful import is not proof that a device or desktop operation works.

## 9. Native code policy

Python remains the product/application layer. Rust or another native helper is justified only for a measured need: real-time audio, OS integration, process supervision, or a bounded primitive unavailable in a reliable Python API.

A native component is **not production-integrated** until all are true:
1. built and tested on every claimed OS;
2. started and supervised by the actual application lifecycle;
3. IPC schema/version, authentication, timeout and crash behavior tested;
4. least-privilege behavior and secret handling reviewed;
5. user-visible capability is acceptance-tested end to end.

Library modules, diagrams, or a successful standalone crate build do not count as runtime integration. The current Rust crate's operational scope is documented separately in `docs/specifications/AUTONOMOUS_EVOLUTION_SPEC.md`.

## 10. Migration roadmap

| Stage | Deliverable | Acceptance gate |
|---|---|---|
| 0 — Baseline | exact-head CI, generated map, capability matrix, known runtime/owner gaps | reproducible baseline; no stale claims |
| 1 — Architecture fitness | dependency-direction tests and one canonical architecture reference | tests fail when providers depend on app/tool/state layers or safety depends on planners/adapters |
| 2 — Capability gateway | normalized descriptor, registry facade, one dispatch path for inline/actions/plugins/bridges/custom tools | every model-originated tool call passes schema, policy, approval, execution and outcome tests |
| 3 — Execution contracts | immutable context, cancellation/timeouts, structured outcomes, redacted audit | deterministic tests for denial, approval, timeout, cancellation, retry and evidence |
| 4 — State boundaries | versioned stores, migration/retention/consent interfaces | corruption and migration tests; no destructive fallback |
| 5 — Platform adapters | isolated Linux/Windows/macOS adapters behind stable interfaces | exact platform proof plus owner-device acceptance where hardware is involved |
| 6 — Agent workflows | plans, delegation, checkpoint/recovery, verifier and bounded repair loop | multi-step acceptance tests with injected failures and no bypass |
| 7 — Native supervision | wire only measured native capabilities into real lifecycle | process/IPC/crash/upgrade tests and end-to-end evidence |

Do not skip stages by adding more modules. The highest-value architectural improvement is fewer, stronger contracts—not a larger folder tree.

## 11. Definition of done for architectural changes

- One owner for each invariant and one authoritative implementation.
- Explicit input/output schemas and failure states.
- Unit, contract, security-boundary and platform tests at the narrowest useful level.
- No new bypass path around policy, confirmation, workspace confinement or evidence.
- Docs and generated maps match actual runtime behavior.
- Exact-head fast and full CI green; platform-specific claims remain scoped to the platforms actually tested.
- No merge to `main` without the repository's review and owner-authorization rules.
