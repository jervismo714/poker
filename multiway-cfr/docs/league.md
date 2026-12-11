# Rotating-opponent league

Plain MCCFR trains every seat against the learner's own current strategy. A league replaces the two opponents of a
traversal, with some probability, by a member of a small pool, so the learner meets other styles than itself.

## Pool
- **anchor**: the rules + EV model, played from the warm-start prior table (`--warm-start`); spots the table lacks use the smooth equity rule.
  The anchor is the opponent the benchmark scores against, so training against it is the fastest way to exploit it.
- **snapshots**: the average strategy of this run at earlier rounds, the last `K` kept (`--league K`). Taken every
  `--league-snapshot-rounds` merge rounds (default 5) and once at start-up when resuming a checkpoint. A snapshot holds
  float32 probabilities only (4 bytes per action slot, about 40 MB per million infosets; each snapshot adds roughly half the live strategy array again, so K snapshots cost about K/2 extra of it: check RAM headroom before using K=3 on the Oracle), shared copy-on-write with the
  forked workers. Nodes created after a snapshot are played by the live strategy.

## Rules of play
- Each traversal draws once: with probability `--league-self-share` (default 0.5) it is ordinary self-play;
  otherwise each opponent seat gets a pool member (the two seats may differ).
- Against a pool member only the traverser's regrets change. The member's nodes are read, never written, so
  the **average strategy only accumulates in the self-play share**. Self-share 0 therefore freezes the average: use it only for experiments.
- `--league-policy round-robin` hands the two opponent seats consecutive pool members from a random starting point (so every member visits every seat, and the seats differ when the pool has two or more members). `weighted` picks members in proportion to
  `exp(-score / 2)` where score is the learner's decayed mean result (bb per traversal) against that member, so the
  hardest opponent is met most; 20% of draws stay uniform, and weights stay uniform until a member has 30 samples.
- Cost per iteration: measured 4-12% fewer iterations per 4-minute step than warm-only (snapshot builds in the parent, plus the anchor's equity fallback), so it is near-flat, not free. A pool decision is a hash lookup (snapshot) or a dict lookup (anchor) with no regret or strategy update.
  The anchor's equity fallback costs about one cached EHS per decision outside the prior table.
- Snapshots are not written to the checkpoint. Resuming rebuilds the pool from the loaded table.

## Flags
    python -m multiway_cfr.train --players 3 --warm-start ev-prior.json.gz --league 3 \
        [--league-policy round-robin|weighted] [--league-self-share 0.5] [--league-snapshot-rounds 5] [--league-no-anchor]
Each merge round prints the learner's mean result against every pool member.

## Curve
    python scripts/warm_curve.py --prior ev-prior.json.gz --streams warm,league --league-args "--league 3" --steps 6 --minutes 4
Streams whose name starts with `league` train with the prior plus `--league-args`; scoring is the usual `tools/bot-vs-rules.js` run.

## Result (2026-12-10, sandbox, one seed, 4 workers, 30k-hand prior, regret 30,000 / strategy 150, 1,200 deals per point)
Bot minus rules + EV, bb/100 (95% range about ±60). League = `--league 3 --league-snapshot-rounds 2`, round-robin, self-share 0.5. Training was
4-minute steps resumed from the checkpoint, so the two streams reach slightly different iteration counts (the league ran 4-12% fewer per step because snapshots and anchor lookups are not free).

| step | warm iters | warm | league iters | league |
|---|---|---|---|---|
| 1 | 35.5k | -119 | 34.4k | -111 |
| 2 | 86.6k | -119 | 79.5k | -86 |
| 3 | 138k | -80 | 125k | -64 |
| 4 | 190k | -106 | 171k | -50 |
| 5 | 242k | -71 | 216k | -58 |
| 6 | 292k | -52 | 260k | -39 |

The league is ahead at every step (mean gap about 28 bb/100, despite fewer iterations), but each point carries ±30 standard error and this is one seed,
so treat it as a consistent lean rather than a proven gain. Neither stream is above the EV model yet. Not tried: the weighted policy, other self-shares, larger K.

## Exploit opponents (`--league-exploit`)

Adds scripted `station` (never folds), `nit` (top-of-range only, folds to bets unless strong) and `maniac` (raises ~60%, never folds) to the pool after the snapshots (`bots.exploit_bots`). They are read-only like every member; the average strategy still grows only in self-play traversals, so the table is not trained to be a station-beater everywhere, but the regrets learn to value-bet callers and fold to nits. Use together with `--warm-start` and `--league K` in a fresh run; promote only if it beats the champion and the rules+EV anchor.

Mix: `--league-scripted-share` (default 0.5) of traversals draw each opponent seat independently from the personas; with `--league-exploit` self-play defaults to 0.3 and the rest is anchor/snapshots. The station folds weak hands to big bets (~30-65%) and the maniac gives up total air to postflop bets (40%).
