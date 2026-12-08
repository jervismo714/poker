# AGENTS.md

Poker AI monorepo (CFR bots and tools). Each top-level folder is an independent project; read the nearest `AGENTS.md` before editing.

## Toolchain
- Python 3.10+, clean typed code, small functions, no tutorial-style narration.
- Node (built-in `node --test`) for `poker-advisor/`. No Git LFS.
- Cloud sandboxes cannot reach slumbot.com; Slumbot runs happen on Jervis's Mac.

## Tests
- Advisor: `node --test tests/*.test.js` (from `poker-advisor/`).
- Python modules: `python -m pytest` from the module folder (`pip install -e ".[dev]"` first).
- Re-run only failing tests while fixing; run the full suite once before handing off.

## Git
- Branches: `fix/...`, `feat/...`, `chore/...`. Work through PRs against `main`; never force-push.
- Every PR body starts with the attribution lines the session requires; keep them when editing.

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
| Tester | Sonnet 5.5 |
| Reviewer | Opus 5.5 |

Per-task handoffs: copy `docs/HANDOFF.template.md`; never edit the template.

## Precedence
1. The current task's explicit instruction wins.
2. A role file beats a scope file on behaviour.
3. A scope `AGENTS.md` beats this file on conventions.
4. This file wins on safety and secrets.

Keep task state and decisions out of instruction files; pass them in the handoff.
