# poker

Poker AI and tools, built in these parts:

- [`kuhn-cfr/`](kuhn-cfr/) – CFR on Kuhn poker, with exploitability measurement and a web app (bot simulator and play-vs-bot).
- [`holdem-cfr/`](holdem-cfr/) – Monte Carlo CFR scale-up: Leduc, abstracted heads-up No-Limit Hold'em, and a Slumbot benchmark client. Trained strategy files (`*.pkl`) are not committed; retrain with the commands in its README.
- [`poker-advisor/`](poker-advisor/) – full-table Hold'em advisor (preflop ranges, Monte Carlo equity vs ranges, pot odds). `python build.py` produces a single offline `dist/index.html`.

- `multiway-cfr/` – 3-6 player MCCFR trainer and evaluation (in PR #1, not yet merged).

See `CLAUDE.md` for a working summary.
