# Contributing

Thanks for wanting to help. This page is for people; agents should also read
`AGENTS.md`, `WORKING-PHILOSOPHY.md` and `docs/AGENT_MAINTENANCE.md`.

## Run it

- Windows: `run.bat` (or `run.ps1`).
- Linux: see `docs/INSTALL.md` for the launcher and system packages.
- Python 3.11 to 3.13 is supported.

## Test it

```text
python scripts/fast_verify.py   # fast offline gate
python scripts/verify.py       # full suite and instruments
```

A fast pass is not a full pass. Say which one you ran.

## Before you open a pull request

- One short-lived branch per change, opened from current `main`.
- Keep the change small and focused; one idea per pull request.
- Add or update a test with the change.
- Fill in the pull request template: what changed, how you proved it, and how
  to roll it back.
- Required checks must be green on a head that includes current `main`.
  A green run on an old base does not count.

## Style and rules

- Python is checked with `ruff` through the repository's lint ratchet. Do not
  weaken or delete a test, check or gate to make a run pass.
- Do not commit secrets, keys, tokens, local state, logs or build output.
  Settings and keys live in `config/api_keys.json`, which is git-ignored.
- Dependency changes go through the existing policy (ranges with ceilings in
  `requirements.txt`); read `DECISIONS.md` before changing one.
- Workflow actions are pinned to a full commit SHA.

## License

Ultron is distributed under CC BY-NC 4.0 and includes work derived from
FatihMakes/Mark-LVI. By contributing you agree your contribution is licensed
under the same terms, with attribution kept. Commercial use is not permitted.
See `LICENSE` and `DECISIONS.md`.

## Security

Do not report security issues in a public issue. See `SECURITY.md`.
