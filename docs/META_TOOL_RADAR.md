# Meta-Tool Opportunity Radar

**Phase:** 2
**System name:** Recursive Leverage Engineering (RLE)
**Detector:** `meta_tool_opportunities`
**Builder:** `build_meta_tool`

## The idea

Recursive Leverage Engineering means: detect repeated manual work, compress a proven sequence into a reusable tool, then use the saved orchestration effort to find the next high-value repetition. The process compounds leverage without assuming every repeated action deserves automation.

The radar extends ULTRON's existing planner, local KnowledgeStore and skill-pack system. It does not create a parallel skill framework.

## How observations are collected

During execution, the planner records each actual tool invocation in order, including failed calls and retries. Preview-only plans and steps restored from checkpoints are not recorded. The service stores only registered tool names, each invocation's success flag and elapsed seconds. A contiguous sequence counts as successful only when every invocation in that sequence succeeded; failed sequences increment attempts but not successes.

For each plan, ULTRON stores unique contiguous sequences of 2-8 tool names. Repeated identical sequences within one plan count once. The store is local in `<state>/knowledge.sqlite3`, bounded to 500 patterns.

Stored fields:

- SHA-256 identity of the ordered tool-name sequence
- Ordered tool names
- Attempt count and successful occurrence count
- Total elapsed seconds for successful occurrences
- Last-seen timestamp

Only registered tool names are retained; unknown model-generated names are discarded. It does **not** store goals, user messages, tool arguments, file paths, tool outputs, file contents, prompts or credentials. Plan previews are not observed. Direct tool calls outside the planner are not mined.

## Candidate rules

A pattern is considered only when:

1. It contains 2-8 tools.
2. Every tool is in the existing read-only inspection allowlist.
3. It has at least 3 successful observations across at least 3 attempts.
4. Its observed success rate is at least 80%.
5. No built-in or installed skill already covers that contiguous sequence.

The radar reports a Wilson lower confidence bound so small samples are not presented as certainty. Its priority score combines successful repeats, sequence length, observed success rate and the Wilson lower bound. It is a ranking heuristic, **not** a measured ROI or a promise of time saved. Average execution seconds describe the tools' observed runtime, not human time saved.

## Build rules

`meta_tool_opportunities` is read-only. It returns candidates and, for buildable candidates, the exact proposed JSON skill pack.

`build_meta_tool`:

- Requires the candidate ID and the exact pack returned by the detector
- Recomputes the candidate from current local evidence
- Rejects stale, altered, duplicated or unbuildable packs
- Validates every step with the existing skill-pack validator
- Installs only a JSON recipe under `<state>/skills/`
- Requires the existing user approval gate; the full pack is included in the approval payload. The install is local-only and does not invoke GitHub auto-ship.

A generated pack contains only read-only tools with reviewed static argument templates. It cannot write files, create new low-level tools, invoke a shell, execute generated code or bypass existing path confinement. A tool with variable arguments is reported with a blocker; the radar never guesses those arguments.

## First-version limits

- No semantic clustering of differently named workflows.
- No argument learning; dynamic-argument sequences cannot be auto-built.
- No automatic source-code generation or self-modification.
- No candidate until enough repeated planner evidence exists.
- No direct-call sequence mining outside `AutonomousPlanner.execute`.
- Only read-only recipes are eligible. Write-capable automation needs a separately reviewed design and approval model.

## Use

1. Call `meta_tool_opportunities`.
2. Review the candidate's tool sequence, repeat count, success rate, confidence bound and proposed pack.
3. Call `build_meta_tool` with the exact candidate ID and proposed pack. The normal approval UI displays the full recipe.
4. Use `list_skills` and `preview_skill` to inspect the installed skill before running it.

An empty report is a valid result. It means the current evidence does not justify another meta-tool.
