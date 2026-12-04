# ULTRON capability matrix — Breadth-First JARVIS Construction

**Audit baseline:** `main` at `eef0ab82cc6d5d0a519e0cfdbaeceb6c4b26465b`
**Audit date:** 2026-12-04
**Purpose:** establish what exists before implementing the remaining JARVIS surface. This is an inventory, not a claim that every listed capability works on the owner's machine.

## Status rules

- **Present:** source code or a named subsystem exists in the audited tree.
- **Integrated:** a route from the main application/tool system is documented or covered by an integration test.
- **Hosted-proven:** the exact commit passed the relevant hosted test/proof gate.
- **Owner-proven:** the real capability was exercised on the owner's machine with the required hardware, OS, account, or credentials.
- **Gap:** no implementation was found in the audited tree, or the documented design explicitly says it is unbuilt.
- **Unknown:** evidence is not current or not strong enough to assign a stronger status.
A source file is not proof of a working feature. A unit test is not proof of end-to-end behaviour. Hosted CI cannot prove local sensors, interactive desktop control, live provider credentials, or the owner's display/audio stack.

## Repository inventory

At the audited baseline, the recursive Git tree contains 598 paths: 33 action modules, 100 core paths, 38 custom-JARVIS paths, 18 plugin paths, 13 provider paths, 3 memory paths, 36 native paths, 39 scripts, 140 test paths, and 70 documentation paths. The repository already has a broad implementation. The remaining work is primarily integration proof, missing OS interfaces, owner-machine proof, and targeted reliability—not a blank-slate rewrite.

## End-to-end product claims

`scripts/proof_gate.py` defines 37 product claims. This is the authoritative end-to-end claim inventory. The latest full hosted proof run for PR #79 is on inspected head `a89460cf8991b1d60e99bb29c1b65b3a758665ab`, run [47296252660](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/actions/runs/47296252660): Linux 25 PROVEN / 12 PARTIAL; Windows 28 PROVEN / 9 PARTIAL. Combined, 53 of 74 OS-specific claims are PROVEN (71.6%). Linux `budgets` is now PROVEN because lazy audio initialization is included in PR #79. Windows `budgets` remains PARTIAL on this head; PR #87 separately proves it using current RSS, not peak RSS. These are hosted results, not owner-machine or live-provider proof. PR #78 remains open and unmerged; its code is not part of this `main` audit.

| Area | Proof-gate claims | Existing implementation surfaces | Audit status |
|---|---|---|---|
| Safety and permission | `policy_grants`, `consent`, `focus_safe`, `memory_approval` | `core/policy.py`, `core/custom_gate.py`, `core/confirm.py`, `core/memory_consent.py`, `custom_jarvis/evidence.py` | Present; retain as mandatory invariant; fresh end-to-end result unknown |
| Voice and model | `voice_in`, `voice_out`, `brain`, `provider_switch` | `providers/`, `core/stt.py`, `core/tts.py`, `core/llm_client.py`, `core/routing.py`, `custom_jarvis/brain.py` | Present; live provider/audio proof owner-dependent |
| Computer perception and control | `acts`, `sees_screen`, `sees_camera`, `ui`, `focus_safe` | `actions/computer_control.py`, `actions/ui_control.py`, `actions/screen_processor.py`, `core/ui_tree.py`, `core/ui_action.py`, `core/ui_windows.py`, `core/ui_ladder.py`, `custom_jarvis/vision.py` | Present; display, camera, Windows UI and interaction proof remain machine-dependent |
| Browser and web | `browser` | `actions/browser_control.py`, `actions/web_read.py`, `actions/web_search.py`, `core/ui_browser.py`, `core/webapi.py` | Present; verify real browser path and owner environment |
| Memory and context | `memory_approval` | `memory/memory_manager.py`, `memory/config_manager.py`, `core/conversation_context.py`, `custom_jarvis/knowledge.py` | Present; persistence, consent and retrieval quality need separate checks |
| Reasoning and planning | `brain`, `decisions`, `metacognition` | `custom_jarvis/brain.py`, `custom_jarvis/planner.py`, `custom_jarvis/runtime.py`, `custom_jarvis/metacog.py`, `core/mental/` | Present; measure task completion, not just planner output |
| Skills and extension | `tool_catalog`, `plugins`, `tool_tabs`, `self_extension`, `self_modify` | `core/tool_catalog.py`, `core/plugin_loader.py`, `plugins/`, `custom_jarvis/skills.py`, `custom_jarvis/skillpacks.py`, `actions/self_change.py`, `core/self_change.py` | Present; write-capable extension remains approval-gated |
| Reliability and self-repair | `crash_record`, `triggers`, `procwatch`, `sidecar` | `core/crash.py`, `core/process_watch.py`, `core/background_tasks.py`, `custom_jarvis/self_healing.py`, `custom_jarvis/failure_memory.py`, `native/ultron-core/` | Present; sidecar is optional; owner lifecycle proof still needed |
| Productivity and communication | `reminders`, `digest`, `whatsapp` | `actions/reminder.py`, `custom_jarvis/schedule.py`, `actions/send_message.py`, `plugins/_whatsapp_core.py` | Present; external messaging requires live account and read-back proof |
| Identity and learning | `persona`, `philosophy`, `curriculum`, `mental` | `core/identity.py`, `core/philosophy.py`, `actions/philosophy.py`, `actions/curriculum.py`, `core/mental/`, `curriculum/` | Present; verify syllabus provenance and in-session execution |
| GitHub and delivery | `github`, `shipping`, `self_update` | `core/github.py`, `plugins/github_tool.py`, `actions/github_repo_scout.py`, `custom_jarvis/ship.py`, `custom_jarvis/selfupdate.py` | Present; permissions, secrets and rollback remain gated |
| Performance and interface | `budgets`, `console` | `core/cost_accounting.py`, `core/usage_accounting.py`, `core/paths.py`, UI/launcher modules | Present; fresh performance measurements required |

## Current partial proof claims — PR #79 hosted snapshot

The proof gate marks these claims PARTIAL on the hosted environments. This is an evidence status, not proof that every listed capability is absent or broken. The gate's reason categories are environment-dependent.

| Claim | Linux evidence gap | Windows evidence gap |
|---|---|---|
| `voice_in` | PortAudio cannot connect to PulseAudio in the hosted runner | No microphone device is exposed |
| `voice_out` | PortAudio cannot connect to PulseAudio in the hosted runner | No speaker/output device is exposed |
| `brain` | Fake provider and completion pass; answer quality is skipped because a fake server cannot judge it; rerun with `--live` | Same: real-model quality requires `--live` |
| `acts` | Registry, confinement, credential refusal, disk effect and callable tool pass; real model tool-selection behavior is skipped; rerun with `--live` | Same: real model tool-selection behavior requires `--live` |
| `sees_camera` | Hosted runner lacks OpenCV (`cv2`); camera capture is skipped | Hosted runner lacks OpenCV (`cv2`); camera capture is skipped |
| `browser` | Main suite omits Playwright; separate PR #85 headless Chromium job passed and explicitly reported PROVEN | Main suite omits Playwright; no Windows browser engine proof in the standard job |
| `provider_switch` | Registry/config pass; voice command verification is skipped | Registry/config pass; voice command verification is skipped |
| `budgets` | PROVEN on PR #79: lazy audio import allows startup and peak-RSS measurement in the hosted Linux runner | PARTIAL on PR #79 because `resource` is unavailable; PR #87 separately adds a psutil current-RSS fallback and proves Windows `budgets` (run [47273421686](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/actions/runs/47273421686)); current RSS is not peak RSS |
| `ui` | Render and scale control pass; legibility needs a human check at the owner's DPI | Render and scale control pass; legibility needs a human check at the owner's DPI |
| `sees_screen` | Hosted runner has no interactive display; PR #81 adds Linux AT-SPI support, but owner Wayland/GTK proof remains required | Accessibility tree and screen capture pass |
| `focus_safe` | Foreground-window proof is Windows-specific and skipped | Tree and no-focus-theft proof pass |
| `console` | Hidden-subprocess proof is Windows-specific and skipped | Hidden subprocess runs without a console window |
| `whatsapp` | Driver and safe-send checks pass; a real WhatsApp window needs Windows UI Automation | Driver, safe-send and real-window checks pass |

Linux proof gate reason summary: Windows 4, audio/display 3, keys 3, packages 2, owner voice 1. Windows summary: keys 3, packages 3, unclassified 2, owner voice 1. These categories describe why hosted evidence is incomplete; they do not automatically identify a code defect.

**Priority:** follow-up work covers lazy audio initialization (#83, now ported into the PR #79 prototype candidate), Linux AT-SPI (#81), isolated Chromium proof (#85), and Windows memory measurement (#87). None of these changes is on the audited `main` baseline until integrated. Hosted camera capture still skips because OpenCV is absent from the lean CI environment and no physical camera is exposed; the full application requirements declare `opencv-python`, but only an owner-machine capture can prove the real sensor path. Owner-machine proof remains necessary for microphone, speaker, camera, real-model quality/tool selection, Wayland accessibility, and UI legibility.

## Existing subsystems outside the proof-gate claims

These modules broaden ULTRON beyond the 37 top-level claims. Each still needs a user-facing acceptance test before being called complete.

| Capability family | Existing surfaces | What must be proved |
|---|---|---|
| File intake and document work | `actions/file_controller.py`, `actions/file_processor.py` | Read, summarize, transform, save and undo on real user-selected files; enforce workspace boundaries |
| Developer assistance | `actions/code_helper.py`, `actions/dev_agent.py`, `core/code_checks.py` | Inspect a repo, make a bounded change, run independent checks, report exact diff and result |
| System awareness | `actions/system_monitor.py`, `actions/situation_report.py`, `core/situation.py`, `core/process_watch.py` | Accurate process/device state without collecting sensitive command lines or window titles |
| App and desktop operations | `actions/open_app.py`, `actions/desktop.py`, `actions/computer_settings.py`, `core/app_resolver.py` | Launch/control on supported OSes, avoid duplicate launches, confirm resulting state |
| Media and entertainment | `actions/video_player.py`, `actions/youtube_video.py`, `actions/game_updater.py` | Correct target selection, playback/update result, no false success |
| Research and external sources | `actions/web_search.py`, `actions/web_read.py`, `actions/flight_finder.py`, `actions/weather_report.py`, `plugins/tech_platforms.py` | Source freshness, citation, graceful failure and explicit network boundaries |
| Health and personal knowledge | `actions/health_center.py`, `custom_jarvis/health_center.py`, `actions/philosophy.py` | User-controlled data access and clear limits; no sensitive data in telemetry |
| Meta-learning and improvement | `custom_jarvis/metacog.py`, `custom_jarvis/metacog_tools.py`, `custom_jarvis/knowledge.py`, `custom_jarvis/skills.py` | Evidence-backed improvement; no autonomous permission expansion or unsafe code execution |

## Explicit gaps and candidates already documented

The existing `docs/CAPABILITIES.md` is a candidate menu, not a commitment. It identifies these gaps or deferred integrations:

| Candidate | Current documented state | BFJC treatment |
|---|---|---|
| Native Linux UI accessibility (AT-SPI2) | No adapter in audited `main`; native UI selection only has Windows UI Automation and injected browser DOM | High-value gap for Omarchy; implementation tracked in draft PR #81 and issue #80; hosted and owner-machine proof required |
| Windows UI Automation event subscriptions | Not listed as built; would reduce polling and support wait-for-state workflows | High-value candidate after lifecycle/unsubscribe design and Windows integration test |
| Windows power/session events | Not listed as built | High-value candidate; privacy-positive lock/unlock awareness |
| Windows Media Session (SMTC) | Not listed as built; media control currently has weaker key-based paths | Candidate after confirming Windows-only scope and media session ownership |
| WMI/CIM hardware telemetry | Not listed as built | Candidate for precise machine diagnostics; run off UI thread |
| Windows Search index | Not listed as built | Candidate, but broad document indexing requires narrow user intent and privacy controls |
| Clipboard change events | Not listed as built | Defer until explicit opt-in and narrow capture policy exist |
| DPAPI secret encryption | Proposed; current key storage is through `memory/config_manager.py` | Security hardening candidate; requires reversible migration and backup |
| Job Objects + AppContainer sandbox | Agreed design, documented as unbuilt | Important isolation gap; design and compatibility work required |
| Windows.Media.Ocr | Deferred due MSIX package-identity prerequisite | Do not implement a wrapper until packaging identity is solved |
| Persistent Task Scheduler integration | Not listed as built; existing reminders have their own scheduler | Defer until duplicate-fire and ownership semantics are resolved |
| Native print/PDF | Not listed as built | Lower priority; use existing OS print path only when acceptance test is defined |
This list is not exhaustive. It is the gap set explicitly identified in the current capability document. Do not infer that an unlisted capability is absent without checking the tree and its proof path.

## Verification inventory

- Product-level claims: `scripts/proof_gate.py` (37 claims).
- Full regression: `python scripts/verify.py`.
- Machine-specific instruments: `python scripts/verify_all.py`.
- Proof report: `python scripts/proof_gate.py`.
- Stress suite: `scripts/stress_custom.py` and verifier integration.
- Seeded mutation checks: `scripts/check_mutations.py`.
- Capability-specific test files exist under `tests/`; the generated `docs/MAP.md` maps modules to tests.
**Important limitation:** this audit was performed against remote GitHub source and repository metadata. No local checkout was mounted in this session. No test command was executed here. The PR #76 proof counts above are cited as historical recorded evidence only.

## Breadth-first implementation order

1. **Connect and verify existing features.** For each proof claim, trace user request → model/tool declaration → policy → action → observable result → audit/evidence → response. Fix broken routes before adding duplicate modules.
2. **Close cheap, high-leverage OS gaps.** Prioritize UI Automation events, power/session events, and WMI/CIM after platform and lifecycle tests are specified.
3. **Close high-risk foundation gaps.** Design the Job Object/AppContainer sandbox and DPAPI migration without bypassing existing safety controls.
4. **Add remaining user-facing capability families.** Define one acceptance test per family and implement the smallest useful end-to-end slice.
5. **Run the complete proof matrix.** Every row must have source, integration path, tests, hosted result, and owner-machine result where applicable.
6. **Only then harden broadly.** Reliability, edge cases, performance, UX and deeper autonomy follow the functional baseline.

## Definition of functional baseline complete

A capability counts as complete only when all applicable conditions are met:
- It is reachable from the main JARVIS conversation, not merely importable.
- It uses the existing policy/confirmation/undo/evidence path for its risk level.
- It produces an observable result and verifies that result independently.
- Its test can fail when the promised behaviour is broken.
- Hosted checks pass on the exact candidate commit.
- Hardware, OS, account, provider and credential checks are marked owner-proven only after real-device execution.
- Missing, partial, skipped and blocked results remain explicit; no rounding up.

## Follow-up PR evidence — 2026-12-04

These results are from feature branches, not from the audited `main` tree. Do not promote them to the main capability status until the corresponding PR is reviewed and merged.

| PR | Change | Hosted evidence | Remaining proof boundary |
|---|---|---|---|
| [#79 — ULTRON desktop prototype v0](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/pull/79) | Integrates the Linux launcher, lazy audio, AT-SPI sidecar, capability matrix and JARVIS plan preview/execution | Inspected head `a89460cf8991b1d60e99bb29c1b65b3a758665ab`: fast, Reviewdog and full Linux/Windows checks passed; 53/74 OS-specific claims PROVEN | PR #88 contains subsequent review fixes and still needs fresh CI; owner Omarchy/Wayland, audio, camera and end-to-end proof remain |
| [#88 — prototype review hardening](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/pull/88) | Fixes AT-SPI ref resolution, password metadata, bounded sidecar I/O, worker cleanup, audio-task isolation, checkpoint workspace persistence and related tests | Latest inspected PR #88 head `7fea8487a324f222e94b30a8e1a0586d03d063aa`; no Actions run attached to the follow-up | CI and independent review pending; the `run.sh` policy conflict needs an owner decision |
| [#81 — Linux AT-SPI adapter](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/pull/81) | Adds native Linux accessibility-tree support | Full Linux/Windows CI and Reviewdog passed | Owner Omarchy/Wayland session and accessible GTK application still required |
| [#83 — lazy audio imports](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/pull/83) | Prevents headless PortAudio initialization during application import | Full Linux/Windows CI and Reviewdog passed; the change is ported into PR #79's prototype candidate | Real microphone capture, speaker output and device-loss recovery remain owner-hardware checks |
| [#85 — isolated Chromium proof](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/pull/85) | Adds separate Linux and Windows Playwright/Chromium proof jobs | Original Linux browser job passed and explicitly reported PROVEN; Windows companion job and workflow-contract test were added on head `15efba582863b0fc7d871c58584d201a01642df6`, but still need CI | Visible desktop browser behavior and owner profile integration are not covered |
| [#87 — Windows memory metric](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/pull/87) | Adds portable RSS measurement and honest peak/current labeling | Fast checks, generated map, Reviewdog and full Linux/Windows CI passed on head `b7dfb5688ad50a11e2e23fb108c3a9cc6f555203` (run [47273421686](https://github.com/tanushgargjanuary-bot/ULTRON---AGI-like-JARVIS/actions/runs/47273421686)); 3,166 tests per OS. Linux: 24 PROVEN / 13 PARTIAL. Windows: 29 PROVEN / 8 PARTIAL, with `budgets` PROVEN using current RSS. | No owner-machine memory profile was run; Windows measurement is current RSS, not peak |
