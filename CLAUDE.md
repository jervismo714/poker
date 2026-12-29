@AGENTS.md

# Start here (every agent, every session)

Read this file first; it is the short map. Open `handoff.md` only for history or detail, and a folder's own
`AGENTS.md`/`README.md` only when you edit that folder. Use `graphify` (see AGENTS.md) before reading code.
For an outside reviewer with no context: `docs/REVIEW-BRIEF.md` (whole project in one file, plus what to check).
Keep it in step when the algorithm, scoring or current round changes.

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
  (the main line up to R5), opponents `styles.py` (TAG/LAG/nit/station, `CounterTag`, `AggroStation`, `Shover`, `RealPool`),
  `blackrain.py` (TAG regular), `rules_bot.py` (rules + EV via node), `rules_table.py` (training-only lookup of
  rules + EV answers), `sequential.py` (early stop for scores), `session_bot.py` (replay recorded hands on the
  6-max bot), `leaks.py` (trained bot minus untrained base vs rules + EV, split by seat/street/spot),
  `hand_spots.py`, `review_chart.py`, `runs.py` (labels `6人-R3-v2` = table-run-version), `coarse.py`
  (`--coarse-spots` keys; every reader of learned rows goes through `coarse.row_for`).
  Scripts: `scripts/exploit_unit.py` (make systemd units; `--python`, `--env`), `scripts/monitor.py` (dashboard),
  `scripts/speed_bench.py` + `scripts/speed-test.sh` (training speed test), `scripts/r4-test.sh` (R3 vs R4 keys on the VM), `scripts/pypy-setup.sh` (PyPy, no sudo),
  `scripts/session-bot.sh`, `scripts/hand-train.sh` and `scripts/leak-compare.sh` (Mac wrappers). Tests: `cd multiway-cfr && python -m pytest`.
- `poker-advisor/` JS advisor (rules + EV, trained bot); `tools/session-review/` exports recorded hands
  (`export-hands.js`). Tests: `node --test tests/*.test.js`.
- `dashboard/` built by `scripts/publish_dashboard.sh` from the `cotrain-data` release; live at
  https://jervismo714.github.io/poker/dashboard/. Separate forward Rules+EV evidence comes from
  `dashboard/r6-forward-benchmark.json` (public aggregates only). Both publishers fingerprint it.
  Its comparison chart shows means and 95% intervals on one deal cohort, with the exact table below.
  The old R6 Rules+EV trend is hidden; verified historical scores remain separately readable.
  This does not update verified score history, signed ingress or promotion.
  Six-hour R6 scoring (`multiway-cfr/scripts/r6_cycle.py`, `deploy/r6-cycle/`) runs on the VM since 22 Dec
  (`r6-cycle.timer`, 00/06/12/18 UTC, ~40 min a run, trainer ~3% slower meanwhile; needs no Mac): see
  `docs/vm-rollout-r6-cycle.md`. It drives the private kit on the VM and publishes aggregates only. The kit location
  comes from `/etc/r6-cycle.env` and a local systemd drop-in; keep kit paths, layout and approval files out of the
  repo (the full runbook is private).
  The protected manual R6 milestone issuer is separate from the receiver, score and dashboard publisher.
  Its default-off owner setup and one-run approval are documented under `docs/R6-MILESTONE-ISSUER.md`.
- `holdem-cfr/`, `kuhn-cfr/`: finished side projects.

## Current state: R6 (22 Dec 2026)

R3/R4 settings, flags and results are in `docs/exploit-history.md`; this section wins over them. Automatic promotion in
the exploit units is paused (`--promote-hold`); resuming it needs Jervis's yes.
- Frozen R6-A is the reference model. Goal: beat rules + EV by at least 15 bb/100 consistently. Scores and intervals:
  top of `handoff.md`. Never promote automatically.
- Trainer: unit `poker-r6a-fresh`, workdir `~/r6-trainer/v1`, capped at 85% of one core, `Restart=no` (as found on
  22 Dec: it does not come back by itself after a crash). Scorer pilots: `~/poker-score`. Neither is a git checkout,
  and the R6 trainer/scorer source is not in this repo; `multiway-cfr/` holds the R1-R5 trainer and the dashboard.
- Never leave the trainer stopped, and don't interrupt it without a clear reason and a verified resume plan.
- Nothing on the dashboard proves training is running: `last-publish.json` covers the publisher only, and the CPU tile
  covers the whole VM. Check the unit and its checkpoints on the VM. In `dashboard/stats.json`, services silent for
  45 minutes are listed under `not_reporting`, not `now_running`.
- CI: `python-tests` (multiway-cfr, holdem-cfr, kuhn-cfr on Python 3.10 and 3.12) and `advisor-tests` run on every PR.

## Training VM (Oracle, 2 cores, Ubuntu, UTC clock)

- Login `ubuntu`, key `~/.ssh/oracle_poker` on Jervis's Mac; address not in the repo. Checkout `~/poker-exploit9`
  (`cd multiway-cfr && PYTHONPATH=src python3 -m multiway_cfr...`). Its only GitHub token is the dashboard
  publisher's (`deploy/dashboard/README.md`); any other upload from the VM gets the Mac's token over ssh stdin for that
  command only.
- `poker-exploit6` (R1-R5) is disabled since R6 took over: workdir `~/exploit6`, log `~/exploit6.log`, history
  `exploit6-history.json`, champion `~/exploit9/champion.pkl`, seat groups `0,5/1,2/3,4` one hour each, scored hourly.
  `poker-exploit9` (9 seats) and `poker-exploit3` are stopped too; never run two trainers on 2 cores.
  `poker-dashboard.timer` rebuilds the dashboard every 10 min from main.
- Change an exploit unit (not R6): `python3 multiway-cfr/scripts/exploit_unit.py /etc/systemd/system/poker-exploit6.service --opt name=value > /tmp/u`,
  back up the old unit, `sudo cp`, `daemon-reload`, `restart`. Live flags: `systemctl cat poker-exploit6`.
- VM changes are done by a Claude Code session on Jervis's Mac following a `docs/vm-rollout-*.md` file
  (`STATUS: READY` at the top). Write one per change: steps, success checks, rollback. `READY` means approved and not yet run;
  change that line in the PR that records the result, or when the runbook no longer applies.
- Rollback units: `~/poker-exploit6.service.bak` (pre-R3), `.bak-r3` (pre-replay-hands), `.bak-speed` (pre-table/DCFR),
  `.bak-r4` (pre-R4, written by the R4 rollout), `.bak-hold` (before `--promote-hold`); the unit runs CPython (PyPy was tried, ~19% faster, not used).
  Back to 9 seats: `sudo systemctl disable --now poker-exploit6 && sudo systemctl enable --now poker-exploit9`.
- Healthy (exploit units): `systemctl is-active`, `seat N: … traversals` log lines, fresh `seat*.ckpt`. A `SystemExit: 0` traceback
  after a restart is the old process leaving, not a crash.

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
  counter, aggro, shover, pool, real; `replay_mean`/`replay_se` (bot minus Jervis on his hands, luck taken out;
  since fix 9 of the 15 Dec review a k-way tie pays 1/k, `session_bot.LEGACY_TIES` keeps the old 0.5);
  `stats` (VPIP, PFR, `by_position`); `settings`; `promoted`. On the VM: `grep SCORE ~/exploit6.log | tail`.
- Scores are duplicate bb/100, luck-adjusted. Rules + EV, real tables and the replay are the headline; scripted bots
  (TAG, LAG, pool, counter) are reference because a habit can farm them.
- `field_mean` (+72.9 in 6人-R3) is the untrained base (champion hybrid + TAG fallback) under the same rules + EV
  score; the bot is promoted only when clearly above it. R3-v3..v10 sit at +22..+29, so nothing has been promoted.
  Where the gap comes from: `sh multiway-cfr/scripts/leak-compare.sh ubuntu@HOST` on the Mac (read only).
- All-in settlement (`evaluate.final_utilities`, PR from 15 Dec review): every dealt hole card is dead, folded ones
  too. Before that fix, folded cards went back into the deck (one 6-max turn all-in: −31.6 bb scored vs −61.0 bb
  true). `legacy_settle=True` reproduces old scores; scores logged before the VM pulled the fix used the old rule.
- RealPool sizes (15 Dec review): the pot-or-half roll reused the bet decision's random number, so bluffs were ~90%
  pot sized and value hands ~48% (a tell). `RealPool(legacy_sizes=True)` keeps that; the default is now fair.
  `exploit.REAL_LEGACY_SIZES = True` keeps the VM's training and `real` score on the old version until Jervis says
  otherwise (that change starts a new run).

- Paired export comparison (15 Dec, approved): `python3 -m multiway_cfr.export_compare` on the Mac, from copies of
  the VM's checkpoints; runbook `docs/mac-export-compare.md`. Variants A bare base, A0 champion rows only, B field,
  C current export, D TAG slack off, E TAG preference off, P plain greedy, F preflop only, G postflop only, H margin
  on preference rows, X3 fix 3 (`learned(strict_exempt=True)`, margin exemption only for preferences that are on), X4 fix 4 (`learned(drop_ties=True)`, exact ties left to the base); opponents rules, real, real-legacy, tag, aggro; `--old-scorer`, `--seed-offset` for unseen deals.
- `blackrain.MONSTER_ON_BOARD` (fix 8 of the 15 Dec review, off): on a river board with a straight or better, a hand
  whose hole cards beat the board's five reads `monster` (AsKd on 2s4s5s8s9s read `high`). It changes the TAG base,
  RealPool and the bots built on them, so turning it on is a VM decision for Jervis.
- `styles.LEGACY_LINEUPS` (fix 7 of the 15 Dec review, on = old): `Population` and `League` pick each seat's player
  with CRC32, which ties the seats of a deal together (28 of 4,096 six-seat lineups). Off: BLAKE2b, every lineup
  turns up. It changes training opponents, so turning it off is a VM decision for Jervis.

## Open

- PRs left open on purpose: #114 (river search), #87, #85, #76, #54, #50.
- Not started: rules + EV range narrowing; 1/3-pot bet and dropping the small 3-bet (needs a retrain, ask first).
