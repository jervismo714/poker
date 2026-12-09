# 6-max training plan: what to port from Pluribus

Status: plan only. No training is started by this document.

## Source of the numbers

The `PokerBotAI/pluribus` repository is **not** Meta's code and has no abstraction to lift: it is a small, unfinished community port (a few commits, an untested solver, aimed at a real-money site, which our `AGENTS.md` forbids). Meta never released Pluribus. The public description is the Science 2019 paper's
[supplementary materials](https://noambrown.com/papers/19-Science-Superhuman_Supp.pdf) (Brown and Sandholm); every Pluribus number below comes from there.

## What Pluribus did (blueprint, 6 players)

| Part | Pluribus |
|---|---|
| Card abstraction | Preflop lossless (169 classes). Flop, turn and river: 200 buckets each, k-means on domain features. |
| Action abstraction | 1 to 14 raise sizes per decision point, as fractions of the pot, chosen by hand: finest on the first betting round, coarser on the second. On rounds 3 and 4 the first raise has at most three sizes (0.5x pot, 1x pot, all-in), later raises at most two (1x pot or all-in). |
| Size of the game | 664,845,654 action sequences, 413,507,309 reached in training. |
| Algorithm | External-sampling MCCFR; linear weighting early, then negative-regret pruning (95% of iterations skip actions far below zero regret, except on the last round). |
| Hardware | One 64-core node, under 0.5 TB RAM used. |
| Real-time search | Re-solves the subgame from round 2 on, with four continuation strategies at the leaves (28 cores, 128 GB). This is where much of the strength came from. |

## What we have (`multiway-cfr`)

- Preflop lossless (169 classes). Postflop buckets: EHS quantile (5 on flop and turn, 7 on river) x draw level (3, flop and turn only) x board texture (2) = **30 / 30 / 14** buckets.
- Raises: preflop `s`=0.5 and `l`=1.5 pot, postflop `h`=0.5 and `p`=1.0 pot, all-in when SPR <= 2; at most 3 / 2 raises per street.
- 3 to 9 players already supported by `Config`; 100 bb stacks reset every hand, as in Pluribus.
- ES-MCCFR with CFR+ flooring, linear averaging and regret-based pruning; checkpoints carry `abstraction.signature()`.

## Gaps, in the order I would close them

1. **Preflop action abstraction (cheapest, biggest effect on 6-max).** Pluribus is finest on round 1; we have two sizes. Add opens at about 2 / 2.5 / 3 bb and re-raise sizes per position, keep postflop at the 0.5 / 1.0 / all-in pattern we already match. Cost: tree size grows with each size, so do it first and measure.
2. **Bucket count and quality.** 30 / 30 / 14 versus 200. Go 30 -> 60 -> 100 per street (not straight to 200), swapping the hand-made EHS x draw x texture product for clustering on an equity histogram or potential-aware feature, as Pluribus's k-means does. Gate each step on infoset count and RAM per worker.
3. **Training schedule.** Compare our CFR+ flooring with Pluribus's linear weighting plus negative-regret pruning in a short A/B at equal compute; keep what exploits a fixed benchmark bot better. No convergence claim for 3+ players.
4. **Suit canonicalisation of postflop lookups** (speed only): cache EHS by suit-isomorphic (hole, board) to cut the cost of larger bucket counts. It changes no strategy.

## Not porting

- **Real-time subgame search.** Needs its own solver and about 28 cores; the advisor stays "blueprint plus rules fallback".
- **The PokerBotAI client/parser.** It targets a real-money site.

## Compatibility and rollout

- Any change above alters infoset keys: bump `ABSTRACTION_VERSION`, expect `signature()` to change, and treat old checkpoints and `poker-advisor/dist/blueprint.mwb.gz` as invalid until retrained and re-exported. The advisor's loader already refuses a signature mismatch.
- Steps 1 and 2 are separate PRs, each with a size estimate (infosets, bytes per worker) from a short dry run before any long training.

## Open questions

- What are the Oracle machine's cores and RAM? That sets how far steps 1 and 2 can go.
- Exactly 6 players, or 6-max with fewer players dealt in? (`Config` allows 3 to 9.)
