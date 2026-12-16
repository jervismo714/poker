# River search

`src/multiway_cfr/river_search.py` re-solves the river with exact hands instead of buckets, the way Pluribus
and Libratus search during play. It is an evaluation tool for now: nothing in training or the advisor uses it.

## How it works

1. **Ranges.** Replay the hand's public actions. For each pair of hole cards a remaining player could hold,
   multiply the 3-player blueprint's probability of every action that player took with that hand (its bucket at
   that street). Hands below 0.1% of the heaviest are dropped, and at most 400 are kept per player.
2. **Solve.** Build the river betting tree from the current spot with the game's own bet sizes and run
   discounted CFR (alpha 1.5, beta 0, gamma 2) over both ranges at once, with exact showdown ranks and card
   blockers (numpy matrices).
3. **Play.** Sample from the averaged strategy of the hand actually held.

Only heads-up rivers of the 3-player game are searched (two players left; at 9 seats, the hybrid's spots where
everyone before the button folded). Everything else plays as before.

## Speed and accuracy

On a typical river (about 100 to 400 hands a side, 39 tree nodes) 200 iterations take about 0.3 s and leave the
strategy within 0.1% of the pot of an exact equilibrium (`exploitability` in the module); 500 iterations reach
about 0.02%. Building the ranges adds 0.3 to 1 s, most of it bucketing. Measured on a 4-core x86 machine; the
2-core ARM VM will be slower.

## Results (12 Dec, the 3-player champion)

| Test | Search minus no search | Notes |
|---|---|---|
| 3-player, every seat the blueprint (`python -m multiway_cfr.river_search --deals 4000`) | **+34.4 ± 5.8** bb/100 | 745 searches; the opponents play exactly as the ranges assume |
| 9 seats vs rules + EV, TAG base, 1,000 deals paired, luck-adjusted | **−13.0 ± 3.6** | 72 deals changed |
| 9 seats vs BlackRain regulars, same | **−9.6 ± 3.1** | 61 deals changed |
| 9 seats vs regulars, ranges from the regulars' own play (`--river-ranges opponent`) | **−5.6 ± 2.6** | 51 deals changed |

So the search does what it should against opponents who play like the blueprint, and loses against the rule
bots. The 3-player champion was trained to exploit rules + EV, and its river play already takes advantage of
how these fixed bots bet and call. The search replaces that with near-equilibrium play: it assumes the
opponent's ranges are the blueprint's (wrong against rule bots) and that the opponent answers the search's bets
as well as possible (also wrong). Reading the ranges from the opponent's real policy only halves the loss, so
most of it comes from the second assumption.

## Limits

- Unsafe re-solving: the ranges are trusted as they are, so an opponent who knew the search could exploit it.
- Heads-up rivers of the 3-player game only; multiway rivers and the base bot's spots keep their old play.
- Needs numpy (`pip install numpy`, or `pip install -e .[search]`); the rest of the package does not.
- Against weak fixed opponents it costs bb/100, so it stays off unless asked for.

## Use

    python -m multiway_cfr.river_search --strategy champion.pkl.xz --deals 4000      # vs the blueprint itself
    python -m multiway_cfr.table_eval --champion champion.pkl.xz --trained-players 9 --players 9 \
        --deals 1000 --base tag --luck-samples 200 --river-search 200 [--river-ranges opponent]
