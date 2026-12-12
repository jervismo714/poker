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

## Version 3: tracker numbers that look like real players (12 Dec 2026)

A review of the dashboard's play statistics (999 hands per bot) found numbers
no real player of the style shows:

- TAG at 9 players called almost every flop bet (fold to a c-bet 6%, 2% at a
  TAG table) and reached showdown in 41-51% of the hands it saw a flop. A
  sound TAG folds to 40-50% of c-bets and goes to showdown 25-30% of the time.
  Cause: the call thresholds compared the bet with the pot including the bet,
  so a half-pot bet looked like a third and weak pairs, gutshots and overcards
  floated.
- LAG folded about 90% of its opens to a re-raise and was tighter than TAG at
  3 players (28/24 against 36/28), because it kept the old non-steal lines.
  A LAG plays 45-55% at 3 players, 20-25% at 9, and folds 50-55% to a re-raise.
- Nit c-bet only with strong hands (16%), folded 94% of its blinds to a steal
  and almost never re-raised; a real nit still c-bets about half the time and
  defends the big blind against a button steal.
- Calling station: right in spirit, but limped 33% everywhere and called river
  bets with no pair.
- Every style reached showdown 45-55% at 9 players: TAG floats plus a rules +
  EV table that rarely bets.

Version 3 (`blackrain.VERSION = 3`) rewrites the TAG and gives each style its
own numbers instead of its own code paths:

- Preflop by share of `ORDER`, not by hand lists: TAG opens about 11-13% from
  early seats, 15-19% middle, 26% cutoff (23% at 8 or 9 seats, see below),
  46% button, 44% small blind; LAG and nit scale these (`styles.py`). Re-raise and defend shares depend on the
  opener's seat and the defender's seat (`TAG_THREEBET`, `TAG_DEFEND`), shrink
  with the raise size and against callers (squeezes). An opener that is
  re-raised 4-bets about 10% and calls about 42% of its opening range.
- After the flop, thresholds use the price (`to_call / (pot + to_call)`):
  weak pairs and draws call a half-pot bet heads-up, give up on the turn
  without a price, and catch on the river mostly against one player who bet
  every street. C-bets: TAG about 70% heads-up with air on dry boards 35%,
  turn barrels, probes and stabs when the bettor checks.
- Every number is a class attribute (`continue_share`, `cbet_air`,
  `bluff_catch`, ...), so `LooseAggressive`, `Nit` and `CallingStation` only
  change numbers; the `steals` flag is gone.

Play statistics (VPIP / PFR / 3bet / c-bet / WTSD, 2,997 deals, each style at a
table of itself; main → version 3):

| Style | 3 players | 9 players |
|---|---|---|
| TAG | 36/28/11/82/40 → 38/29/11/71/24 | 17/11/4/73/50 → 16/13/5/68/30 |
| LAG | 26/23/11/88/31 → 52/38/20/81/22 | 20/16/11/78/37 → 20/15/8/76/28 |
| Nit | 9/9/2/26/35 → 23/18/8/57/21 | 9/7/1/36/47 → 12/9/2/48/25 |
| Calling station | 27/2/1/67/90 → 40/3/1/57/74 | 35/3/1/67/82 → 37/3/0/60/66 |

Fold to a c-bet: TAG 2-12% → 36-41%, LAG 8-18% → 34-41%. Fold to a re-raise:
LAG 88-90% → 52-54%, TAG 58% → 58-60%.

The dashboard's "raise-everything" bot (raises every hand preflop, bets the
flop once when checked to, then gives up), bb/100 against a table of each
style, 3,000 deals:

| Table | 3 players, main | 3 players, v3 | 9 players, main | 9 players, v3 |
|---|---|---|---|---|
| TAG | -55 ± 8 | -30 ± 8 | -80 ± 9 | -17 ± 8 |
| LAG | +91 | -110 | +18 | -79 |
| Nit | +116 | +40 ± 6 | +144 | +48 ± 7 |
| Calling station | -29 | -65 | -375 | -381 |

The nit still loses to it: folding most hands to a raise is what a nit does,
and stopping it would make the nit play like a TAG.

A bot that also bets the turn and river whenever checked to wins more against
version 3 than version 2 (TAG table: 3 players +34 ± 18 → +48 ± 18, 9 players
-16 ± 21 → +29 ± 17), because the TAG now folds weak pairs to a second and
third bet instead of calling down. Real regulars face the same trade-off; a
next step is a little more turn and river bluff-catching against one player
who has bet every street.

Scores against TAG, the pool and the styles are not comparable with version 2.
The first score under version 3 starts a new run on its own (`tag_version`).
At 9 players the exploit bot's untrained seats play the TAG (`--base tag`), so
its own play changes too. The rules + EV bot is unchanged, so scores against
it keep their meaning.

### Full-ring cutoff

At 8 or 9 seats the TAG's cutoff opens 23% of hands (`TAG_FULL_RING_OPEN`)
instead of 26%. The cut falls after QTo, so K9o and A5o fold there, as they did
before version 3; with the 3bb open a full-ring cutoff of 26% was loose for a
TAG. Cutoffs at 7 seats or fewer, the button, the blinds and the big blind's
raise over limpers keep `TAG_OPEN`. LAG, nit and calling station are unchanged.
`blackrain.VERSION` stays 3: the change moves one seat's range by about 3% of
hands, so it does not start a new run.

