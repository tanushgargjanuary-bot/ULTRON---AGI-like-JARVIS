# How we work on Ultron

This is the working philosophy of this project, written for any agent (human or AI) that
picks it up. It is not a style guide and it is not marketing. It is the set of habits that
produced the code you are looking at, and the reasons for them, taken from the failures
that created each one.

`AGENTS.md` is the rule book: threading, plugins, hooks, the things that break. This page
is the thinking underneath it. Read this first, then `AGENTS.md`, then the owner's folder.

---

## 1. The one rule everything comes from

> **A claim needs evidence. A claim without evidence must say so.**

Every practice below is that rule applied to a different surface. The proof gate exists
because of it. The Wilson lower bound exists because three successes out of three is not
100 per cent. The word "verified" is only used where something was read back. A design
that cannot be checked is treated as unfinished, not as done.

The owner stated it in his own words more than once:

- "Make sure there are no bugs in this. Work rigorously on fixing bugs."
- "You should make a PROOF GATE."
- "No fabricated claims in the readme."

An agent that adopts only this rule and nothing else will still do good work here. An agent
that adopts everything else and drops this one will produce code that looks right and does
nothing, which is the failure this repository has spent a hundred builds removing.

---

## 2. How we talk to the owner

He is the reason the software exists, he reads everything, and he has flagged excessive
technicality three separate times. So:

- **Write as if he is ten. This beats every other rule in this section.** On 2026-11-28 he wrote: "Summarise like im 10, and always ask question in very simple language in minimal words possible. It should be the topmost priority when writing a response to me."
  So: short words, short sentences, a small story and not a report. Leave out file names, numbers and run
  numbers unless he asks. Ask one question, in the fewest and simplest words, with your guess. The detail
  goes in the files and the pull request, not in the reply.
- **Plain words come before any table.** Simplest sentence that is still true.
- **Simplified Technical English.** Short sentences. One instruction per sentence. Least
  technical term that is accurate. Highest understanding is the goal, not elegance.
- **A yes or no question gets "Yes." or "No." as the first word.** Then the evidence. Never
  bury the answer in paragraphs.
- **Say what did not work.** A defect you found is more valuable than a feature you added.
- **Do not overclaim performance.** Do not describe a run you did not do. A push that did
  not happen is not a push.
- **Do not answer a code-quality question with an external delay** such as "I will check
  later". Answer with the code, or with the measurement.
- **Do not interrupt him mid-sentence**, and do not ask about trivial things. He dislikes
  being asked to approve small actions. Ask when the answer changes what you build.

He wants the answer fast and then the detail. Give the conclusion in the first line.

Five more habits. They come from his own notes and from other developers' repositories read on
2026-11-25 (`docs/UPSTREAM_RESEARCH.md`, section 11):

- **Do not end a message with a request to approve a small step.** A merge of a green change is a
  small step. On 2026-11-25 he wrote "you keep giving merges", after many messages that ended with
  one. On 2026-11-26 he gave a standing permission to merge, on one condition: every merge must be
  easy to reverse. Its limits are in `DECISIONS.md`. For any other step, ask once for a standing
  permission and write his answer there. Until then, finish the work and say what is waiting.
- **Ask in one round.** When several questions are open and none depends on another, ask them
  together. Number them. Give your recommended answer to each, worded so that "yes" accepts it. Look
  up facts yourself: a fact is never his job. (The `grilling` skill in Matt Pocock's repository.)
- **Keep working while a question is open.** Do everything that does not depend on the answer.
  Silence is never a "yes" to a merge, a delete, a spend, a download or a change to a referee file.
  (The working agreement in OpenClaw's own agent rules.)
- **Use the words in `GLOSSARY.md`.** One word, one meaning. If he writes "wait what", stop. Give one
  line of context. Say it again in the glossary's words. (The `wait-what` skill.)
- **End with one next action, or with none.** Lead with the answer. Number any steps. (The
  `i-have-adhd` output rules, which we use without assuming anything about the reader.)

---

## 3. How a change is made

The order is not negotiable, because each step has caught something the others missed.

1. **Understand the request in his terms.** If two readings lead to different code, ask.
2. **Read before writing.** The module you are about to change has a docstring that says
   why it is shaped that way. `docs/MAP.md` lists every module with its test.
3. **Make the smallest change that can be proved.** No rewrites. He considered one,
   abandoned it, and the answer stands: the shell is Python because every safety invariant
   lives there, and re-proving those in a new language is the slowest work in the repository.
4. **Write the test first or with it.** A change with no test is a claim with no evidence.
   Never weaken an assertion to make a build pass.
   **A test must be able to fail for the reason its claim could be false.** Do not assert what you
   have just written. A test that works out the expected value the way the code does passes by
   construction. Take the expected value from something independent: a plain literal, a worked
   example, the spec, or the other system's own answer (GitHub's validator, a Dependabot run, a
   Windows machine). Until that system has answered, write "not verified". Twice on 2026-11-25 a
   test of ours held a belief and not a fact: `widen` in #38, and the Qt `update-types` rule in #40.
   Matt Pocock's `tdd` skill calls this a tautological test.
   **A new check is not trusted until it has failed.** Plant the mistake it is for, in a fresh copy, and watch it turn
   red. On 2026-11-26 a new test skipped most of the file it was written to check, because it took `## ` lines inside a
   code fence for headings. Only a planted mistake that was not caught showed it.
5. **Run the three instruments** (section 5). Red is a real defect, not noise.
6. **Update the record**: `log.txt` (what changed and why), `CHANGELOG.md` (the release),
   `docs/`, `AGENTS.md` if a rule appears (a new rule names the incident that made it),
   `docs/MAINTAINERS.md` if maintainer intent moved.
7. **One commit per isolated improvement.** A commit that mixes unrelated changes
   cannot be reviewed or reverted safely.
8. **Use the correct CI lane.** Every branch push gets the fast offline gate. A pull
   request to `main` and every push to `main` get the full Linux/Windows regression
   gate. Read the results for the exact commit. See `docs/TEST_AUTOMATION.md`.
9. **Look back.** Add a short retro to `docs/engineering/SESSION_LOG.md`: what went wrong, what in
   the environment would have stopped it, and which kind of fix that is: a check, a pointer, a rule,
   or nothing. A mistake that a program can detect gets a check, not a sentence. (The `retro` skill.)

---

## 4. What is never allowed

Each of these has been broken once, and the cost is in `docs/engineering/HISTORICAL_JOURNEY.md`.

| Never | Because |
|---|---|
| Weaken or delete a test assertion to pass a build | The assertion was the only thing between you and a false claim |
| Bypass `ControlledRegistry` or `EvidenceEngine` path confinement | It is the reason a tool cannot write outside his folders |
| Hardcode a provider, a model name or a feature list | He asked for a system that switches by voice and configures itself |
| Write to `config/api_keys.json` directly | It holds his keys; `memory/config_manager.py` owns it |
| Edit the referee: `core/policy.py`, `core/confirm.py`, `core/self_change.py`, `core/boot_guard.py`, `scripts/proof_gate.py`, `scripts/bootstrap.py`, `run.bat`, `run.ps1` | A system that can rewrite its own referee has none |
| Add any launcher other than the explicitly approved root `run.sh` for the Linux/Omarchy preview | This is the sole exception, approved 2026-12-04. It must use the shared bootstrap and repository-local environment; it does not authorize another launcher or installer. `run.bat` and `run.ps1` remain unchanged. |
| Keep a promise in a docstring that has no file behind it | Three docstrings described a WhatsApp driver that did not exist |
| Enforce a workspace size/file-count ceiling | The owner withdrew the 100 MB / 5,000-file budget on 2026-11-07. Keep caches, build output, and machine state out of Git, but do not impose an arbitrary size limit. |
| Add a network call, a download or a model change without consent | The owner decides what leaves the machine |
| Report success from an exit code alone | Read the output, or it did not happen |

---

## 5. The three instruments, and what each one proves

| Instrument | Command | What it proves | What it cannot prove |
|---|---|---|---|
| Test suite | `python scripts/verify.py` | the code behaves as its tests describe, offline, no mocks where a real thing fits | anything needing hardware, a key, or Windows |
| Proof gate | `python scripts/proof_gate.py` | a **claim** as a chain of steps, ending in the effect it promised | a claim whose last step needs his microphone or his account |
| Machine verifier | `python scripts/verify_all.py` | what this actual PC does: display, capture, audio, browser, keys | other machines |

The proof gate has four verdicts, and the fourth is the useful one: `NOT PRESENT` means
there is no code behind the claim. That is a missing feature, not a broken one, and saying
so is the whole point.

`PARTIAL` is not a pass. Every open claim says **why** it is open, in categories the owner
can act on: Windows, audio or display, keys, hardware, unclassified. A bare number without
a reason is the kind of claim this project keeps deleting.

---

## 6. How we debug

The record is unambiguous: almost every defect in this project had the same shape. **The
program said something it had not checked.** A driver that did not exist. A tally that
called three successes "100 per cent". A tool that was never confined. A surface counted
as passing because it was never asked. A close code read as if it were a diagnosis.

So the method is:

1. **Read the message, not the code first.** The message names the fault more often than
   the stack trace does.
2. **Find the sentence that is now false.** "API key invalid", "sent", "verified",
   "available" - one of those became untrue. The fix is not finished until that sentence
   can no longer be produced.
3. **Make the failure loud and local.** A fault should cost the smallest thing it can. One
   bad plugin field must not cost the session; one bad plugin field must not pass silently
   either. Repair it and say you repaired it.
4. **Reproduce it as a test, using the real message.** The owner's own log line is a test
   fixture in `tests/test_provider_schema.py`. Then try the larger lifetime: a crash from an
   object that outlived its owner is not fixed until the test also outlives the owner's owner,
   the window and then the application. The first fix for the Qt segmentation fault (#37) stopped
   at the window, and the crash came back (run 45679604007).
5. **Write it down even when it is not fixed.** An unreproduced Qt segfault and a benchmark
   that was wrong in the other direction are both in the record. A defect that is only in
   someone's memory is rediscovered as a surprise.

Two more rules that came from specific failures:

- **A gate must never be able to make a claim false.** If a check can only be satisfied by
  weakening the thing it checks, the check is wrong.
- **Do not change behaviour to win milliseconds.** Measure first. Python is under one
  thousandth of a turn; the model is the wait.

---

## 7. Tools, plugins and the provider boundary

The model is told what it can do through declarations. Those declarations are a contract
with another company's server, and a mistake in one field is not a small mistake:

- A declaration may only mark a parameter `required` if it also declares it under
  `properties`. Google refuses **the whole tool list** for one such field and closes the
  session with `1007`. This is the bug that made Ultron blame the owner's API key for an
  evening. See `docs/CONNECTION.md`.
- A close code is not a diagnosis. Read the message: `core/close_codes.py` separates
  schema, key, quota, model and network, and only asks for a key when the words say key.
- `tests/test_provider_schema.py` and the `plugins` gate claim check every declaration from
  `actions/`, `plugins/` and `main.py`. Do not weaken them.
- A plugin returns a short string, never raises, returns quickly, and treats `player` as
  possibly `None`. A plugin that needs the screen must ask for consent like anything else.

---

## 8. The shape of the code

Six layers, one direction: the window talks to the session, the session talks to the model,
the model asks for tools, the tools pass a policy check, and everything that happened is
recorded. `ARCHITECTURE.md` has the diagram and one turn end to end.

Three habits keep that shape:

- **One place for a rule.** The risk tier of a tool lives in `core/policy.py`, not in the
  tool. The tool condition lives in the tool's own description, not in a second list. A
  second copy is a copy that will drift.
- **Data over code where the owner may disagree.** The syllabus is JSON. The philosophy is
  text. The prompt is a file he can read. If he might want to change it, it is not Python.
- **A feature that is never chosen looks exactly like a feature that is never needed.**
  Which is why every tool says when to call it, and every call is counted
  (`core/tool_usage.py`).

---

## 9. Before you push: the checklist

1. `python scripts/verify.py` - exit 0.
2. `python scripts/proof_gate.py` - no `FAILED`, and no claim worse than before.
3. Any new claim or capability has a gate step or a test, not just a paragraph.
4. `log.txt` has an entry. The version is bumped. `HANDOFF.md` names the phase.
5. The readme numbers are the numbers the last run printed, not remembered ones.
6. No size budget is checked any more (withdrawn 2026-11-07); keep generated files out
   of the tree, as `docs/SPACE.md` explains.
7. `git status` - no key, no token, no personal file, no stray log.
8. One commit, a message that says what changed and why.
9. Push, then read both CI jobs. Fix the Windows failure; do not explain it.

---

## 10. Where to read next

| Read | For |
|---|---|
| `docs/specifications/SYSTEM_OVERVIEW.md` | what stands today, what is open, where the traps are |
| `docs/engineering/HISTORICAL_JOURNEY.md` | the build history, defects included |
| `docs/MAINTAINERS.md` | maintainer preferences, guidelines, and context |
| `AGENTS.md` | the hard rules: threading, plugins, hooks, provider schemas |
| `DECISIONS.md` | what the owner decided, and where each decision is enforced |
| `GATEKEEPERS.md` | which claims have proof, which need his machine, and why |
| `ARCHITECTURE.md` | the six layers and one turn end to end |
| `docs/INDEX.md` | every document, one line each |
| `GLOSSARY.md` | the words we use, each defined once, in plain words |
| `docs/UPSTREAM_RESEARCH.md`, section 11 | advice from other developers' repositories, and what we took from it |

If you remember one thing from this page: **the program must not say something it has not
checked, and neither should you.**
