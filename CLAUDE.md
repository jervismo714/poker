@AGENTS.md

# Start here (every agent, every session)

Read this file first; it is the short map. Open `handoff.md` only for history or detail, and a folder's own
`AGENTS.md`/`README.md` only when you edit that folder. Use `graphify` (see AGENTS.md) before reading code.

## Keep this file current

Every PR that changes behaviour, settings, flags, scripts, VM services or VM commands updates this file in the same
PR (and `handoff.md` when the history matters). CI (`claude-md-check`) warns when code under `multiway-cfr/` or
`scripts/` changes without it. Keep it short: facts an agent needs to act, not history.

## Rules (beyond AGENTS.md Safety)

- Offline study only: train and score bots, review hands after play. Never connect a bot to a real-money or club site.
- Screen Advisor / mirror-advisor (`poker-advisor/tools/mirror-advisor/`, its UI and docs) is a separate workstream:
  don't edit it unless your task is about it.
- Ask Jervis before a retrain from scratch, before spending money, and before any VM change; he runs VM commands
  himself. Give one command with a check and a rollback. Never reboot the VM. Never overwrite `~/strategy-v12.pkl`.
- Merge your own PR once checks pass, then say so (standing permission, 13 Dec).
- No GPL code from `pluribus-poker-AI`. Don't hardcode frequencies from outside reviews into the bot.
- Public repo: no VM address, tokens or personal data (hands, results) in commits, PRs or published files.

## Repo map

- `multiway-cfr/` Python 3.10+: engine `game.py`, abstraction, MCCFR `train.py`, **exploit trainer `exploit.py`**
  (the main line), opponents `styles.py` (TAG/LAG/nit/station, `CounterTag`, `AggroStation`, `Shover`, `RealPool`),
  `blackrain.py` (TAG regular), `rules_bot.py` (rules + EV via node), `rules_table.py` (training-only lookup of
  rules + EV answers), `sequential.py` (early stop for scores), `session_bot.py` (replay recorded hands on the
  6-max bot), `leaks.py` (trained bot minus untrained base vs rules + EV, split by seat/street/spot),
  `hand_spots.py`, `review_chart.py`, `runs.py` (labels `6人-R3-v2` = table-run-version).
  Scripts: `scripts/exploit_unit.py` (make systemd units; `--python`, `--env`), `scripts/monitor.py` (dashboard),
  `scripts/speed_bench.py` + `scripts/speed-test.sh` (training speed test), `scripts/pypy-setup.sh` (PyPy, no sudo),
  `scripts/session-bot.sh`, `scripts/hand-train.sh` and `scripts/leak-compare.sh` (Mac wrappers). Tests: `cd multiway-cfr && python -m pytest`.
- `poker-advisor/` JS advisor (rules + EV, trained bot); `tools/session-review/` exports recorded hands
  (`export-hands.js`). Tests: `node --test tests/*.test.js`.
- `dashboard/` built by `scripts/publish_dashboard.sh` from the `cotrain-data` release; live at
  https://jervismo714.github.io/poker/dashboard/.
- `holdem-cfr/`, `kuhn-cfr/`: finished side projects.

## Training VM (Oracle, 2 cores, Ubuntu, UTC clock)

- Login `ubuntu`, key `~/.ssh/oracle_poker` on Jervis's Mac; address not in the repo. Checkout `~/poker-exploit9`
  (`cd multiway-cfr && PYTHONPATH=src python3 -m multiway_cfr...`). The VM has no GitHub token: an upload from the VM
  gets the Mac's token over ssh stdin for that command only.
- `poker-exploit6` is the only trainer running: workdir `~/exploit6`, log `~/exploit6.log`, history
  `exploit6-history.json`, champion `~/exploit9/champion.pkl`, seat groups `0,5/1,2/3,4` one hour each, scored hourly.
  `poker-exploit9` (9 seats) and `poker-exploit3` are stopped; never run two trainers on 2 cores.
  `poker-dashboard.timer` rebuilds the dashboard every 10 min from main.
- Change a unit: `python3 multiway-cfr/scripts/exploit_unit.py /etc/systemd/system/poker-exploit6.service --opt name=value > /tmp/u`,
  back up the old unit, `sudo cp`, `daemon-reload`, `restart`. Live flags: `systemctl cat poker-exploit6`.
- Rollback units: `~/poker-exploit6.service.bak` (pre-R3), `~/poker-exploit6.service.bak-r3` (pre-replay-hands).
  Back to 9 seats: `sudo systemctl disable --now poker-exploit6 && sudo systemctl enable --now poker-exploit9`.
- Healthy: `systemctl is-active`, `seat N: … traversals` log lines, fresh `seat*.ckpt`. A `SystemExit: 0` traceback
  after a restart is the old process leaving, not a crash.

## Current round: 6人-R3 (from 14 Dec 21:01 UTC)

- Shares: rules 0.2, real-table opponent 0.3, TAG 0.1, aggro 0.1, pool/LAG/counter/shover 0.05 each; base TAG;
  `--promote --league 4 --luck-samples 200`; `--prefer-tag-preflop 2 --tag-preflop-slack 1`;
  `--promote-guard aggro,real`; real and aggro scored on 1000 deals. `--replay-hands /home/ubuntu/hands-bench.json`
  (fixed benchmark on Jervis's own hands) was handed over on 15 Dec; check the unit.
- R3-v2 vs R1-v4: rules +54 (flat), real tables +98, aggro −169 (was −442), TAG +220 (was +357, expected), VPIP
  91% → 55%; BTN and CO were still loose before their turn. Next knob if they stay loose: larger
  `--tag-preflop-slack` (VM change, ask first).

## Training speed (15 Dec)

- The rules + EV bot (node worker, Monte Carlo equity) takes ~93% of training time at rules share 0.2: one 6-max seat
  does ~22 traversals/s with it, ~330/s without (x86 here; the VM is slower). 10-min local test: real bot 23.7/s,
  table 113.9/s (4.8x, table answered 63% of rules decisions), table + DCFR 114.4/s (DCFR step 50 ms). Scoring is ~90% the rules + EV score.
- `--rules-table` (training only): answers rules spots from `rules-table-<seat>.json.gz` in the workdir once a key has
  8 answers, 90% the same (`--rules-table-min`, `--rules-table-share`); learns as it trains, loads other seats'
  files (and `rules-table-prewarm.json.gz`) as a base. Preflop key = advisor input with the hand class (held-out test: answers 82%, agrees 100%);
  postflop key = EHS twentieths, draw, opponents, price, bet size, SPR tier (answers 56%, agrees 89.6%; the real bot agrees with
  itself 95% on a new random draw). Check: `python -m multiway_cfr.rules_table check --workdir ~/exploit6`.
  Pre-fill: `... rules_table build --workdir DIR --seat N --minutes M`, then `merge --workdir DIR --out FILE`; the
  pre-filled table is `multiway-cfr/data/rules-table-prewarm.json.gz` (17 min x 3 seats, 29k keys; generated rules
  answers only, safe to commit). Scoring always uses the real bot.
- PyPy: `scripts/pypy-setup.sh` installs it to `~/pypy`; the unit then runs `--python ~/pypy/bin/pypy3` with
  `--env PYTHONPATH=<repo>/multiway-cfr/src`. Checkpoints are the same pickles, so rollback is the old unit.
- `--dcfr`: Discounted CFR step at each save (alpha 1.5, gamma 2; step count saved in the checkpoint). Off in the
  code; Jervis asked for it on in poker-exploit6 (15 Dec).
- Rollout of table + DCFR + PyPy on the VM: `docs/vm-rollout-speedups.md` (for the Claude Code session on Jervis's
  Mac: pull, 10-minute test, switch, success checks, rollback `~/poker-exploit6.service.bak-speed`).
- `--sequential 250`: each duplicate score stops early once clear (O'Brien-Fleming, look every 250 deals): side scores
  vs 0, the rules + EV score vs the field's own score. `<name>_hands` < `<name>_planned` when it stopped. A run
  setting. Saves ~8% of scoring on R3 numbers (side scores stop at 250-500 deals; the main score is close to the
  field so it plays in full). Replay and the field's own score always play in full.
- None of `--rules-table`, `--dcfr`, PyPy is a run setting. `scripts/speed-test.sh` on the VM stops poker-exploit6
  for ~10 min, compares CPython/PyPy × real/table, and starts the unit again.

## Reading scores

- Runs and scores: `exploit6-history.json` in the `cotrain-data` release (GitHub REST: list assets, download by id;
  GraphQL is blocked here). Fields: `label`, `mean`/`se` (vs rules + EV), `<opp>_mean`/`<opp>_se` for tag, lag,
  counter, aggro, shover, pool, real; `replay_mean`/`replay_se` (bot minus Jervis on his hands, luck taken out);
  `stats` (VPIP, PFR, `by_position`); `settings`; `promoted`. On the VM: `grep SCORE ~/exploit6.log | tail`.
- Scores are duplicate bb/100, luck-adjusted. Rules + EV, real tables and the replay are the headline; scripted bots
  (TAG, LAG, pool, counter) are reference because a habit can farm them.
- `field_mean` (+72.9 in 6人-R3) is the untrained base (champion hybrid + TAG fallback) under the same rules + EV
  score; the bot is promoted only when clearly above it. R3-v3..v10 sit at +22..+29, so nothing has been promoted.
  Where the gap comes from: `sh multiway-cfr/scripts/leak-compare.sh ubuntu@HOST` on the Mac (read only).

## Open

- PRs left open on purpose: #114 (river search), #87, #85, #76, #54, #50.
- Not started: rules + EV range narrowing; 1/3-pot bet and dropping the small 3-bet (needs a retrain, ask first).
