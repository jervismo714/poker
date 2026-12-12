# Opponent pool, 10,000-deal scores, 3-max regulars and 7-seat scoring

## Why

The 9-seat exploit run scored about +20 against rules + EV but only +1 to +4
(± 6.5) against a table of BlackRain TAG regulars, and the 3-max run trained
only against rules + EV. A bot that beats one fixed opponent can still lose to
players who play differently.

## What changed

- `styles.py`: three more rule players built on the BlackRain TAG
  (`blackrain.py`): `LooseAggressive` (opens about 20% early to 40% on the
  button, light 3-bets, c-bets most flops, raises draws), `Nit` (about 10%,
  3-bets only AA/KK, never bluffs, folds weak pairs to bets) and
  `CallingStation` (limps about a third of hands, calls raises wide, bets only
  strong hands, calls down with any pair or draw). `Population` seats a random
  style in each seat of each deal.
- `exploit.py --pool-share X`: that share of training hands is played at such a
  mixed table; each score adds `pool_mean`/`pool_se` (duplicate gain over the
  player in the bot's seat). `--rules-share`, `--tag-share` and `--pool-share`
  must add up to at most 1; the rest is the field (champion or promoted bot).
- `--tag-deals` and `--pool-deals` size the rule-table scores apart from
  `--score-deals` (rules + EV). 10,000 TAG deals halve the TAG error bar.
- `--stats-deals N` (default 1000): each score also records how the bot plays
  at the rules + EV table (`playstats.py`): VPIP and PFR by position, 3-bet,
  fold to 3-bet, c-bet (heads-up and multiway), went to showdown, won at
  showdown. The dashboard's 9-player card shows them with the rule-table scores.
- Promotion fix: `--promote` never fired because the field's score was v0's
  from the history, taken before the rules + EV code changed (#108) and at a
  different noise level; v12 (+23.6 ± 5.3) missed v0 (+11.8 ± 2.9) by 0.2 bb/100
  of the two-error threshold. The field is now re-scored under the current
  benchmark (same deals, same `core.js` hash) whenever either changes and
  cached in `field-score.json`; entries record `bench`, `field_mean` and
  `score_minutes`.
- `--history NAME`: a run with its own history file uploads only that file, so a
  3-max run trained against regulars never replaces the bot the advisor ships
  (`exploit-strategy.pkl.xz` is uploaded only with the default 3-max history).
- `table_eval.py`: scores a bot trained at one size at a smaller table
  (`--players 7,9`). A 7-seat spot is replayed as the 9-seat spot in which UTG and
  UTG+1 folded (positions counted from the button), so the 9-seat learned spots
  and the hybrid are used unchanged. An approximation: real 7-seat ranges are a
  little wider. `--workers` splits the deals over processes (each starts its
  own node).
- `--base tag` (bigger tables only): the spots nothing was learned for and the
  3-player bot cannot play are played by the BlackRain TAG instead of rules +
  EV. Measured locally at 9 seats on 1,000 deals, the hybrid scored +37 ± 9
  bb/100 over rules + EV with the TAG base, against +17 ± 3 with the rules + EV
  base (2,500 deals). Rules + EV almost never 3-bets (1-3%) and c-bets about a
  quarter of flops, and those gaps filled every unlearned spot.
- `scripts/exploit_unit.py`: prints a systemd unit made from an existing one with
  options set or replaced (never duplicated), used for the VM changes below.

## Cost on the training VM (2 cores, trainers running)

Measured from the score timestamps: 2,500 deals at 9 seats take about 35 min
against rules + EV and about 19 min against regulars. So `--tag-deals 10000`
adds about 75 min, and `--pool-deals 2500` about 20 min. With
`--score-minutes 30` a 9-seat score lands about every 2.5 to 3 hours (it was
about every 2 hours). The 3-max scores are much cheaper.

## Comparability

The opponent mix changes what the trainer learns and the field is re-scored, so
9-seat scores after this change are not directly comparable with v12 and
earlier. Checkpoints still load (no abstraction change).
