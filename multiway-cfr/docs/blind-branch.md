# Is the 3-player bot's blind re-raise worth it? (branch replay, audit, a TAG that fights back)

Offline evaluation only: nothing here trains, changes a run or changes what the bot plays.

## Branch replay (`branch.py`)

At the bot's first decision in the small blind facing a button open to 3bb (history `s`), and in the big blind after
the small blind folded (`sf`), each hand is played once per legal action: fold, call, small re-raise (to about 6bb),
large re-raise (to about 13bb). Everybody, the bot included, plays on normally after the branch.

- **Same cards, same draws.** The whole board is dealt up front. Every random choice (the bot sampling a mixed row,
  all-in settling, the board-luck correction) is seeded from the deal and the betting history, never from one running
  generator, so a branch with more decisions does not shift another branch's draws.
- **No hindsight.** The bot's value at the spot is its stored mix `V = sum p(a) Q(a)`; `Q(a) - V` is what always
  taking `a` there would change. Nothing is chosen per runout. A per hand-group choice made on one half of the deals
  is scored on the other half (`holdout`).
- **Units.** bb per eligible decision, and the same change over every hand the bot plays (bb/100, 3 hands per deal,
  the scores' unit). Each comes with its paired standard error and the number of spots.
- **Fresh deals.** Seeded apart from the scorer's deals (`branch.SEED`).
- **Hidden cards.** Tests swap the other players' cards and check that no policy changes its answer.

```
python -m multiway_cfr.branch --champion champion.pkl.xz --strategy frozen.pkl.xz --table tag --deals 3000
```

`--table` picks the other two players: `tag`, `counter` (below), `rules` (rules + EV), `lag`, `pool`. A frozen
bot is a workdir's `strategy.pkl` copied aside: the scorer rewrites it at the start of every score.

Reading it: a re-raise that pays against the TAG and the LAG but loses against the TAG that fights back and against
rules + EV is an opponent-specific exploit; one that loses against all of them is a costly habit.

One weakness: after a branch the bot plays on with its own rows, and after an answer it rarely gives (a small-blind
call, say) those rows saw little training, which can make the rare answers look worse than they are.

## TAG that fights back (`styles.CounterTag`)

The TAG regular, except that an opener re-raised by a blind continues with 80% of its opening range against a small
re-raise and 57% against a large one (the TAG: about 43%), and re-raises 20% of it for value. Opening ranges and
everything else are the TAG's. `exploit.py --counter-deals N` adds it as a reported score on the TAG score's deals
(`counter_mean`), off by default and not a run setting.

## Score audit (`audit.py`)

On the scorer's own deals and seeds: every replay nets to zero (raw and luck-adjusted), the audit's total equals
`hybrid.gains_adjusted`, a rule table scores exactly 0 against itself, and the score splits by seat, by who made the
bot's decisions (learned rows, the champion's rows, the fallback, the no-row equity fallback), by blind re-raises and
by the biggest pots. The 3-player rules + EV score is a different measure (subject against two fillers in each
direction, the two directions on different deals, on a 1.5x scale), so it is not on the same scale as the TAG, LAG
and mixed-table duplicate scores.
