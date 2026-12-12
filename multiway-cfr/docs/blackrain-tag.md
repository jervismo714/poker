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
