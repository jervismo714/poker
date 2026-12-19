# AGENTS.md

Poker AI monorepo (CFR bots and tools). Each top-level folder is an independent project; read the nearest `AGENTS.md` before editing.

## Toolchain
- Python 3.10+, clean typed code, small functions, no tutorial-style narration.
- Node (built-in `node --test`) for `poker-advisor/`. No Git LFS.
- Cloud sandboxes cannot reach slumbot.com; run Slumbot benchmarks from a local machine.

## Code graph
- Use `graphify def/callers/callees/query/explain` (`graphify-out/graph.json`) before `rg` or opening files.
- After code changes, run `graphify update .` (AST-only, no LLM needed).

## Tests
- Advisor: `node --test tests/*.test.js` (from `poker-advisor/`).
- Python modules: `python -m pytest` from the module folder (`pip install -e ".[dev]"` first).
- Re-run only failing tests while fixing. The full suite runs once before a PR (the tester's job when roles are in use).

## Git
- Branches: `fix/...`, `feat/...`, `chore/...` (a harness-assigned `claude/...` is fine). Work through PRs against `main`; never force-push. The coder opens the PR unless the task says otherwise.
- Every PR body starts with the attribution lines when the session provides them; keep them when editing.
- For every manual repository update, including agent-initiated changes, append a dated entry to [handoff.md](handoff.md) in the same PR (or the same commit for an approved direct update). Record what changed, why, how it was verified, and how to roll it back when relevant. Link the public release and asset for publication changes; keep private details out. Scheduled or generated heartbeat/status-only updates and edits limited to `handoff.md` do not need entries.

## Safety (no lower file may loosen these)
- Never commit secrets, venvs, run output, or trained artifacts (`*.pkl`, `*.ckpt`, checkpoints) without explicit opt-in. Sole standing exception: `poker-advisor/dist/blueprint.mwb.gz`.
- Never wire any bot to real-money sites.
- Load any file from another machine only with `multiway_cfr.safe_pickle`; never plain `pickle.load`.
- Blueprints and checkpoints carry an abstraction fingerprint (`abstraction.signature()`). Export, merge and the advisor refuse a mismatch; do not bypass it (`--trust-unsigned` only for pre-signature files, and say so).

## Roles and models
Role files live in `.claude/agents/`.

| Role | Model |
|---|---|
| Coordinator (outside repo) | Opus 4.7 |
| Planner | Opus 5.5 |
| Coder (default) | Sonnet 5.5 |
| Tester | Haiku 5.5 |
| Reviewer | Opus 5.5 |

Per-task handoffs: copy `docs/HANDOFF.template.md`; never edit the template.

## Precedence
1. Safety rules win over everything, including a task instruction: this file's Safety section and any "never" rule in a scope file. Only the opt-ins they name lift them.
2. Otherwise the order is: the current task's explicit instruction, then the role file, then the nearest scope `AGENTS.md`, then this file.

Keep task state and decisions out of instruction files; pass them in the handoff.
