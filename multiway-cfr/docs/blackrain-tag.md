# BlackRain-style regular and exploit promotion

## Why

The exploit trainer only ever faced the rules + EV bot and the champion (through
the hybrid at 9 seats). Neither plays like the tight-aggressive regulars that
fill small-stakes tables, so the learned strategy never had to beat one.
The rules + EV bot's 3bb open and call EVs were also far too generous: almost
every button hand and most cutoff hands showed a profitable open.

## What changed

- `multiway_cfr/blackrain.py`: a rule bot built from small-stakes TAG advice.
  Opening ranges by position: early seats about 10% of hands, middle about 15%,
  cutoff about 20%, button about 28%; the blinds play like middle position.
  It opens to 3bb plus 1bb per limper, 3-bets premiums to 3x (wider against
  late openers, flats more against early ones), 4-bets AA/KK, c-bets half pot
  on dry boards and gives up on wet ones with nothing, raises top pair top
  kicker or better, calls with weaker pairs and draws, barrels scare cards
  sometimes and only triple barrels real value.
- `exploit.py --tag-share X`: that share of training hands is played against
  the regular, taken out of the field share (so `--tag-share 0` trains exactly
  as before). Each score adds `tag_mean`/`tag_se`: the learned strategy's edge
  over the base strategy in the same seat against regulars.
- `exploit.py --promote`: a scored version that beats the rules + EV bot by two
  standard errors, and beats the last promoted version (or v0) by two combined
  standard errors, is copied to `field.pkl`. The trainers reload it at their
  next save, so the field gets stronger over time. History entries record
  `field_version` and `promoted`. Before this the exploit run never promoted
  anything; only the 3-max co-training pool did.
- Advisor `core.js` (the rules + EV bot): open EV now assumes the blinds defend
  wider (BB 4x, BB vs SB 6x), blind stealers get 3-bet twice as often, offsuit
  hands realise less equity, and calling a raise accounts for squeezes from
  players behind and realises less out of position. 3bb opens with positive
  EV at 9 seats: button 95% to 39%, cutoff 62% to 26%, hijack 41% to 22%.
  Big blind calls of a 3bb open with positive EV: 44% to 19%.

Because the rules + EV benchmark changed, exploit scores from the first version
trained after this change are not directly comparable with earlier ones. The
abstraction is unchanged, so existing checkpoints still load.

## Sources

- BlackRain79 poker cheat sheet (PDF the owner supplied): ranges, 3-bet and
  flat rules, c-bet, barrel and value-bet rules.
- Upswing Poker, "The golden rule for low stakes cash": exploit rather than
  balance, fold speculative hands with loose players behind, size up value
  against sticky players, c-bet more against passive players.
- BlackRain79, "How to beat small stakes poker" (2020): about 15% full ring,
  20% 6-max, fewer hands early and in the blinds, more from cutoff and button.
- PokerNews, "Best poker opening ranges by position": used to check that the
  per-position tiers are in a normal range.

## Version 2: steals and the blinds (12 Dec 2026)

Version 1 used the full-table charts at every size: at 3 players the button
opened 28%, the small blind 15%, the big blind defended about 6% and an opener
folded 80% of hands to a re-raise. A test bot that raises every hand preflop,
bets the flop once and gives up beat it by +103 bb/100 at 3 players and +66 at
9, and the 3-player exploit bot learned to play 89% of hands.

Version 2 (`blackrain.VERSION`) adds the lines a regular uses in steal spots,
from one ordering of all 169 hands (`ORDER`, heads-up equity with suited hands
and connectors moved up a little):

- Folded round to it: raise about 40% on the button, 45% in the small blind.
- The big blind defends about 55% against a small-blind raise, 42% against the
  button and 28% against the cutoff; the small blind about 18% against the
  button. Both re-raise about 12% against a button or small-blind steal.
- A stealer that is re-raised 4-bets the top 3.5% and calls the top 18-20%
  (10% from the cutoff) instead of folding 80%.
- Heads-up after the flop: call a small bet with bottom pair, a gutshot or
  overcards, semi-bluff raise a draw 30% of the time, bet when the player who
  bet the last street checks (always with a pair or draw, otherwise half the
  time on the turn and a third on the river), call a half-pot turn bet with
  bottom pair and a half-pot river bet with middle pair (bottom pair only after
  three barrels).

The early and middle seats keep the cheat sheet's charts. LAG, nit and calling
station (`styles.py`) keep their own lines (`steals = False`).

Results (duplicate against a table of TAG bots, luck-adjusted, bb/100, the gain
of the named bot over a TAG in its seat; same seeds old and new):

| Bot | 3 players, v1 | 3 players, v2 | 9 players, v1 | 9 players, v2 |
|---|---|---|---|---|
| Raises every hand, bets the flop once, then gives up | +103 ± 5 | -66 ± 13 | +66 ± 11 | -109 ± 14 |
| Raises every hand, bets every street when checked to | +92 ± 11 | -30 ± 27 | +31 ± 25 | -37 ± 30 |
| Raises and re-raises every chance | -182 ± 56 | -416 ± 78 | -1029 ± 99 | -1112 ± 103 |
| Calls everything | -552 ± 44 | -630 ± 45 | -1656 ± 90 | -1676 ± 90 |
| 3-player champion (`exploit-strategy.pkl.xz`; at 9 the hybrid on a TAG base) | +69 ± 11 | +82 ± 15 | +9 ± 2 | +9 ± 3 |

Play statistics against TAG tables (VPIP / PFR, 3,000 deals):
3 players 16/14 → 36/28, 6 players 16/12 → 22/16, 9 players 13/9 → 17/11;
fold to a re-raise 80% → 58%; big blind VPIP at 3 players 6% → 28%.

The trained champion still beats version 2 by about as much as version 1: it
is a solver-trained strategy and version 2 is still a fixed rule bot. What
changed is that raising every hand no longer works against it.

Scores against version 2 are not comparable with scores against version 1.
`exploit.py` records `tag_version` in each score's settings, so the first score
under version 2 starts a new run (`9人-R3`, `3人-R3`) on its own.
