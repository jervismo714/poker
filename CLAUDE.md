# poker monorepo

Four independent projects (each has its own README, and `holdem-cfr` has its own CLAUDE.md):

- `kuhn-cfr/` – Python. Vanilla CFR on Kuhn poker, exploitability, web demo in `web/`. Tests: `pytest`.
- `holdem-cfr/` – Python (`src/holdem_cfr`). MCCFR on Leduc and abstracted heads-up NLHE, best response, Slumbot client (`slumbot.py`, handles off-tree actions). `strategy.pkl` is gitignored (retrain). Tests: `pytest`.
- `poker-advisor/` – JS core (`src/core.js`) plus HTML template; `build.py` inlines to `dist/index.html`. Opponent ranges are assumptions (PROFILES/OPEN_PCT in core.js). Node tests in `tests/`.
- `multiway-cfr/` – Python (`src/multiway_cfr`). 3-6 player NLHE MCCFR (resumable parallel trainer, bots, `evaluate`), `cloud/run_training.sh` for any Linux VM. `*.pkl`/`*.ckpt` gitignored. Tests: `pytest`.

Conventions: Python preferred, clean non-tutorial code, keep large trained artifacts out of git. Never commit secrets.
