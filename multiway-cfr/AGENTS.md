# multiway-cfr

3-9 player MCCFR: engine `game.py`, abstraction `abstraction.py`, trainer `train.py`, `merge.py`, `export.py`, `safe_pickle.py`, plus `table.py` (flat-array infoset storage) and `checkpoint.py` (streaming reads and writes) (under `src/multiway_cfr/`).

## Commands
- Install and test: `pip install -e ".[dev]"`, `python -m pytest`.
- No convergence guarantee in 3+ player games; do not claim one in PRs or dashboards.
- Train: `python -m multiway_cfr.train --players 3 --minutes N --workers W --out runs/blueprint3.pkl` (resumable). `cloud/run_training.sh` does this on a fresh Linux VM.
- Exploit the rules + EV bot: `python -m multiway_cfr.exploit --champion champion.pkl --workdir DIR` (restricted Nash response, scored hourly; its history is the 3人 card on the dashboard, and its bot is uploaded as `exploit-strategy.pkl.xz`, which the advisor ships). The champion's abstraction signature is checked (`--trust-unsigned` only for the pre-signature self-play pool). `--players 9 --seats 0,1,2,8` trains at 9 seats on top of the hybrid (own workdir; history `exploit9-history.json`, shown in the dashboard's 9 人枱 card). `--seat-groups 0/1,2/3,4/5,6/7,8 --group-minutes 60` trains the seats in turns instead of all at once (one group at a time, the next group kept in `rotation.json`), so a 2-core VM trains all nine seats and the score still gets a core; a new set of groups starts a new run. `--tag-share 0.2` spends that share of training hands against the BlackRain-style regular (`blackrain.py`, also scored as `tag_mean`); `--promote` copies a clearly better strategy to `field.pkl` so later training plays against it (see docs/blackrain-tag.md; its `VERSION` is saved in run settings as `tag_version`, so bump it whenever the TAG's play changes and a new run starts). `--pool-share` adds a mixed table of rule players (`styles.py`: TAG, LAG, nit, calling station; scored as `pool_mean`); `--tag-deals`/`--pool-deals` size those scores; `--stats-deals` records VPIP/PFR/3-bet/c-bet/showdown numbers per score; `--history` gives a run its own history (no advisor bot upload). `python -m multiway_cfr.table_eval --players 7,9` scores a 9-seat bot at 7 seats. See docs/opponent-pool.md. `--luck-samples N` takes board luck out of the duplicate scores (raw kept as `raw_mean`); `--league N` makes the promoted field a league of the champion and the last N promoted bots. See docs/luck-and-league.md. `train.py --bet-sizes wide` trains with 1/3, 2/3, pot and 1.5-pot bets after the flop (a new game: fresh checkpoint; see docs/bet-sizes.md).
- Dashboard: `scripts/monitor.py` writes `runs/dashboard.html` (local run); `--static` builds the hosted page, in plain Cantonese for readers who know nothing of the setup (see docs/dashboard.md).
- Blind re-raise branch replay, score audit and the TAG that fights back (offline evaluation only): docs/blind-branch.md (`branch.py`, `audit.py`, `styles.CounterTag`, `exploit.py --counter-deals`).
- 9-max: `python -m multiway_cfr.hybrid --strategy strategy.pkl --players 9` scores the 3-max bot playing only folded-to-the-button hands (rules + EV elsewhere) against rules + EV in the same seat.

- Warm start from the advisor's rules + EV model: `docs/warm-start.md` (`train.py --warm-start`, `scripts/warm_curve.py`).
- River search (exact re-solve of heads-up rivers, eval only, needs numpy): `docs/river-search.md` (`river_search.py`, `table_eval.py --river-search`).
- Version names (`9人-R2-v3`: table, run, version) and when a new run starts: `docs/run-names.md` (`runs.py`).
- Bump `rules_bot.VERSION` whenever a `poker-advisor/src/core.js` change alters how the rules + EV bot plays at 3 players or fewer: it is saved in 3-player run settings, so the next score starts a new run.

## Checkpoints
- Live under `runs/` (gitignored with `*.pkl`, `*.ckpt`, `.cotrain/`). Never commit them without explicit opt-in; shared ones travel as GitHub release assets (see `cotrain/`).
- Every checkpoint records `abstraction.signature()` and a base fingerprint (`merge.fingerprint`). Changing the game rules or abstraction invalidates saved checkpoints and blueprints; say so in the PR.
- Load foreign files only through `safe_pickle.loads`.
- Infosets live in `table.NodeTable` (flat arrays, see `docs/compact-storage.md`). Checkpoints are written in the classic layout by default so every machine can read them; `--packed-checkpoint` is the compact one.
- Multi-machine workflow: `COLLABORATE.md`.
