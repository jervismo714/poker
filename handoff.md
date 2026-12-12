# Project handoff

Read this first if you are picking the project up cold (a person or a fresh Claude session). It is a snapshot from 2026-12-12 (evening, Paris time); check `git log` and open PRs for anything newer. Per-task handoffs are a different thing: those use `docs/HANDOFF.template.md`.

## Goal

A poker AI built with counterfactual regret minimization (CFR), from a toy game up to multiway No-Limit Hold'em, plus a practical advisor for live practice play. The bots are for study and benchmarking only. **Never connect any bot to real-money or club sites** (see `AGENTS.md` Safety).

Owner: Jervis (`jervismo714`), sole active author. A friend is invited as a collaborator but is not active.

## Subprojects

| Folder | What | Status |
|---|---|---|
| `kuhn-cfr/` | Vanilla CFR on Kuhn poker, exact exploitability, browser demo | Done |
| `holdem-cfr/` | Heads-up NLHE external-sampling MCCFR, Slumbot client | v1 -119 bb/100, v2 -62 bb/100 vs Slumbot. Remaining leaks: weak postflop jams, loose calls of shoves |
| `multiway-cfr/` | MCCFR bot (trainer, bots, evaluation, checkpoint merge) and the exploit trainer that trains it against rule opponents at 3 and 9 seats | Training on the VM, see "Training state" below |
| `poker-advisor/` | Full-table advisor (up to ~10 seats): preflop charts, Monte Carlo equity vs ranges, pot odds, the trained 3-handed bot, screenshot scanner, and a Mac "mirror" helper that reads a mirrored phone screen | Usable and actively developed |
| `dashboard/` | Static training/strength dashboard, rebuilt by CI | Live |

Each folder has its own `README.md` and `AGENTS.md`/`CLAUDE.md`; read the nearest one before editing.

## Running infrastructure

- **Training VM.** An Oracle Cloud ARM VM (`poker-train`, Ubuntu, 2 OCPU / 12 GB) trains 24/7 and auto-restarts on crash or reboot. It runs the exploit trainers listed below. The address and SSH key are not recorded here because this repo is public; ask Jervis (key lives at `~/.ssh/oracle_poker` on their Mac, user `ubuntu`).
- **Shared pool.** Checkpoints are merged through the `cotrain-data` GitHub release (`.github/workflows/cotrain-merge.yml`, `multiway-cfr/COLLABORATE.md`). Merge loads only through `multiway_cfr.safe_pickle`. Capacity is capped by VM RAM until the merge-step rewrite after compact storage (#39) lands; practical ceiling is a few million situations.
- **Dashboard:** https://jervismo714.github.io/poker/dashboard/ (workflow `dashboard.yml`).
- **Advisor:** https://jervismo714.github.io/poker/poker-advisor/ (GitHub Pages serves `poker-advisor/dist/index.html`).
- **Blueprint sync.** `advisor-blueprint.yml` exports the shared pool to `poker-advisor/dist/blueprint.mwb.gz` every 2 h, and only commits when the pool grew 10%. GitHub's cron is unreliable on this repo, so schedules slip. The proper fix is a cron on the training VM that triggers the workflow (`workflow_dispatch`).
- **Mac helper.** The mirror advisor runs on Jervis's Mac and needs Screen Recording permission. Launcher: `bash poker-advisor/tools/mirror-advisor/launcher/install.sh --app` (drops an app on the Desktop). Manual run: `npm run mirror-advisor -- --open` from `poker-advisor/`; it serves a page on `127.0.0.1:8765`.
- **VM services (2026-12-12).** The repo is checked out at `/home/ubuntu/poker-exploit9`; units are generated with `multiway-cfr/scripts/exploit_unit.py` (never hand-edit them).
  - `poker-exploit9`: 9 seats, trains seats 0, 1, 2, 8; workdir `~/exploit9`, log `~/exploit9.log`.
  - `poker-exploit3`: 3 seats; workdir `~/exploit3`, log `~/exploit3.log`.
  - Both now run with `--luck-samples 200 --league 4` (#111). They do **not** yet run with `--score-deals 10000 --pool-deals 10000` (needed for replace-rules criterion 1).
  - `poker-dashboard.timer` runs `~/poker-publish/scripts/publish_dashboard.sh` every 10 min (pulls main).
  - `poker-stats` (shared self-play pool, `3人-共用-v34`) has stopped updating; the cotrain pool is no longer the main line of work.
  - `~/strategy-v12.pkl` is a saved copy of `9人-R1-v12`. Never overwrite or re-copy it.
  - The VM says "System restart required"; Jervis was told not to reboot it for now.
- **Restart log, 2026-12-12.** Jervis pulled main for the first time today at ~21:47 Paris (a46db20) and both trainers crash-looped: the 3bb open (#124) changed how many actions some spots have, and resumed checkpoints refused them. #126 fixed resume. Both were then restarted on ca86e15 (~22:12 Paris) and again on a02ef69 at ~22:27 Paris. **Progress after that restart is not yet confirmed**: a check 14 min after the earlier start still showed only old error lines. Proof of progress: every `~/exploit*/seat*.ckpt` newer than the restart, `seat N: … traversals` lines in the logs (one per seat every 10 min), `NRestarts=0`, and Python processes using CPU. VM clock is UTC.
- The Mac is not needed for training any more (its 10 h run finished).
- Slumbot (slumbot.com) is unreachable from cloud sandboxes; run Slumbot benchmarks locally.

## Common commands

```bash
# Advisor (from poker-advisor/)
node --test tests/*.test.js
python3 build.py                      # writes dist/index.html

# Python projects
cd multiway-cfr && pip install -e ".[dev]" && python -m pytest

# Export a blueprint for the advisor
python -m multiway_cfr.export <snapshot.pkl[.xz]> poker-advisor/dist/blueprint.mwb.gz
```

Blueprints and checkpoints carry an abstraction fingerprint (`abstraction.signature()`); export, merge and the advisor refuse a mismatch. Do not bypass it. Only `poker-advisor/dist/blueprint.mwb.gz` may be committed as a trained artifact.

## How the work is organised

- Jervis talks to a **coordinator** Claude, which starts task **threads** for coding, training and reviews.
- Jervis writes in Cantonese; reply to him in Traditional Chinese / Cantonese.
- Everything goes through PRs against `main`; never force-push.
- **Merge only on Jervis's own word** ("merge #N"). This replaced the older "merge once the review clears" rule. A one-off exception: this handoff PR was auto-merged at his request.
- The bots are for offline study: Jervis studies the trained model, then plays by himself. **Don't add live at-table advice, HUD stats or opponent tracking for real games.**
- No Slumbot account; Slumbot is heads-up 200bb and not a fit for the multiway bot.
- Do not copy GPL code (for example `keithlee96/pluribus-poker-AI`).
- Changes to `poker-advisor/src/core.js` change the advice page Jervis studies from; say so in the PR. Rebuild `dist/` with any advisor `src` change, and keep `src/trained.js` in step with `multiway_cfr.game`.
- Prefers free local training over paid cloud, and clean typed Python, not tutorial style.
- Review write-ups and probe scripts from past PRs are in the project's shared files, not in this repo.

## Advisor in brief

- Logic in `poker-advisor/src/core.js`; trained 3-handed bot in `src/trained.js` (reads the blueprint, pins the abstraction signature); UI in `src/index.template.html`.
- Screenshot scanner (`SCANNER.md`, `src/`) reads cards, pot, stacks and seats from a screenshot. Tap-to-change cards, a 52-card picker, opponent seat actions, raise-size ladder and EV display are in the UI.
- Mirror helper (`tools/mirror-advisor/`): lists windows, captures the mirrored phone, runs the same scanner, pushes advice to a local page and a Mac overlay. It also tracks live opponent actions and reads the dealer button.
- **Hybrid main panel (#101):** the left panel is the hybrid (trained bot, with the rules+EV model as fallback where the bot is outside its abstraction or unsure); the right panel is plain rules+EV. Same on the web page and the mirror.
- Opponent ranges are rule-of-thumb; the trained bot covers 3-handed 100 bb only, so at bigger tables the hybrid falls back to rules+EV (9-max hybrid and scorer: #102).

## PRs merged on 2026-12-12

- #106 cotrain-merge workflow fix (argument order).
- #107 dashboard tile for 9-seat exploit scores.
- #108 train against a BlackRain-style regular (TAG), promote better exploit strategies, tighten 3bb EV.
- #109 advisor: session log and post-session review report.
- #110 train and score against TAG, LAG, nit and station tables; promotion fix; 7-seat eval; play stats.
- #111 luck-adjusted duplicate scores (`--luck-samples`) and a league field (`--league`); both off by default, now on at the VM.
- #112 wide bet-size menu (`--bet-sizes wide`, 1/3, 2/3, pot, 1.5 pot); **off**, and the advice was not to switch (needs a retrain from scratch).
- #113 run names `table-R(run)-v(version)` and one dashboard section per run (`multiway-cfr/docs/run-names.md`).
- #116 dashboard rewritten as one plain-Cantonese page (#115 closed, folded into it).
- #117, #121 every bot's play stats on the dashboard (ClubGG-style labels).
- #118 TAG bot v2: steals and defends the blinds at every table size (it was too tight at short tables, so a raise-everything bot beat it).
- #119 rules+EV advisor at 3 players or fewer: blinds defend steals, openers continue vs re-raises (changes the advice page at 2-3 handed; `rules_bot.VERSION` 2).
- #120 dashboard workflow builds on the latest main.
- #122 rule opponents (TAG/LAG/nit/station) play like their styles (TAG v3).
- #123 fix #122 crash when the big blind raises limpers and faces a 3-bet.
- #124 every first-in raise opens to 3bb (+1bb per limper), all bots and the advisor; no retrain.
- #125 dashboard checks every version against the bar for replacing rules+EV (`multiway-cfr/docs/replace-rules-ev.md`).
- #126 keep training when the 3bb open changes a spot's action count (`NodeTable.resolve`, `group#n` aliases).
- #127 TAG opens 23% (not 26%) from the cutoff at 8-9 seats; K9o and A5o fold there. 9-seat TAG VPIP 14.4 → 14.2.
- #128 each version also reports its score vs LAG and four leak checks (blind 3-bet, fold to 3-bet, fold to half-pot bet, river bluff share).

Tried and left: **#114** river-only search (off by default) is still open and unmerged: +34.4 vs itself but -13.0 vs rules+EV and -9.6 vs TAG at 9 seats. Flop tables and distillation are expected to hit the same problem and are paused.

## Training state (2026-12-12)

- Scores are duplicate bb/100 (AI seat vs rules+EV in the same seat), latest version of each run:
  - **9人-R2-v3**: vs rules+EV +42.9 ± 7.0, vs TAG +26.8 ± 2.2, vs mixed pool +73.9. (R1 ended at v13: +19.2 ± 5.2, TAG -0.2.)
  - **3人-R2-v5**: vs rules+EV +97.7 ± 13.8, vs TAG +164.5 ± 6.0, vs pool +183.7.
  - R2 was scored against the **old** opponents: the VM had not pulled #118-#128 until tonight. The big 3-seat TAG number came from the old TAG being far too tight at short tables (a raise-everything bot also beat it).
- **R3** starts with tonight's restart (new opponents, 3bb opens, luck scoring, league). Its first scores take a few hours; 9-seat scoring is ~20 min longer since #128.
- **eval-7v9** (`9人-R1-v12` vs old opponents, 12 Dec): 7 seats vs rules +39.1 ± 7.8, vs TAG +25.0 ± 7.8, VPIP 44 / PFR 33 / 3-bet 44 / fold to 3-bet 82; 9 seats vs rules +24.1 ± 5.6, vs TAG +2.7 ± 6.6, VPIP 32. Jervis usually plays 7-max; no 7-seat run is trained yet.
- **Replace-rules bar** (Jervis's five criteria, `docs/replace-rules-ev.md`): the AI passed 0 of 5 at 9 and 3 seats when it was added; 7 seats fails until trained. Criterion 1 also needs `--score-deals 10000 --pool-deals 10000` on the units.
- **Known AI leaks** (dashboard and Opus review): blind 3-bet far too high (3 seats ~72-83%, 9 seats ~26%), folds to 3-bets too often, folds ~70% to a half-pot bet, scored mostly vs rules+EV (bluffing TAG/LAG opponents were added for this).
- **Reviews.** An Opus strategy review and a before/after strategy doc are in Jervis's Claude project (not in this repo). Plan from them: don't hardcode Opus's numbers; train vs bluffing TAG/LAG (done via #122 and R3); show per-version leak stats (done, #128); item 4 of the before/after doc later; a 1/3-pot bet and dropping the small 3-bet need a retrain and wait for R2/R3 scores. After the 3bb change the strategy-review thread is to refresh its doc and rerun the Opus review.
- **Paused** on Jervis's word ("先等吧") until R3 scores: flop tables, distillation, finer buckets.

## Open gaps

- **Open PRs:** #114 river search (left open, see above); older: #87 cotrain warm-start wiring (touches the cotrain workflow near #106, may need a small conflict fix), #85 hybrid reporting, #76 LCFR + pruning (draft, measured worse), #54 edge-improvement research, #50 advisor street-aware value thresholds.
- Confirm R3 training progresses on the VM (see the restart log) before trusting new dashboard numbers.
- Jervis's earlier next step: simplify the codebase and cut useless lines (not started; do it as a reviewed PR).

- **Chips-mode ClubGG tables are not converted to BB.** The overlay asks the user to switch the table to BB display. Probably the biggest cause of blank advice.
- **Limpers are undetected** (1 BB chips preflop read as blinds). A pot-vs-chips guard (gap > 2.5 BB) covers missed raises only.
- Hero at 0 BB (all-in) shows "waiting for showdown".
- Time bar, check inference and all-in label logic are tested only on static or synthetic frames; no real "hero just acted" or fold frame yet. Jervis's screenshots arrive as ~640 px phone photos, too small for the reader; ask for `--save-frames` captures to use as fixtures.
- The mirror helper has had only limited real-Mac testing (JXA window listing, `screencapture`, AirPlay window owner, permission behaviour).
- A single hole-card misread can reset the tracked hand; fix is a 2-frame debounce.
- Shared pool capacity is capped until the merge-step rewrite lands.
- Dashboard and blueprint refresh depend on GitHub cron; move to a cron on the VM.
- Heads-up `holdem-cfr` leaks: weak postflop jams and loose calls of shoves. Pluribus-style speedups (linear CFR, negative-regret pruning, memory savings, postflop snapshot averaging) were researched; #76 measured worse.

## Where to look next

1. `README.md`, then the README of the folder you touch.
2. `multiway-cfr/docs/` (`run-names.md`, `dashboard.md`, `replace-rules-ev.md`, `luck-and-league.md`, `blackrain-tag.md`) for the exploit trainer, and `COLLABORATE.md` for the old shared pool.
3. `poker-advisor/SCANNER.md` for scanner fixtures and thresholds.
4. Open PRs and `git log --oneline | head -30` for what is in flight.
