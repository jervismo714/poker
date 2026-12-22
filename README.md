# poker

A study project on poker AI and decision tools: counterfactual regret minimization (CFR) from a toy game up to heads-up and multiway No-Limit Hold'em, plus a full-table advisor for practice and review.

> Public repo: keep VM addresses, tokens and personal data out. Bots are for benchmarking and study against local bots and public benchmarks (Slumbot). They must not be connected to real-money or club sites.

## Projects

| Folder | Language | What it is | Status |
|---|---|---|---|
| [`kuhn-cfr/`](kuhn-cfr/) | Python | Vanilla CFR on Kuhn poker, exact exploitability, browser app (bot vs bots, play vs bot, multi-bot matches) | Done. Exploitability ~0.0006 at 100k iterations |
| [`holdem-cfr/`](holdem-cfr/) | Python | External-sampling MCCFR for abstracted heads-up NLHE, Slumbot client | v1 -119 bb/100, v2 -62 bb/100 vs Slumbot |
| [`multiway-cfr/`](multiway-cfr/) | Python | 3-6 player NLHE MCCFR trainer, bots, evaluation dashboard, cloud script, checkpoint merge tool for training on several machines | Training ongoing; see its README and [COLLABORATE.md](multiway-cfr/COLLABORATE.md) |
| [`poker-advisor/`](poker-advisor/) | JavaScript | Full-table (2-10 players) rules + Monte Carlo advisor, single-file `dist/index.html`; also holds hand-history and screenshot-scanner tooling | Usable; opponent ranges are rule-of-thumb |

## Quick start

```bash
# Python projects (Python 3.10+)
cd kuhn-cfr && pip install -e ".[dev]" && pytest
cd holdem-cfr && pip install -e ".[dev]" && pytest
cd multiway-cfr && pip install -e ".[dev]" && pytest

# Advisor
cd poker-advisor && node --test tests/core.test.js && python3 build.py   # writes dist/index.html
```

Trained strategy files (`*.pkl`, `*.ckpt`) are not committed; retrain with the commands in each README.

## Working on this together
Clone, make a branch, open a PR. For long multiway training on two machines, follow [`multiway-cfr/COLLABORATE.md`](multiway-cfr/COLLABORATE.md). Slumbot runs need a normal internet connection (cloud sandboxes can't reach it). See [`CLAUDE.md`](CLAUDE.md) for the detailed project summary and conventions.
