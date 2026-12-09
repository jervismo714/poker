# 6-max training plan: what to port from Pluribus

Status: plan only. No training is started by this document. Compute numbers below are from a short measured dry run.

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
3. **Training schedule.** A/B our CFR+ flooring against Pluribus's schedule at equal wall-clock: linear weighting for the first 400 minutes (discounting every 10 minutes), then negative-regret pruning from minute 200 (95% of iterations skip actions with regret below -300,000,000, except on the last round or terminal actions). Score both with `evaluate.match` against `bots.standard_bots` (bb/100 with its standard error, the same N hands and seeds for both) and keep the one that wins more; self-play must stay near 0. No convergence claim for 3+ players.
4. **Suit canonicalisation of postflop lookups** (speed only): cache EHS by suit-isomorphic (hole, board) to cut the cost of larger bucket counts. It changes no strategy.

## Compute budget (read this before planning any run)

Pluribus's blueprint took about 8 days on one 64-core node (roughly 12,400 core-hours) in optimised C++ and used under 0.5 TB of RAM. We are pure Python and the likely box is Oracle Always Free ARM (4 OCPU, 24 GB). That is three to four orders of magnitude less compute: **do not expect Pluribus strength**; the goal is a better 6-max blueprint than we have, not a Pluribus clone.

Measured dry run (current abstraction, 4 cores, 2 workers, about 2 minutes each):

| players | wall | iterations | infosets | checkpoint pickle |
|---|---|---|---|---|
| 3 | 2.1 min | 14,750 | 1,008,415 | 75 MB |
| 6 | 2.2 min | 8,900 | 2,441,739 | 177 MB |

Six players run about 1.65x slower per iteration and grow infosets about 2.4x faster, still climbing at about 0.8 M infosets a minute. They hit `train.py`'s default `--max-infosets 3_000_000` within minutes and `cloud/run_training.sh`'s 40 M cap well inside an overnight run, **before any abstraction change**. The pickle is about 73 bytes per infoset; the in-process Python dicts are several times that, so measure resident memory per million infosets in the first dry run on the Oracle box and set `--max-infosets` from it (24 GB total minus the OS and workers).

So every step below needs a stated ceiling (infosets and RAM) before it runs, and steps 1 and 2 together at 6 players may not fit in 24 GB at all. What to cut first, in order: keep postflop at 30 / 30 / 14 buckets for 6-max (skip step 2 there); then trim preflop sizes to two opens; then drop to 5 players. Step 4 (suit canonicalisation) is the only one that makes runs cheaper.

## Not porting

- **Real-time subgame search.** Needs its own solver and about 28 cores; the advisor stays "blueprint plus rules fallback".
- **The PokerBotAI client/parser.** It targets a real-money site.

## Compatibility and rollout

What the gate covers: `abstraction.signature()` hashes only the **card** abstraction constants (`ABSTRACTION_VERSION`, buckets, draw levels, samples, decks). The **action** abstraction lives in `Config`, which travels in the checkpoint and blueprint `cfg`; `merge` refuses a cfg mismatch and `poker-advisor/src/trained.js` replays with `header.cfg`. So changing only the sizes in `preflop_sizes` / `postflop_sizes` does not change `signature()`, and does not need to.

Per step, in the **same PR** so CI catches drift between Python and JS:

1. **Preflop sizes (step 1).** Fractions only: edit `Config` values, no JS logic change; regenerate the parity vectors. Opens "by position" is new logic, not new fractions (today sizes are pot fractions and position-independent): change the legal-action code in `game.py` **and** `Game` in `trained.js` (around lines 168-182), then regenerate vectors.
2. **Buckets (step 2).** Clustering replaces `postflop_bucket` outright. Ship the centroids and the feature definition in the blueprint header and mirror them in `makeAbstraction` in `trained.js`; fold the centroids into `signature()` (they are data, so they are not hashed automatically); bump `ABSTRACTION_VERSION` and `EXPECTED_ABSTRACTION`.
3. **Schedule (step 3) and canonicalisation (step 4).** Training-only; no JS change, no signature change.

Checklist for steps 1 and 2: Python change -> `signature()` / `cfg` change -> mirror in `trained.js` -> regenerate `tests/trained.test.js` vectors (pins `EXPECTED_ABSTRACTION` to Python, as in PR #5) -> fuzz to 0 mismatches -> retrain -> re-export `blueprint.mwb.gz`. Old checkpoints and the shipped blueprint are invalid after step 1 or 2 until retrained.

Also note: the advisor's trained-bot panel is 3-handed only (`applicability` requires 3 seats), so a 6-max blueprint does nothing in the advisor until the panel accepts 6 seats and a full 6-player line. That is a separate follow-up.

## Decisions and open questions

- **Exactly 6 players**, not "6-max with fewer dealt in": `Deal.random` always deals `players` hands, so other player counts would be separate blueprints.
- What are the Oracle machine's real cores and RAM? That sets the infoset ceiling above.
