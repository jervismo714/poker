# Luck-adjusted scores and the league field

Two opt-in options for the exploit trainer (`multiway_cfr.exploit`) and the table evaluator
(`multiway_cfr.table_eval`). Both are off by default, so a running trainer behaves the same until its unit
gains the flags.

## `--luck-samples N`: take board luck out of the scores

The duplicate scores already cancel hole-card luck: every deal is replayed with the same cards, once with the
baseline in every seat and once per seat with the bot. What is left is board luck on the hands where the bot plays
differently: it bets, gets called, and the river decides.

With `--luck-samples 200`, every time board cards fall with two or more players in, each of them is charged the
change in pot equity those cards brought (pot × (equity after − equity before), with the pot and the players as
they stand when the cards fall, and every dealt hole card dead). This is a control variate in the spirit of
AIVAT, with all-in equity as the value estimate. Given everything before the cards, the charge averages exactly
zero over the cards that could fall, so the adjusted score has the same expectation as the raw one whatever the
bots do; it only removes the swing from who the board favoured. Identical play gets identical charges, so the
duplicate comparison still cancels exactly.

- The adjusted figures go in `mean`/`se` (and `tag_mean`/`tag_se`, `pool_mean`/`pool_se`), the raw ones in
  `raw_mean`/`raw_se` beside them. Promotion uses the adjusted ones.
- It applies to the duplicate scores: rules + EV at a bigger table, the BlackRain regulars and the mixed table, at
  any size. The 3-player rules + EV head-to-head score is unchanged, and its benchmark key does not change.
- At bigger tables the benchmark key gains `|luckN`, so the field is re-scored once the same way.
- Measured on the 3-max champion's hybrid at 9 seats (TAG base, 500 deals): rules + EV +26.9 ± 13.6 raw,
  +32.1 ± 11.1 adjusted; regulars +12.5 ± 5.1 raw, +9.5 ± 4.1 adjusted. On rule-bot tables at 6 seats the
  error bars shrank by 17-21%. About a fifth smaller error bars is about a third fewer deals for the same
  precision. The equity work is small next to the rules + EV calls.
- Limits: it only removes board luck. The spread from the bot's own different lines (it bluffs, the baseline
  doesn't) stays, and so does the luck of which hands the opponents hold. Full AIVAT would also correct the bot's
  own sampled actions and need a value estimate for every spot, which this code doesn't have.

## `--league N`: train against past versions, not only the latest

With `--promote`, the field seats normally play the latest promoted bot. A new version can then learn to beat that
one bot in a way that loses to an older version or to the champion (like co-training pool v34, −13 against v33).

With `--league 4`, each promotion also keeps a copy in `league/vN.pkl` in the workdir (the newest 4), and the
field seats play a league: for each seat of each deal one of the champion and those promoted bots, picked from the
cards. A field promoted before the league was switched on joins it at start. Rules + EV, the regulars and the
mixed table keep their own shares (`--rules-share`, `--tag-share`, `--pool-share`); the league plays the rest.

- Each member is the champion plus that version's learned rows, so memory grows by the learned rows only.
- The trainers reload the league whenever a promotion changes the field, as before.
- Promotion still compares a new version with the latest field's score, not with every member.

## Turning them on

```
python3 scripts/exploit_unit.py "$UNIT" --opt luck-samples=200 --opt league=4 > /tmp/unit
```

Scores after `--luck-samples` are not comparable with raw scores from before; the raw ones stay in the history.
