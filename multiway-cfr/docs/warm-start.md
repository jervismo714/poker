# EV warm start

Training normally starts every infoset at uniform play. A warm start seeds new infosets with the advisor's rules + EV
model instead, so a run begins as a copy of that player and improves from there. It is a separate stream: it never
replaces the shared champion, and nothing here touches the Oracle pool.

## Pieces
- `poker-advisor/tools/ev-prior.js` plays random deals through the bot's 3-handed tree. At each decision it asks the rules + EV model
  (`tools/lib/rules-agent.js`, the same mapping `bot-vs-rules.js` uses) for its action and counts it against the infoset
  (seat, history, card bucket). The walk follows that action, or a random legal one with probability `--epsilon`
  (default 0.35), so off-path spots appear too. Output: `ev-prior.json.gz`. The EV model's Monte Carlo is not seeded, so two runs differ slightly.
- `multiway_cfr/warm_start.py` (`EVPrior`) writes a prior into each infoset when the solver creates it:
  `regret = scale * p`, `strategy_sum = k * iteration * p`. Spots the table has no row for get a smooth equity-versus-pot-odds
  rule (`equity_policy`) at half strength. The prior refuses a file built under another abstraction or game.
- `train.py --warm-start ev-prior.json.gz [--prior-regret 30000] [--prior-strategy 150]`. Parallel workers that create the
  same infoset in one round each seed it and the merge adds them, so such a node's prior is up to `workers` times stronger.
- `scripts/warm_curve.py` trains a warm and a cold stream in steps, scores each against the rules + EV model with
  `tools/bot-vs-rules.js`, and writes `curve.json` (`--publish dashboard/warm-curve.json` feeds the dashboard tile).

## Reading the numbers
`bot minus rules` is bb/100 for the bot compared with the rules agent on the same deals; 0 means as good as the EV model.
The abstraction pools many hands into one bucket and the bot plays a mixed strategy, so a pure copy of the prior stays a little
below 0. The prior's strength was tuned on 1.5-minute runs (cold -560, warm -75 to -100 bb/100, error about ±55).

## Build and run
    node poker-advisor/tools/ev-prior.js --hands 12000 --workers 4 --out ev-prior.json.gz   # about 4 minutes on 4 cores
    python -m multiway_cfr.train --players 3 --minutes 60 --workers 4 --warm-start ev-prior.json.gz --out runs/warm.pkl
    python scripts/warm_curve.py --prior ev-prior.json.gz --steps 6 --minutes 4 --out runs/warm-curve
Rebuild the prior whenever the abstraction signature, the game config or the EV model changes.

## Experiment results (2026-12-10, sandbox, same seeds, same deals for every stream, 1,200 deals per point)
Bot minus rules + EV model, bb/100, 95% range about ±65. The prior is 30k hands (28.5k infosets).

| run | ~40k iters | ~90-105k | ~160-183k |
|---|---|---|---|
| cold start | -299 | n/a | -172 |
| prior, regret 10k, strategy 30 | n/a | n/a | -107 |
| prior, regret 30k, strategy 150 (default) | n/a | -68 | -40 |
| same, no equity fallback (`--prior-fallback 0`) | -99 (67k) | -86 | -80 |

A stronger, longer-lived seed helps (-40 vs -172 cold) but no stream is above the EV model yet. The equity fallback helps rather than hurts (-40 vs -80). Blueprint misses (spots with no trained move, played as check/call) stay under 90 per point.

## Defaults and worker count
The defaults are the strongest setting tried (regret 30,000, strategy 150). A node that several parallel workers create in the same round is seeded by each and the merge adds the seeds, so the effective prior on such nodes grows with `--workers` and runs are not comparable across worker counts. Compare runs only at the same `--workers` (the experiments above used 4).

## Scoring noise
`bot-vs-rules.js` (used by `warm_curve.py`) cuts the spread of a score three ways, all unbiased: all-in-before-the-river hands are paid by equity; at every street the hero's equity after the cards dealt is compared with its average over the cards that could have come, and the difference (times 2.4 x the pot) is taken off the result; and the rules agent's answer for a spot is cached (`--cache-dir`), so it is identical whichever bot plays and repeat scores cost little. Together these cut the standard error about 20% at equal deals (49.5 to 39.7 at 300 deals, 23.2 to 18.2 at 1,500). The rest comes from deals: `warm_curve.py` now scores 8,000 per point, which gives about ±15 bb/100 at 95%. Compare treatments only on the same `--seed`.

## Purification at play time
Score a blueprint with `node poker-advisor/tools/bot-vs-rules.js --purify [threshold]` (or `warm_curve.py --purify T`): action
probabilities below the threshold are zeroed and the rest renormalised, which cuts the noise of CFR's tails. Off unless asked,
so older numbers stay comparable; a bare `--purify` uses 0.2 (`DEFAULT_PURIFY`). In Python, `StrategyAgent(purify_below=T)`.
Measured on the 144k-iteration warm-start blueprint with the low-variance harness, 8,000 deals, bb/100 bot minus rules + EV (±7): none -47.2, 0.1 -23.7, 0.15 -25.7, 0.2 -16.8, 0.3 -14.3. The rules agent is fixed, so larger thresholds (closer to always playing the top action) look better here than they would against an opponent that adapts; 0.2 is the default.

## Off-tree bet sizes
A bet the tree does not contain is read as one of the two bracketing tree sizes, picked at random with pseudo-harmonic weights
(`multiway_cfr/translation.py`; JS port `trained.translateRaise`), instead of snapping to the nearest. `adversaries.match_offtree(..., translation="nearest")`
gives the old reading. Against the scripted sizers (not adaptive) the two score alike: 144k-iteration blueprint, 16,000 hands each,
nearest +13.1 ± 8.8, harmonic +15.1 ± 8.9 bb/100. The gain is protection against an opponent who tunes sizes to the snap points.

## PokerBench solver seed (6-handed)
`multiway_cfr/pokerbench.py` turns [PokerBench](https://huggingface.co/datasets/RZ412/PokerBench) (Apache-2.0, solver-labelled 100 bb
six-handed spots: 60k preflop, 500k postflop heads-up) into a prior in the same file format, so `EVPrior` and `train.py --warm-start` need no change:

    python -m multiway_cfr.pokerbench build --preflop preflop_60k_train_set_game_scenario_information.csv \
        --postflop postflop_500k_train_set_game_scenario_information.csv --out pokerbench-prior.json.gz   # about 1 minute, 4 cores (add --players 3 for the three-max subset)
    python -m multiway_cfr.pokerbench check --prior pokerbench-prior.json.gz --preflop preflop_1k_test_set_game_scenario_information.csv
    python -m multiway_cfr.train --players 6 --minutes 60 --workers 4 --warm-start pokerbench-prior.json.gz --out runs/pb6.pkl

Each row's betting line is replayed through our tree (seats the line skips fold; real sizes become tree sizes as a share of the real pot,
a shove the tree lacks reads as its largest raise); the label is one vote for that action, split between the two bracketing sizes
for a bet. A solver raise at a node where the tree has no raise left counts as a call. Rows are dropped, with counts printed, when
the history leaves the tree (5-bets), the translated pot is more than `--max-pot-drift` (2x, either way) from the real one, or the hero would
have had to act earlier. Both drop rules are decided without looking at the label, so they do not tilt the action mix.
Full train set: 507,044 of 563,200 rows kept, 78,331 infosets in 6,809 histories. Held out (PokerBench test sets): the prior has a
row for 81% of mapped preflop spots and 96% of postflop ones; its top action equals the solver's in 94% and 77%.
Three-max (`--players 3`, the game the shared pool trains): keeps the hands where UTG, HJ and CO folded and BTN/SB/BB played, with the same
seats (button 0, small blind 1, big blind 2). Full train set: 191,231 rows kept, 21,478 infosets in 1,533 histories (held-out: row for 87% of
mapped preflop and 97% of postflop spots; top action equals the solver's in 95% and 79%). `train.py --players 3 --warm-start prior3.json.gz`
accepts it; `python cotrain.py run --warm-start pokerbench3.json.gz` passes it on (see "Shared pool" below).
Limits: 3 or 6 players; postflop is heads-up, so multiway postflop spots keep the equity fallback; labels are the solver's single
best action, so mixed spots show as the majority action; stacks are 100 bb. The effect on strength is not measured (the rules + EV
scorer is 3-handed); the number above is label agreement, not win rate.

## Shared pool (`cotrain run`)
`python cotrain.py run --warm-start PRIOR [--prior-regret N --prior-strategy N --prior-fallback S] [--league K]` hands the same flags to
`train.py` for the round. `PRIOR` is a local file or the name of an asset on the `cotrain-data` release (downloaded and cached). All
flags are off by default, so a plain `python cotrain.py` is unchanged.
A prior only seeds infosets a round creates. On the mature pool (millions of infosets, all already trained) that is a small share of
the nodes, so the effect is small; the seed matters most for a pool started fresh (`cotrain init` from a prior-seeded checkpoint).
Several machines that create the same new infoset in one round each add the prior, and the merge sums them.

## PokerBench vs EV seed (2026-12-10, sandbox, 3-max, 4 min per step, 4,000 deals per point, ±~12 at 95%)
Bot minus rules + EV model, bb/100. EV prior: 30k hands (28.4k infosets); PokerBench prior: `--players 3` (21.5k infosets); both at default strength.

| step | EV prior | PokerBench prior | cold |
|---|---|---|---|
| 1 (~20-27k iters) | -49 | -126 | -269 |
| 2 (~53-76k) | -59 | -92 | -189 |
| 3 (~98-129k) | -23 | -109 | -145 |
| 4 (~142-182k) | -41 | -65 | -127 |

The PokerBench seed beats cold at every step but stays behind the EV seed on this scorer. That scorer is the EV model itself, which the EV prior copies, so the
comparison favours it; PokerBench's value is solver-quality play the EV scorer cannot reward (label agreement above). Blueprint misses are far lower than cold (12 vs 143 at step 4).
