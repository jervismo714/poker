# Review brief: the multiway poker bot project

This file is for an outside reviewer (a person or an AI) with no other context. Read it cold, then review the
project critically. It describes the goal, the code, the algorithm, the history and the current state, and ends
with the questions we most want challenged. Claims about results are quoted from the project's own records
(`CLAUDE.md`, `handoff.md`, the scoring history) and are background, not proof: check them against the code.

Snapshot: 15 December 2026. For anything newer, read `git log`, open PRs and `CLAUDE.md` "Current state: R6". R6 is
not described below: "current" in this file means 15 December (R4).

## 1. Goal and constraints

- **Goal:** a strong 6-max No-Limit Hold'em bot, trained offline with counterfactual regret minimization (CFR), that
  the owner studies (preflop charts, replayed spots, leak reports) before playing. The main line is 6 seats at 100 big
  blinds.
- **Offline only.** Training, scoring and post-session review. No live at-table advice, HUD or opponent reads for real
  games, and no bot is ever connected to a real-money or club site (`AGENTS.md` Safety).
- **No GPL code** from `pluribus-poker-AI` (or similar). Do not hardcode frequencies taken from outside reviews.
- **Hardware:** one Oracle Cloud ARM VM (aarch64, 2 cores, 12 GB, Ubuntu), CPython. Free tier; paid hardware has not
  been bought. A from-scratch retrain needs the owner's yes.
- **Out of scope for this review:** the Screen Advisor / mirror-advisor tooling (`poker-advisor/tools/mirror-advisor/`)
  and the owner's personal hand records. Neither is described here.

## 2. Repo map

| Path | What |
|---|---|
| `multiway-cfr/` | Python 3.10+. The main line. Engine, abstraction, MCCFR, the exploit trainer, opponents, scoring. |
| `multiway-cfr/src/multiway_cfr/exploit.py` | **The trainer in use** (about 1,350 lines): per-seat training against fixed opponents, hourly or 2-hourly scoring, promotion, history upload. Read its module docstring first. |
| `.../adversaries.py` | `Attacker`: the external-sampling CFR traversal itself (regret update, pruning, DCFR step, all-in runouts). |
| `.../game.py` | Engine: 3 to 9 players, equal 100 bb stacks reset every hand (no side pots), abstract bet menu. |
| `.../abstraction.py` | Card buckets. `abstraction.signature()` fingerprints them; checkpoints refuse a mismatch. |
| `.../coarse.py` | `--coarse-spots` keys (R4): postflop rows keyed by a summary of earlier streets. |
| `.../hybrid.py` | Plays a 3-handed strategy at bigger tables when the hand is folded to the button; also the duplicate scorer `gains_adjusted`. |
| `.../rules_bot.py` | "Rules + EV": the JavaScript advisor (`poker-advisor/src/core.js`) run as a bot through a `node` worker. The main benchmark opponent. |
| `.../rules_table.py` | Training-only lookup table of the rules + EV bot's earlier answers (speed). |
| `.../blackrain.py`, `.../styles.py` | Scripted opponents: BlackRain-style TAG, LAG, nit, calling station, `CounterTag`, `AggroStation`, `Shover`, `RealPool`, `Population`. |
| `.../sequential.py` | O'Brien-Fleming early stop for scores (`--sequential`, off in the current unit). |
| `.../runs.py` | Run labels (section 5). |
| `.../session_bot.py`, `hand_spots.py`, `leaks.py`, `review_chart.py` | Post-session tools: replay recorded hands through the bot, leak split vs the untrained base, preflop chart. |
| `.../train.py`, `mccfr.py`, `merge.py`, `table.py`, `checkpoint.py` | The older self-play blueprint trainer (3-handed) and its storage. Produced the "champion" file. |
| `multiway-cfr/scripts/exploit_unit.py` | Generates the systemd unit for the trainer from flags (units are never hand-edited). |
| `multiway-cfr/scripts/` | `monitor.py` (dashboard), `speed_bench.py`/`speed-test.sh`, `r4-test.sh`, `leak-compare.sh`, `session-bot.sh`, `hand-train.sh`. |
| `multiway-cfr/docs/` | Design notes: `6max-plan.md`, `luck-and-league.md`, `blackrain-tag.md`, `opponent-pool.md`, `replace-rules-ev.md`, `run-names.md`, `warm-start.md`, `bet-sizes.md`, ... |
| `docs/vm-rollout-*.md` | Step-by-step VM change scripts (with checks and rollback). |
| `poker-advisor/` | JavaScript rules + EV advisor (preflop charts, Monte Carlo equity, pot odds). Its `core.js` is the rules + EV opponent. |
| `dashboard/` | Static training dashboard, built from the scoring history. |
| `kuhn-cfr/`, `holdem-cfr/` | Finished side projects (vanilla CFR on Kuhn; heads-up MCCFR, -62 bb/100 vs Slumbot). |

Tests: `cd multiway-cfr && pip install -e ".[dev]" && python -m pytest` (about 360 test functions; some need `node`
for the rules + EV worker). Advisor: `cd poker-advisor && node --test tests/*.test.js`.

## 3. How the bot is built (verify each point in the code)

### 3.1 Game and abstraction

- **Game** (`game.py`): seats 0 = button, 1 = SB, 2 = BB, 3.. = early positions. Stacks 10,000 chips = 100 bb, equal
  and reset each hand, so there are no side pots. Actions: fold, call, two sized raises, all-in. Preflop sizes 0.5 and
  1.5 pot, but the first raise opens to 3 bb (+1 bb per limper). Postflop sizes 0.5 (`h`) and 1.0 (`p`) pot. Raise caps
  3 preflop, 2 per postflop street. Raises above 60% of the stack collapse to all-in; all-in is offered when the
  remaining stack is at most 2 pots. The whole deal is sampled up front (no chance nodes).
- **Card buckets** (`abstraction.py`): preflop lossless (169 classes). Postflop: EHS against one random hand
  (Monte Carlo, 24 to 32 samples from fixed decks), quantised into 5 buckets on flop and turn and 7 on the river,
  times a draw level (0/1/2, flop and turn only) times a 2-way texture flag (paired or 3+ suited = wet). So about 30
  buckets per flop/turn and 14 per river.
- **Infoset key** (exact, R1-R3): `"<seat>:<bucket>:<whole betting history>"`.
- **Coarse key** (R4, `coarse.py`, `--coarse-spots`): preflop stays exact. Postflop, each finished street is summarised
  as its bet/raise count (max 3) and who made the last one (self / other / nobody), plus players in hand, the seat's
  place among live players, pot class before the street (6/12/25/50/100 bb), the legal action labels, and the current
  street's actions exactly. Checkpoints record their key kind and refuse the other.

### 3.2 Training: per-seat best response against fixed opponents

`exploit.py` (class `Exploiter`, built on `adversaries.Attacker`):

- One process per trained seat runs **external-sampling MCCFR for that seat only**. Every other seat plays a fixed
  policy, chosen **per hand** from a mix (`pick_target`): the whole table is one opponent type for that hand. There is
  no self-play between learning seats; each seat's rows are keyed by its seat number, so nothing is merged.
- Regret update at the learner's node: `regret = max(regret + u - v, 0)` (CFR+ flooring). Strategy sum weighted by
  iteration x own reach (linear averaging), though the average is not what gets played (next point).
- **The played strategy is greedy**: for each row, the action with the largest (floored) regret (`Attacker.strategy`),
  justified as a best-response estimate against fixed opponents. A row is used only after `--min-visits` (30) visits
  and, with `--row-margin m`, only when the best regret leads the second by at least `m` x best.
- **The scored bot** = learned rows of all seats, overlaid on a base (`Overlay`): where no usable row exists the base
  plays. At 6 seats the base is `hybrid.Hybrid`: a 3-handed "champion" strategy (from the older self-play trainer)
  plays hands folded to the button, and everything else goes to the fallback, which is the BlackRain TAG in the
  current runs (`--base tag`).
- **Opponent mix (R3 and R4):** rules + EV 0.2, `RealPool` (an opponent built from the owner's pooled table stats,
  loose and limp-heavy) 0.3, BlackRain TAG 0.1, `AggroStation` 0.1, and 0.05 each for the mixed pool, LAG, `CounterTag`
  and `Shover`. The remaining share is the "field": the promoted bot, or a league of the champion and the last 4
  promoted bots (`--league 4`), one member picked per seat per deal.
- **Preference-CFR** (Ju et al. 2024): `--prefer-tag-preflop 2 --tag-preflop-slack 1` multiplies the TAG's preflop
  action's positive regret by 2 during traversal, and the played row takes the TAG's action unless another leads it by
  more than 1 bb per visit. Meant to stop a loose preflop that only beats over-folding scripts.
- **Seat groups:** `--seat-groups 0,5/1,2/3,4`: BTN+CO, then SB+BB, then UTG+HJ train for 60 minutes each in turn, so
  only 2 trainers plus the scorer share the 2 cores.
- **DCFR** (`--dcfr`, on): at each save (every 10 minutes), positive regrets x `t^1.5/(t^1.5+1)`, strategy sums x
  `(t/(t+1))^2`, `t` = number of saves. With CFR+ flooring the negative-regret factor has nothing to act on.
- **Pruning** (`--prune`, Pluribus-style) and `--regret-decay` exist but are not in the current unit.
- **Runouts** (`--runouts 32`, R4): a hand that ends all-in before the river is valued as the average over 32 random
  boards (exact when one card is left), instead of the single dealt board.
- **Rules table** (`--rules-table`, on, training only): rules + EV answers are taken from a cache of the bot's own
  earlier answers once a key has 8 answers that agree 90%. Training also runs rules + EV with 300 Monte Carlo draws;
  scoring always uses the real bot with 1,500.

### 3.3 Scoring

- **Duplicate, luck-adjusted, bb/100.** For each deal (fixed seeds, the same deals every score) the table is played
  once with the opponent type in every seat, then once per seat with the bot in that seat; the score is the bot's
  result minus the opponent's own result in the same seat (`hybrid.gains_adjusted`). `--luck-samples 200` replaces
  board luck with equity (raw kept as `raw_mean`). All-ins are settled by equity over 32 runouts.
- **Scores per version:** `mean` (vs rules + EV, 2,500 deals), `tag_`, `lag_`, `pool_`, `counter_`, `aggro_`,
  `shover_`, `real_` (1,000 to 2,500 deals each), `replay_` (the bot replayed on a fixed file of the owner's recorded
  hands, bot minus owner; the file is on the VM only), play stats (VPIP, PFR, 3-bet, by position), `own_share` (share
  of decisions made by learned rows).
- **Headline** scores are rules + EV, real tables and replay; the scripted bots are reference only (a habit can farm
  them).
- **Field score:** the untrained base (promoted field, or champion hybrid + TAG fallback) scored the same way and
  cached per benchmark (`field-score.json`). In 6人-R3 the field scored about +72.9 vs rules + EV.
- **Promotion** (`--promote`): R3 promotes when `mean` beats the field's score by 2 combined standard errors and is
  itself > 2 SE above zero (`should_promote`). R4 uses `--promote-on mix`: the training-share-weighted average of the
  side scores (`mix_score`, scores treated as independent) must beat the field's own mix by 2 combined SE
  (`should_promote_mix`). Both also need `--promote-guard aggro,real`: no clear drop vs the last promoted version on
  those two scores. A promoted bot becomes `field.pkl` and joins the league.
- **Sequential stopping** (`sequential.py`) exists but is not in the unit.

### 3.4 Naming

Every scored version is labelled 桌型-第幾輪-第幾版 (table-run-version), for example `6人-R3-v14`: 6-seat table, run 3,
version 14 (`runs.py`, `multiway-cfr/docs/run-names.md`). A change in run settings starts a new run.

## 4. History and results (quoted from the project's records)

- **Before 6-max:** a 3-handed self-play blueprint (the champion), then exploit training at 3 and 9 seats. Examples
  (12 Dec): 9人-R2-v3 vs rules + EV +42.9 ± 7.0; 3人-R2-v5 +97.7 ± 13.8. River-only search (PR #114) was +34.4 vs
  itself but -13.0 vs rules + EV at 9 seats, so it was left unmerged.
- **6人-R1, R2** (warm start from the 9-seat run): R1-v4 rules +59, TAG +357, LAG +370, aggro station -442, VPIP 91%
  (far too loose: it farmed over-folding scripts).
- **6人-R3** (from 14 Dec 21:01 UTC): added the real-table opponent (0.3), TAG preflop preference, promotion guard.
  - R3-v2: rules +54, real +98, aggro -169, TAG +220, VPIP 55%.
  - R3-v10: rules +29, TAG +115, LAG +158, station -15, all-in (shover) -43, real +77, replay -48, VPIP 32.
  - R3-v14: rules -6, TAG +69, LAG +90, station +43, all-in -52, real +80, replay -21, VPIP 22.
  - **Nothing was promoted in R3.** Promotion needs roughly +95 vs rules + EV (field +72.9 plus 2 SE), while the
    training mix put only 0.2 on rules + EV. Note the trained versions score *below* the untrained base vs rules + EV.
- **Speed work (15 Dec):** the rules + EV bot (node worker, Monte Carlo) took about 93% of training time. With
  `--rules-table` and `--dcfr` the VM went from 22-26 to 126-201 traversals/s per seat. PyPy was tested: about 19%
  faster, not adopted (owner chose to stay on CPython).
- **Audit (15 Dec), items chosen 1-4 (PR #169):**
  1. coarse spot keys (more visits per row; needed a from-zero restart of the 6-max layer),
  2. promote on the training mix instead of rules + EV alone,
  3. less noise: visit bar plus `--row-margin`, and all-in runouts (a zero-variance chance baseline in the VR-MCCFR
     sense),
  4. speed pack (memos in EHS and the TAG bot; local test +29%).
  Item 5, sharper hand buckets (a full retrain), was not chosen.
- **6人-R4** started on the VM on 15 Dec at 12:25 Paris time with `--coarse-spots --runouts 32 --row-margin 0.2
  --promote-on mix --score-minutes 120` on top of the R3 flags. The 6-max learned rows restarted from zero; the
  promoted field, league, history and rules tables were kept; R3 is backed up on the VM. 5-minute VM test: R4 10.3
  visits per spot vs R3 3.0, but 116 vs 137 traversals/s (about 15% slower, runouts cost). The owner chose to keep
  runouts at 32. Early R4 scores are expected to dip for about a day while rows reach 30 visits.

## 5. Known weaknesses (the project's own list)

- Preflop too loose in earlier runs (wins vs over-folding scripts, loses at real tables); R3 tightened it to VPIP 22.
- Historic leaks: blind 3-bet far too often, folds to 3-bets too much, folds about 70% to a half-pot bet.
- Trained rows lose ground vs rules + EV compared with the untrained base (R3-v14 -6 vs field +72.9).
- Scripted opponents are crude; `RealPool` is built from a few hundred of the owner's hands.
- No exploitability measure; CFR has no convergence guarantee with 3+ players, and per-seat best responses against
  fixed opponents are not an equilibrium.
- Coarse buckets (30 per postflop street; Pluribus used 200) and a 2-size postflop bet menu.
- Rules + EV is the main benchmark but is itself the owner's own advisor, so beating it is a narrow test.

## 6. Open PRs and open questions

Open PRs (left open on purpose): #114 river search (off by default, measured worse vs rules + EV), #87 cotrain
warm-start wiring, #85 hybrid reporting, #76 LCFR + pruning (draft, measured worse), #54 edge research, #50 advisor
value thresholds.

Open questions:
- Will R4's promote-on-mix ever promote, and is that the right target?
- Should the rules + EV share rise, or should the headline score change?
- Item 5 (sharper buckets, full retrain): worth it on 2 cores?
- Range narrowing for rules + EV, a 1/3-pot bet, dropping the small 3-bet: all need a retrain.

## 7. What we want you to check

Please be specific: file, function, line, and what you would change. Rank findings by expected effect on real-table
win rate.

1. **CFR update correctness** (`adversaries.Attacker._traverse`, `Exploiter`): the external-sampling regret update,
   CFR+ flooring, linear averaging with own reach, pruning (does skipping change values or regrets wrongly?), the DCFR
   step applied per save rather than per iteration, and Preference-CFR biasing the traversal strategy.
2. **Greedy play from floored regrets.** Is argmax of CFR+ regret a sound best-response estimator against fixed, noisy
   opponents, compared with average action values? Values at earlier nodes are computed assuming the learner's own
   regret-matching mix downstream, but the deployed bot plays greedy rows downstream and the base wherever a row has
   under 30 visits. How big is that mismatch, and is `--row-margin` (relative to the best regret) the right test?
3. **Overlay consistency.** Learned rows sit on a base (3-handed champion hybrid + TAG fallback). Does mixing rows that
   assumed one downstream policy with a different played policy explain why trained versions score below the base?
4. **Evaluation statistics.** Fixed scoring deals reused for every version and every promotion test (selection bias,
   winner's curse); repeated looks at the promotion test with no multiplicity correction; `mix_score` treating side
   scores as independent; standard errors of duplicate gains; whether 1,000 to 2,500 deals per score are enough;
   whether the luck adjustment is unbiased.
5. **Overfitting to the opponent mix.** One opponent type per hand in training and scoring (whole table of TAGs, etc.)
   vs real mixed tables; the 30% `RealPool` share built from few hands; the bot never meets itself except through
   the promoted field.
6. **Train/score mismatch.** Training uses rules + EV with 300 draws plus a cached lookup table; scoring uses the real
   bot with 1,500. Could the bot learn quirks of the cheap version?
7. **Promotion criteria.** Promote on rules alone (R3) vs on the training mix (R4) vs on the guard scores. Is the 2-SE
   bar right? Can a bot be promoted for the wrong reason, or never at all?
8. **Abstraction choices.** EHS vs one random hand in multiway pots, 5/5/7 buckets with 24-32 samples, texture flag,
   the coarse key (what does it merge that should stay apart?), 2 postflop sizes, raise caps, no side pots, equal
   100 bb stacks.
9. **Speed on 2 ARM cores.** Where time goes (profile: rules + EV ~40%, TAG bot ~17%, EHS ~12%, runouts ~10%,
   engine ~15%), what else is cheap to win (a TAG lookup table, compiled engine, vectorised evaluation), and whether
   runouts 32 is worth its cost.
10. **Simplification.** `exploit.py` has many flags and opponents added over a few days. What can be removed without
    loss, and what is dead code?

Report format suggestion: a ranked list of findings (bug / statistics / design / speed), each with evidence and a
concrete fix, then the three changes you would make first.
