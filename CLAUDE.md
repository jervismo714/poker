# poker monorepo

Poker AI and tools. Each folder is an independent project with its own README (`holdem-cfr` and `kuhn-cfr` also have their own CLAUDE.md).

## Projects and status

### `kuhn-cfr/` (Python) – done
Vanilla CFR on Kuhn poker with exact exploitability (0.0006 chips/hand at 100k iterations, game value -0.0558 vs Nash -1/18). `web/index.html` is a browser demo: bot vs simple bots, multi-bot matches, plus play-vs-bot.
Run: `pip install -e ".[dev]"`, `python -m kuhn_cfr --iterations 100000`, `pytest`.

### `holdem-cfr/` (Python) – heads-up NLHE bot, benchmarked on Slumbot
External-sampling MCCFR: Leduc (sanity check), then abstracted heads-up NLHE (200bb): action abstraction in `games/nlhe.py`, card buckets in `games/abstraction.py`, strategy lookup and bet translation in `agent.py`, Slumbot API client in `slumbot.py`, parallel training in `train_parallel.py`, `compare.py` for v1-vs-v2.
- v1: -119 bb/100 vs Slumbot. v2: about -62 bb/100 (jam rule when SPR <= 2, equity-vs-pot-odds fallback for off-tree bets, 15% pruning, equity buckets plus board texture).
- Known leaks: weak postflop jams and calling shoves too loosely.
- Trained `*.pkl` files are NOT committed (gitignored); retrain with `python -m holdem_cfr.train_parallel` / `train_nlhe` (see its README).
- Run: `pip install -e .[dev]`, `pytest`, `python -m holdem_cfr.slumbot strategy.pkl --hands 20`.
- Slumbot tests/runs must happen on Jervis's Mac: the cloud sandbox cannot reach slumbot.com.

### `poker-advisor/` (JavaScript) – full-table decision helper
Raise/call/fold advice for 2-10 players: position-based preflop ranges, Monte Carlo equity vs estimated opponent ranges, pot odds, sizing. Logic in `src/core.js`, UI in `src/index.template.html`, `python3 build.py` writes the self-contained `dist/index.html` (published as a private artifact). Opponent ranges are rule-of-thumb assumptions (`PROFILES` / `OPEN_PCT` in core.js), not solved.
Run: `node --test tests/core.test.js`, `python3 build.py`.
A variant driven by the trained multiway blueprint is in draft, awaiting review; not live.
The folder also contains a collaborator's hand-history model and screenshot scanner; keep it as is unless asked, and never sync this folder wholesale over main (that once overwrote their work).

### `multiway-cfr/` (Python) – 3-6 player MCCFR
Engine (`game.py`, 100bb equal stacks, raise caps 3/2, all-in when SPR <= 2), abstraction (preflop 169 classes; postflop EHS x draw x texture), CFR+ with pruning, resumable parallel trainer (`train.py`, `.ckpt`), bots (station/random/TAG/maniac), `evaluate`, `cloud/run_training.sh` for any Linux VM. A dashboard shows a 0-100 strength score (15-minute evals; 50 = break-even vs 2x TAG); last seen ~31 and rising with training. A merge tool combines checkpoints from several machines with safeguards; workflow in `multiway-cfr/COLLABORATE.md`. No convergence guarantee in 3+ player games. Overnight runs happen on Jervis's Mac and periodic snapshots (`blueprint3-latest.pkl.xz`) feed the advisor.

## Workflow
- Repo: github.com/jervismo714/poker (private). Work via branches and PRs; PRs #1 (multiway-cfr) and #2 (checkpoint merge) are merged.
- Model roles in this project: Opus coordinates and plans, Sonnet codes, Opus reviews.

## Conventions
- Python preferred: clean, typed, not tutorial-style. Keep functions small; tests with pytest.
- `*.pkl` and `*.ckpt` are gitignored; never commit trained artifacts, venvs, results or secrets.
- Use only for benchmarking and study. Do not connect bots to real-money or club sites (cheating / ToS).
- Cloud sandboxes can't create repos or reach slumbot.com; push work via branches/PRs, run Slumbot from the Mac.
- Out of scope (declined): live assistance on real poker sites. Fine: post-session review, practice trainer, open bot games.
