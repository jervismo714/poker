# Project handoff

Agents: read the short map in `CLAUDE.md` first; this file is the longer history. Read this if you are picking the project up cold (a person or a fresh Claude session). It is a snapshot from 2026-12-15 (early morning, Paris time) for the training side, and from 2026-12-12 for the advisor sections; check `git log` and open PRs for anything newer. For the state on 15 Dec midday (VM, R3 scores, the R4 rollout), see the "History" sections in `CLAUDE.md`; its "Current state: R6" section is the short current map. Per-task handoffs are a different thing: those use `docs/HANDOFF.template.md`.

## Current poker handoff — 2026-12-22 (UTC)

This section supersedes older status notes below. The handoff changes documentation only. Leave running services, existing score records, models, and the installed Advisor alone.

### What to start with

- Read [README.md](README.md), [AGENTS.md](AGENTS.md), and the nearest project instructions. Poker tools are for **offline study and simulation**: do not connect them to real-money or club sites, automate play or promotion, expose private hand histories, or commit models or credentials.
- Use frozen **R6-A** as the reference. The [public forward comparison](https://jervismo714.github.io/poker/dashboard/#r6-forward-benchmark) has three versions against the same Rules+EV field, on the same 10,000 simulated six-seat deals, with all six seat rotations. Units are big blinds per 100 hands:

  | Model | Score | 95% interval |
  |---|---:|---:|
  | Frozen R6-A | +22.55 | +14.33 to +30.77 |
  | R6-V1, retrospective on these deals | +9.36 | +0.76 to +17.96 |
  | R6-V2, forward comparison | +9.18 | +0.86 to +17.50 |

- The historical [R6-V1 release](https://github.com/jervismo714/poker/releases/download/cotrain-data/exploit6-r6-history.json) was **+16.44** (95% interval **+7.82 to +25.07**) on a different simulated 10,000-deal panel, not a head-to-head version comparison. The forward cohort was checked against 417,293 recovered layouts; some older records are missing. These are simulated, no-rake comparisons, not results against people. The [Same 1,000 Deals card](https://jervismo714.github.io/poker/dashboard/#fixed-1000) reuses deals for diagnosis only. No V3 score was verified in this handoff.

### What is ready and what remains open

- **Scoring and uploads:** The [signed aggregate receiver](https://github.com/jervismo714/poker/pull/190) and [protected one-time milestone issuer](https://github.com/jervismo714/poker/pull/192) are checked-in code. The forward chart above was published separately, not by recurring verified scoring. No successful live signed ingress or recurring score-to-Pages cycle was verified for this handoff. The dashboard publisher reported a successful build at 04:29 UTC on December 22; that heartbeat is not proof of active training, a new checkpoint, or an automatic score.
- **Next scoring handoff:** Preserve a coherent immutable six-seat checkpoint and one private rollback copy for each checkpoint scored. Keep training uninterrupted; if scoring can run off-host, score only a verified saved copy. Do not pass it through the older stopped-trainer proof as if training stopped. Before enabling any new automatic path, verify the private independent proof, authorized repo-only sender, exact aggregate in GitHub, and the rendered Pages result. Keep the last verified public score if any step fails. Never promote automatically.
- **Screen Advisor:** No R6-A replacement is deployed; keep the current decision route unchanged. The screen-derived feed does not reliably preserve action order: an unopened pot and a limp can look identical to the engine. Qualify a legitimate complete ordered practice input first. Before rollout, verify that native recommendations clear immediately when betting units reset or a verified input disappears. When any required seat, amount, or action is missing or guessed, preserve the existing recommendation and its source label. Do not treat frame-derived session exports as exact action history.

## Goal

A poker AI built with counterfactual regret minimization (CFR), from a toy game up to multiway No-Limit Hold'em, plus a practical advisor for live practice play. The bots are for study and benchmarking only. **Never connect any bot to real-money or club sites** (see `AGENTS.md` Safety).

Owner: Jervis (`jervismo714`), sole active author. A friend is invited as a collaborator but is not active.

## Subprojects

| Folder | What | Status |
|---|---|---|
| `kuhn-cfr/` | Vanilla CFR on Kuhn poker, exact exploitability, browser demo | Done |
| `holdem-cfr/` | Heads-up NLHE external-sampling MCCFR, Slumbot client | v1 -119 bb/100, v2 -62 bb/100 vs Slumbot. Remaining leaks: weak postflop jams, loose calls of shoves |
| `multiway-cfr/` | MCCFR bot (trainer, bots, evaluation, checkpoint merge) and the exploit trainer that trains it against rule opponents (main line now: 6 seats) | Training on the VM, see "Training state" below |
| `poker-advisor/` | Full-table advisor (up to ~10 seats): preflop charts, Monte Carlo equity vs ranges, pot odds, the trained 3-handed bot, screenshot scanner, and a Mac "mirror" helper that reads a mirrored phone screen | Usable and actively developed |
| `dashboard/` | Static training/strength dashboard, rebuilt by CI | Live |

Each folder has its own `README.md` and `AGENTS.md`/`CLAUDE.md`; read the nearest one before editing.

## Running infrastructure (15 December; R6 has since replaced `poker-exploit6`, see `CLAUDE.md`)

- **Training VM.** An Oracle Cloud ARM VM (`poker-train`, Ubuntu, 2 OCPU / 12 GB) trains 24/7 and auto-restarts on crash or reboot. It runs the exploit trainers listed below. The address and SSH key are not recorded here because this repo is public; ask Jervis (key lives at `~/.ssh/oracle_poker` on their Mac, user `ubuntu`).
- **Shared pool.** Checkpoints are merged through the `cotrain-data` GitHub release (`.github/workflows/cotrain-merge.yml`, `multiway-cfr/COLLABORATE.md`). Merge loads only through `multiway_cfr.safe_pickle`. Capacity is capped by VM RAM until the merge-step rewrite after compact storage (#39) lands; practical ceiling is a few million situations.
- **Dashboard:** https://jervismo714.github.io/poker/dashboard/ (workflow `dashboard.yml`).
- **Advisor:** https://jervismo714.github.io/poker/poker-advisor/ (GitHub Pages serves `poker-advisor/dist/index.html`).
- **Blueprint sync.** `advisor-blueprint.yml` exports the shared pool to `poker-advisor/dist/blueprint.mwb.gz` every 2 h, and only commits when the pool grew 10%. GitHub's cron is unreliable on this repo, so schedules slip. The proper fix is a cron on the training VM that triggers the workflow (`workflow_dispatch`).
- **Mac helper.** The mirror advisor runs on Jervis's Mac and needs Screen Recording permission. Launcher: `bash poker-advisor/tools/mirror-advisor/launcher/install.sh --app` (drops an app on the Desktop). Manual run: `npm run mirror-advisor -- --open` from `poker-advisor/`; it serves a page on `127.0.0.1:8765`.
- **VM services (2026-12-15).** The repo is checked out at `/home/ubuntu/poker-exploit9` (the name is historical; every trainer runs from it). Units are generated with `multiway-cfr/scripts/exploit_unit.py` (never hand-edit them); `systemctl cat poker-exploit6` shows the live flags. VM clock is UTC; 2 cores, keep it at 2.
  - `poker-exploit6` (the only trainer running on 15 December, now disabled): 6 seats, warm-started from the 9-seat checkpoint (#152) into workdir `~/exploit6`, log `~/exploit6.log`, history `exploit6-history.json`. Champion/base file `~/exploit9/champion.pkl`. Trains seats in turns, one hour each: `--seat-groups 0,5/1,2/3,4` (BTN+CO, SB+BB, UTG+HJ). Scored every hour.
  - `poker-exploit9` (9 seats): stopped and disabled on 14 Dec when 6-max started; workdir `~/exploit9` and its champion kept. `poker-exploit3` (3 seats): stopped on 13 Dec on purpose ("no use"). Don't run two trainers at once on 2 cores.
  - `poker-dashboard.timer` runs `~/poker-publish/scripts/publish_dashboard.sh` every 10 min (pulls main, so a `monitor.py` change goes live with no VM step).
  - `poker-stats` (shared self-play pool, `3人-共用-v34`) has stopped updating; the cotrain pool is no longer the main line of work.
  - `~/strategy-v12.pkl` is a saved copy of `9人-R1-v12`. Never overwrite or re-copy it.
  - The VM says "System restart required"; Jervis was told not to reboot it for now.
  - **Uploads.** The VM's only GitHub token is the dashboard publisher's (`deploy/dashboard/README.md`). Anything else a VM command must upload to the `cotrain-data` release (histories, `bot-chart-6max.json`) gets Jervis's Mac token piped over the ssh session's stdin for that one command; never store another token on the VM, or any token in the repo, never ask for one in chat.
  - **Rollback files on the VM:** `~/poker-exploit6.service.bak` (the unit before R3, 14 Dec) and `~/poker-exploit6.service.bak-r3` (R3 before `--replay-hands`). Restore with `sudo cp <file> /etc/systemd/system/poker-exploit6.service && sudo systemctl daemon-reload && sudo systemctl restart poker-exploit6`. Back to 9 seats: `sudo systemctl disable --now poker-exploit6 && sudo systemctl enable --now poker-exploit9`.
  - Proof a restart worked: `systemctl is-active poker-exploit6`, `seat N: … traversals` lines in the log, new `~/exploit6/seat*.ckpt` files, Python using CPU. A `SystemExit: 0` traceback right after a restart is the old process leaving on SIGTERM, not a crash.
- Jervis runs VM changes himself from the Mac (key `~/.ssh/oracle_poker`, user `ubuntu`). A thread writes the command with a check and a rollback; it does not change the VM unasked.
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
- Jervis writes in Cantonese; reply to him in English.
- Everything goes through PRs against `main`; never force-push.
- Every PR that changes behaviour, settings, scripts or VM commands updates `CLAUDE.md` in the same PR (CI `claude-md-check` warns when it doesn't).
- **Auto-merge to `main` once checks pass and required review is done**, unless it is a major decision (ask Jervis then). Retraining from scratch still needs his approval.
- Never connect any bot to real-money sites.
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

## Training-side PRs merged 2026-12-13 to 2026-12-15

Screen Advisor / mirror-advisor PRs from these days are not listed here.

- #130 blind re-raise branch replay, score audit, a TAG that fights back (`styles.CounterTag`).
- #131, #137, #160 dashboard: rules + EV as the headline, scripted bots as reference, new look, 7-seat table dropped, 6-max added.
- #141 LAG and the fight-back TAG as practice opponents (`--lag-share`, `--counter-share`).
- #142 train seats in turns (`--seat-groups`, rotation saved in `rotation.json`) and the `#n` visit-count fix.
- #144 aggro-station test opponent (`--aggro-share`, `--aggro-deals`) and bet-size tells on the dashboard.
- #146 Pluribus-style pruning (`--prune 0.95`) and regret decay (`--regret-decay`); both resume from the same checkpoints.
- #148 Preference-CFR call preference (`--prefer-call`, `--call-slack`, `--prefer-call-sizes`).
- #152 warm start from a bigger table's exploit training (`multiway-cfr/docs/warm-start.md`).
- #154 all-in shover test opponent (`--shover-share`, `--shover-deals`).
- #161 `review_chart`: the 6-max bot's preflop chart, labelled from the history, uploaded as `bot-chart-6max.json`.
- #162 `session_bot`: replay recorded hands through the 6-max bot on every street (after play only); Mac wrapper `multiway-cfr/scripts/session-bot.sh`.
- #163 `styles.RealPool` (an opponent built from the pooled stats of Jervis's recorded tables) and `hand_spots` (train on recorded spots; Mac wrapper `scripts/hand-train.sh`). First result on 297 hands: no gain, so it is a check, not a lever.
- #164 real-table opponent in training and scoring (`--real-share`, `--real-deals`, `real_mean`), Preference-CFR toward the BlackRain TAG's preflop action (`--prefer-tag-preflop`, `--tag-preflop-slack`), promotion guard (`--promote-guard aggro,real`; only acts with `--promote`).
- #165 fixed benchmark on Jervis's own hands: `--replay-hands FILE` replays one hand file on every scored version and keeps totals only (`replay_mean` = bot minus Jervis, luck taken out, bb/100; advisor the same; preflop not-fold %; agreement %; `replay_set` digest). Dashboard shows `real_` and `replay_` as headline boxes and chart lines.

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

## Training state (2026-12-15, history)

- **Main line: 6 seats** (Jervis mostly plays 6-7 handed). Runs so far: `6人-R1` (v1-v5, warm start from 9 seats), `6人-R2` (v1-v2, aggro station added), `6人-R3` (from 14 Dec 21:01 UTC, current).
- **R3 settings** (from the history's `settings`): base TAG; shares rules 0.2, real-table opponent 0.3, TAG 0.1, aggro 0.1, pool 0.05, LAG 0.05, counter 0.05, shover 0.05; `--promote --league 4 --luck-samples 200`; score deals 2500 (rules, TAG), 1000 (pool, real, aggro, shover); `--prefer-tag-preflop 2 --tag-preflop-slack 1 --promote-guard aggro,real`; seat groups `0,5/1,2/3,4`. `--replay-hands /home/ubuntu/hands-bench.json` was handed to Jervis on 15 Dec; check `systemctl cat` whether it is on. It is not a run setting, so it keeps the R3 label.
- **Latest scores** (duplicate bb/100, luck-adjusted; R1-v4 → R3-v2): rules +59 → +54 (±10, no change), real-table opponent +97/+98 (new in R3), aggro station −442 → −169, shover −77 → −47, TAG +357 → +220, LAG +370 → +254. VPIP at the stats table 91% → 55%: SB and BB tightened in R3-v1, UTG and HJ in R3-v2; BTN (96%) and CO (99%) were next in turn. The TAG/LAG drop is expected: the loose bot farmed scripts that over-fold, which loses at real tables.
- **How to read a run:** `exploit6-history.json` in the `cotrain-data` release (REST: list release assets, download by asset id). Each entry has `label`, `mean`/`se` (rules), `<opp>_mean`/`<opp>_se`, `stats` (VPIP, PFR, `by_position`, …), `own_share`, `settings`, `promoted`. On the VM: `grep SCORE ~/exploit6.log | tail`.
- **Known leak:** too loose before the flop (it wins vs over-folding scripts and loses vs real tables). The TAG preflop preference is the current fix; if BTN/CO stay loose after their turn, the next knob is a larger `--tag-preflop-slack` (a VM change, on Jervis's word).

## Training state (2026-12-12, history)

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
- Plan items not started: range narrowing for rules + EV; a 1/3-pot bet and dropping the small 3-bet (both need a retrain from scratch, which needs Jervis's yes).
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
2. `multiway-cfr/docs/` (`6max-plan.md`, `warm-start.md`, `run-names.md`, `dashboard.md`, `replace-rules-ev.md`, `luck-and-league.md`, `blackrain-tag.md`, `blind-branch.md`) and the module docstrings of `exploit.py`, `styles.py`, `session_bot.py`, `hand_spots.py` for the exploit trainer; `COLLABORATE.md` for the old shared pool.
3. `poker-advisor/SCANNER.md` for scanner fixtures and thresholds.
4. Open PRs and `git log --oneline | head -30` for what is in flight.

## Repository update log

### 2026-12-19: First verified 6人-R6-V1 Rules+EV score

- **Changed and why:** Published the first verified R6-V1 score, **+16.44 bb/100** (95% interval **+7.82 to +25.07**, 10,000 fresh simulated deals), so it can be read separately from the archived R5 scores. This was a score publication, not a model promotion.
- **Verification:** The [`cotrain-data` release](https://github.com/jervismo714/poker/releases/tag/cotrain-data) lists [`exploit6-r6-history.json`](https://github.com/jervismo714/poker/releases/download/cotrain-data/exploit6-r6-history.json); the [published dashboard HTML](https://github.com/jervismo714/poker/blob/ca6162e8790865a408e9e2bd7ee84f2ae4563b2f/dashboard/index.html) shows the rounded score of +16.4 bb/100.
- **Rollback:** Restore the previous verified public score history, or correct only the affected V1 entry, then let the normal dashboard publisher rebuild. Leave the archived scores untouched.

### 2026-12-19: Same 1,000 Deals diagnostic

- **Changed and why:** Added a separate [Same 1,000 Deals card](https://jervismo714.github.io/poker/dashboard/#fixed-1000) to compare versions on a repeated set of simulated deals. It reports fixed-field Rules+EV and same-table results separately. It is not a fresh score or an input to promotion.
- **Verification:** The [`cotrain-data` release](https://github.com/jervismo714/poker/releases/tag/cotrain-data) lists [`fixed-1000-regression-summary.json`](https://github.com/jervismo714/poker/releases/download/cotrain-data/fixed-1000-regression-summary.json); the published dashboard HTML shows the diagnostic alongside, but separate from, the fresh Rules+EV score.
- **Rollback:** Restore the last verified diagnostic summary or withdraw that optional asset to hide the card on the next rebuild. Leave the fresh-score history unchanged.

### 2026-12-20: Independently verified R6 dashboard ingress (disabled by default)

- **Changed and why:** Staged a GitHub-hosted, signed aggregate-only path for later R6 Rules+EV scores and verified status snapshots. It does not train, score, promote, or alter the Release's archived V1. No authority or signer is included.
- **Verification:** Offline producer/validator and renderer fixtures; require one approved real ingress end-to-end before activation. [Public dashboard](https://jervismo714.github.io/poker/dashboard/), [existing score asset](https://github.com/jervismo714/poker/releases/download/cotrain-data/exploit6-r6-history.json).
- **Rollback:** Disable the ingress variable before reverting this change; preserve the original Release asset and unrelated histories.

### 2026-12-21: Separate R6 V2 10,000-deal comparison

- **Changed and why:** Added the [forward Rules+EV comparison](https://jervismo714.github.io/poker/dashboard/#r6-forward-benchmark). R6-A and trained R6 V2 run on the same newly drawn cohort. This chart is separate from official historical V1, archived R5, and Same 1,000 Deals. Any exact same-cohort V1 result is labeled retrospective; a missing result is not zero.
- **Verification:** Offline rendered-page tests check both published rows, malformed-data rejection, optional retrospective labeling, and that old cards are unchanged. The [public aggregate file](https://github.com/jervismo714/poker/blob/main/dashboard/r6-forward-benchmark.json) participates in both publishers' cache keys. The [cotrain-data release](https://github.com/jervismo714/poker/releases/tag/cotrain-data) and its score assets are unchanged. This change does not enable or replace signed ingress or automatic score upload.
- **Rollback:** Revert this dashboard-only change or withdraw its optional aggregate file; let the ordinary publisher rebuild without it. Do not change the score-history release, trainer, or Advisor.


### 2026-12-21: Protected manual issuer for the R6 training milestone

- **Changed and why:** Added a disabled-by-default, owner-reviewed GitHub Actions path for the existing one-time six-seat milestone. It does not score, promote, automatically upload, or change training, models, or the Advisor.
- **Verification:** Offline workflow/issuer checks cover exact one-run approval, current and legacy App bearer input, and signed aggregate boundaries without credentials or live dispatch. The separate main-only owner-protected Environment exists; it still has no issuer secrets. Activation requires fresh, independently approved evidence and protected credentials, followed by normal receiver and Pages verification. [Receiver PR #190](https://github.com/jervismo714/poker/pull/190) and the [separate benchmark PR #191](https://github.com/jervismo714/poker/pull/191) are unchanged.
- **Rollback:** Delete the one-run Environment permit or disable the issuer and retire its temporary secrets. An uncertain dispatch must be checked independently before authorizing a new run. Preserve existing scores and Release data.

### 2026-12-21: Plot the separate 10,000-deal R6 comparison

- **Changed and why:** The [forward benchmark card](https://jervismo714.github.io/poker/dashboard/#r6-forward-benchmark) adds a dot-and-interval comparison above the existing numeric table. The old R6 Rules+EV timeline is replaced by separate verified historical numbers; the old V1 score is explicitly on different deals. The optional same-deal V1 retrospect is not official history. No score data, uploader, Advisor, or trainer changed.
- **Verification:** Offline static generation with the published [aggregate](https://github.com/jervismo714/poker/blob/main/dashboard/r6-forward-benchmark.json), optional/malformed/negative fixture checks, and parity outside the two intended R6 views. The [score-history release](https://github.com/jervismo714/poker/releases/tag/cotrain-data) is unchanged.
- **Rollback:** Revert this presentation patch and rebuild the dashboard, preserving the same-deal table, verified histories, and all score files.

### 2026-12-22: Six-hour R6 scoring cycle (built, not installed)

- **Changed and why:** `r6_cycle.py` takes a coherent six-seat copy while training continues, then draws 10,000 new deals, runs the private kit's scorer and independent verifier, and writes an aggregate-only outbox. The existing publisher copies a valid, append-only outbox to `dashboard/r6-cycle-scores.json`, shown on its own card. Nothing promotes a model. Units and owner prerequisites: `docs/vm-rollout-r6-cycle.md`; kit paths and approval files are only in the private runbook, and the units read the kit location from a VM-local env file and drop-in. Independent review fixes: run id drawn and saved only after the copy; verifier timeouts and errors count as attempts and keep the receipt; second attempt in the same slot when 2.5 h remain; profile free-space and spool limits enforced (retention 28 copies, 56 exports; over the cap the oldest finished copies go first, and receipts are never deleted); both publishers fingerprint the same files. Nothing was changed on the VM.
- **Verification:** `multiway-cfr/tests/test_r6_cycle.py` (fake kit) passes on Python 3.10 and 3.13; the dashboard tests show no failure that main lacks. The kit's real intake accepted a local backup copy of the trainer state. No full scorer run was made, and whether 10,000 deals fit the kit's 5000 s limit on the VM is unmeasured.
- **Rollback:** Revert this change; if installed, disable the units as in the rollout doc. Existing score cards and files are untouched.

### 2026-12-22: Repaired dashboard tests, Python CI, clearer labels and notes

- **Changed and why:** Nine dashboard-page tests failed on `main` (six could not import `r6_publish_verified`, three expected the pre-R6 page) and no workflow ran the Python tests. The tests now match the R6 page, and `python-tests` runs all three Python projects on every PR. The page no longer implies that CPU use or a fresh page means training is running, or that a version appears hourly. In `dashboard/stats.json`, services silent for 45 minutes move from `now_running` to `not_reporting`. `CLAUDE.md`, `README.md`, `docs/REVIEW-BRIEF.md` and this file no longer call R3/R4 current, the repo private, or the VM token-free. Role models in `AGENTS.md` and `.claude/agents/` follow Jervis's choice of Opus 5.6 (plan, review) and Sonnet 5.6 (code). No score, model, trainer, VM or Advisor change.
- **Verification:** On Python 3.10: multiway-cfr 396 passed, holdem-cfr 17 passed, kuhn-cfr 5 passed. CI also covers 3.12.
- **Rollback:** Revert the PR; the next dashboard publish rebuilds the previous page.

### 2026-12-22: Six-hour R6 scoring cycle installed, timer on

- **Changed and why:** With Jervis's typed approval, installed the cycle on the VM and turned on `r6-cycle.timer` (00/06/12/18 UTC). It scores a live copy while training continues and publishes every completed score through the existing dashboard publisher. No promotion. The signed receiver stays off.
- **Verification:** One manual full run: `cycle: ok` in 39 min 34 s, on [main](https://github.com/jervismo714/poker/blob/main/dashboard/r6-cycle-scores.json) and the [dashboard](https://jervismo714.github.io/poker/dashboard/#r6-cycle). At 2,379,700 traversals per seat: current R6 +14.11 (95% +5.57 to +22.64), frozen R6-A +24.61 (+16.22 to +33.01), paired difference -10.51 (-18.20 to -2.82). Trainer stayed on the same process, about 3% slower. New deals are checked only against the cycle's registry, the pilot set and the speed-test set, not the Same 1,000 Deals or the older 417,293 layouts. An unattended timer run had not happened yet when this was written.
- **Rollback:** `sudo systemctl disable --now r6-cycle.timer`; full removal is in `docs/vm-rollout-r6-cycle.md`.
- **Follow-up in the same change:** the first published row showed its time in UTC, which broke the page rule (and `test_static_page_lists_machines`) that times are in Paris and Singapore. The row now uses both zones. The script copy on the VM must be refreshed to match, or its page check reports a mismatch; scoring and publishing are not affected.

### 2026-12-30: Short plain-English dashboard front page

- **Changed and why:** Jervis asked for an up-to-date dashboard that is simple to understand. [The front page](https://jervismo714.github.io/poker/dashboard/) now shows only the six-hour R6 scores against the +15 goal, what is running, and three recent practice tests from `dashboard/experiments.json` (kept by hand). The earlier long page is unchanged at [details.html](https://jervismo714.github.io/poker/dashboard/details.html). No score, model, trainer, VM or Advisor change; the [score-history release](https://github.com/jervismo714/poker/releases/tag/cotrain-data) is untouched.
- **Verification:** Dashboard and R6 cycle tests pass; the page was rendered at desktop and phone widths.
- **Rollback:** Revert the PR; the next dashboard publish rebuilds the previous page.

### 2026-12-30: Strong-mix practice test result on the dashboard

- **Changed and why:** `dashboard/experiments.json` gains the finished strong-mix test (80% self-play, 10% accurate Rules+EV copy, 10% trained attackers), and its expired "now" note is cleared. In bb/100, strong mix vs self-play only: Rules+EV +29.2 vs +6.8; a new trained attacker won 101.9 vs 39.5. It missed its preset rule of being harder to beat than self-play only, so it was not promoted. The usual R6 trainer was paused for the test and is running again. Aggregate scores only; no model, trainer or VM file is in this change.
- **Verification:** `tests/test_simple_page.py` passes and the JSON parses.
- **Rollback:** Revert the PR; the next dashboard publish restores the previous rows.

### 2027-01-01: River search test started

- **Changed and why:** The `now` note in `dashboard/experiments.json` says that a river search test is running on the VM and the usual R6 trainer is paused for it (approved by Jervis; the trainer restarts by itself when the test ends). The note expires on 2 January at 15:57 UTC. No score, model or trainer change is in this PR.
- **Verification:** `tests/test_simple_page.py` passes and the JSON parses.
- **Rollback:** Revert the PR; the next dashboard publish removes the note.
