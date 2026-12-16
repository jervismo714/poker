# Raising the 3-max bot's real win rate: next improvements (2026-12-09)

Scope: proposal only. No training runs started, no code changed.
Tags: **[code]** = read in this repo at `6f62b77`; **[recall]** = from the literature, not re-fetched this session; **[est]** = my estimate.
Builds on `/research/scaling-and-strength-research-1209.md` (project files). Assumes the leak-fix bundle already in flight (pseudo-harmonic translation, purification, Pluribus LCFR + pruning schedule) lands as planned; nothing below duplicates it.

## Where the bot stands, and what limits it

What the code does today **[code]**:

- **Game:** 3 players, equal 100bb stacks reset every hand. Preflop raises 0.5 and 1.5 pot; postflop 0.5 and 1.0 pot; all-in only at SPR <= 2 or when a size collapses. Max 3 raises preflop, 2 per postflop street.
- **Cards:** 169 preflop classes; postflop = EHS against **one** random hand (5 / 5 / 7 quantiles) x draw level x 2 textures, so 30 flop, 30 turn, **14 river** buckets. No memory of earlier-street buckets (imperfect recall).
- **Solver:** external-sampling MCCFR, CFR+ flooring, linear averaging, 90% pruning of zero-regret actions after 20k iterations.
- **Measurement:** the champion gate plays scripted bots (station, TAG, maniac, random) and 1 candidate vs 2 champions, with seats rotated on fixed deals. 2,000 deals give about 15 bb/100 per standard error.

Three things cap the real edge more than iteration count does:

1. **The yardstick is saturated.** +148.7 bb/100 against the scripted field is mostly stations and maniacs paying off. Those bots only use the bot's own bet sizes, so the gate cannot see off-tree leaks, and it cannot tell a robust bot from one that exploits rules-based play. A 15 bb/100 noise floor hides every gain smaller than about 30 bb/100.
2. **The river is nearly blind.** 14 river buckets put a set and top pair with a weak kicker in the same class on many boards. EHS against one random hand also overrates hands in 3-way pots. That is where the bot loses big pots to real players.
3. **The game is not the game people play.** It is always 100bb, equal stacks, with two sizes. Real 3-max and short-handed tables run 20-60bb, use 1/3-pot bets constantly, and overbet the river.

## Prioritized list

| # | Item | Changes | Edge gain | Cost (dev / compute / RAM) | Restart pool? |
|---|---|---|---|---|---|
| 1 | Sharper yardstick: lower-variance matches + best-response probe | evaluation | Indirect, but every later item needs it | 2-3 days / a few Oracle hours per probe / none | No |
| 2 | Finish compact merges (storage step 2) | infrastructure | None directly; lifts the ~2.8M pool cap | 3-5 days / none / frees ~2 GB per M infosets | No |
| 3 | Safe exploitation fine-tune (restricted Nash response) | exploitation, sampling | **Large** vs weak/loose players, bounded loss vs strong | 2-3 days / ~1 day of training from the champion / x1 | No (separate track) |
| 4 | Abstraction v2: multiway-aware, potential-aware buckets with more river resolution | abstraction | **Medium-large** (biggest on river) | ~1 week / full retrain / ~3-5x infosets | **Yes** |
| 5 | Action set v2: 1/3-pot bets and a river overbet | action set | Medium; also shrinks translation error | 2-3 days / bundled with #4 / ~1.5-2x infosets | **Yes** (bundle with #4) |
| 6 | Stack-depth blueprints (25bb and 50bb) | game config | **Large** in short-stack spots; zero on today's 100bb metric | 2-3 days / small trees, cheap / ~0.3-0.6x the 100bb tree each | New pools |
| 7 | Real-time river re-solve on the Mac when heads-up | search | **Large** on the river | 2-4 weeks / Mac CPU at play time / small | No |

Recommended order: 1 and 2 now (no restart, everything else depends on them). Then 3 and the 25bb pilot of 6 on the current abstraction. Then **one** restart that ships 4 and 5 together, so the pool pays the reset cost once. 7 is the stretch goal.

### 1. Sharper yardstick (do first)

- **What it changes.** (a) *All-in equity adjustment:* when every remaining player is all-in before the river, score the hand by the equity share of the pot instead of the dealt runout. This is the cheap part of AIVAT (Burch et al. 2018) **[recall]**, and it is unbiased because the runout is chance. (b) Raise the head-to-head deal count where RAM allows. (c) *Best-response probe:* freeze the champion in two seats and train only the third seat with the existing MCCFR (opponents play their fixed average strategy). The probe's win rate approximates how exploitable the champion is inside its own abstraction, which is the closest thing to "exploitability" a 3-player game gives us. (d) Add a scripted bot that bets **off-tree** sizes (1/3 pot, 2x pot) so translation leaks show up in the gate.
- **Expected gain.** No chips by itself. Variance reduction of a third or more is plausible **[est]** (AIVAT reported far more in HUNL **[recall]**). It turns the champion gate from "beats bots" into "is harder to exploit", which is what wins against real opponents.
- **References.** Papers only: Burch, Schmid, Moravčík, Morrill, Bowling, *AIVAT* (AAAI 2018); Lisý and Bowling, *Local Best Response* (AAAI 2017 workshop) as a later, cheaper probe **[recall]**. OpenSpiel (Apache-2.0) for exploitability tests on Kuhn and Leduc.
- **First step:** add an `allin_equity` scoring mode to `evaluate.play` and report the standard error with and without it on the current champion.

### 2. Finish compact merges (storage step 2)

- **What it changes.** `merge.py` and the cotrain merge still build classic dicts (~2.5 GB per million infosets, per `compact-storage.md`). The trainer is now ~100 B/infoset, so the merge, not training, sets the ~2.8M pool ceiling. Merge `NodeTable`s array-to-array instead.
- **Expected gain.** Nothing at today's abstraction (the 3-max tree is close to full). It is the prerequisite for #4, #5 and 6-max, all of which need tens of millions of infosets on 12 GB.
- **Cost.** 3-5 days. Keep the classic checkpoint format readable.
- **References.** Own `table.py`; slumbot2019 (MIT) for flat-array layout ideas.
- **First step:** write a test that merges two packed checkpoints and checks the result is float-identical to today's dict merge, then swap the implementation.

### 3. Safe exploitation fine-tune (restricted Nash response)

- **What it changes.** In MCCFR, at each non-traverser node, with probability *p* the opponent acts from a **population model** (for example a loose-passive "calls too much, bluffs too little" profile) instead of its regret-matching strategy. With *p* around 0.3-0.5 the result exploits that population hard while staying close to equilibrium against everyone else (Johanson, Zinkevich and Bowling, *Computing Robust Counter-Strategies*, NeurIPS 2007; *data-biased response*, Johanson and Bowling 2009, builds the model from observed hands) **[recall]**.
- **Expected gain.** Large against weak and loose opponents. That is where an equilibrium-style bot leaves the most money, because it does not value-bet thin enough or stop bluffing stations. The loss against strong players is bounded by *p*, and item 1 measures it directly (head-to-head vs champion must stay near zero).
- **Cost.** About 30 lines in `mccfr.py` plus a policy hook. Warm-start from the champion checkpoint and train for hours, not days, as a separate "exploit" track. Same RAM.
- **Constraint.** The repo's safety rule stands: no wiring to real-money sites. Population profiles come from the scripted bots and self-collected play logs, and results are measured in simulation.
- **First step:** add `opponent_model: Policy | None` and `model_prob: float` to `MCCFR`, then fine-tune the champion against the station profile at *p* = 0.3 for 1 hour and compare field EV and head-to-head.

### 4. Abstraction v2 (one restart, bundled with #5)

- **What it changes.**
  - Flop and turn: k-means on equity **histograms** with earth mover's distance, so draws and made hands of the same average strength separate (Ganzfried and Sandholm, *potential-aware imperfect-recall abstraction with EMD*, AAAI 2014 **[recall]**). Target about 50 flop and 50 turn buckets, compared with 30 today.
  - River: **opponent-cluster hand strength (OCHS)**, meaning equity against 8 opponent hand clusters instead of one random hand (Johanson, Burch, Valenzano, Bowling, AAMAS 2013 **[recall]**). Go from 14 to about 40 buckets.
  - Multiway: compute strength against `live_opponents` hands, not one. The current docstring admits EHS-vs-1 is "optimistic" multiway. It is fine for ranking but it merges hands whose multiway value differs.
- **Expected gain.** Medium-large; the river is the biggest single fix. The extra buckets cost about 3-5x infosets **[est]**, so this only fits after #2.
- **Cost.** About a week, plus a full retrain and a new `abstraction.signature()`. Three knock-on changes:
  - `trained.js` must mirror the bucketer, or the advisor ships precomputed cluster tables (export them in `web_constants`).
  - The champion gate cannot play v1 against v2 today ("different game rules"). Give `StrategyAgent` its own bucketer so cross-abstraction head-to-head works; otherwise the first v2 champion is crowned on the field alone.
  - Bucketing cost rises at train time. Precompute flop clusters with suit isomorphism (1,755 canonical flops) and cache them.
- **References.** `ozzi7/Poker-MCCFRM` (MIT) does EMD k-means with 16 OCHS clusters; use it as a reference, not a dependency (Windows build, large RAM).
- **First step:** offline script that clusters 200k sampled river hands into OCHS buckets and reports how often the current 14-bucket river splits hands the new one keeps together and vice versa.

### 5. Action set v2 (bundle with #4)

- **What it changes.** Postflop first bet {1/3, 3/4 pot}; raises {pot}; river adds a 2x pot overbet when SPR allows. Preflop keep {0.5, 1.5 pot} but add an explicit all-in option facing a 3-bet. The sizes stay in `Config`, so this is mostly config plus `trained.js` mirror updates.
- **Expected gain.** Medium. 1/3-pot is the most common real-world sizing and today it is always translated. The river overbet is a value and bluff weapon the bot cannot use at all. It also cuts the translation error that the leak-fix bundle is mitigating.
- **Cost.** 1.5-2x infosets **[est]**. Do a 2-minute dry run first, as with the 6-max plan.
- **First step:** dry-run the new `Config` for 30 minutes on the Mac and record infosets per minute against today's config.

### 6. Stack-depth blueprints

- **What it changes.** Train separate 25bb and 50bb pools (or one pool with stack depth as part of the infoset key). Short-stack trees are much smaller: fewer raises fit and all-in arrives early.
- **Expected gain.** Large wherever stacks are not 100bb, which is most real short-handed play. The advisor's stack tiers (PR #53) show how different correct play is at 20-50bb. Zero effect on today's metric, which is fixed at 100bb, so item 1 needs a stack-depth field too.
- **Cost.** 2-3 days (a `--stack` flag through train, merge, export and the champion). A 25bb tree should train to good quality on Oracle in a day or two **[est]**.
- **First step:** run `train.py --players 3 --minutes 10` with `stack=2500` and record the infoset count and iterations per second.

### 7. Real-time river re-solve on the Mac (stretch)

- **What it changes.** When the bot reaches the river heads-up (most 3-max pots are heads-up by then), solve the river subgame with exact hands against the opponent's range implied by the blueprint, instead of reading a 14-bucket strategy. This is the unsafe subgame solving Pluribus used **[recall]**.
- **Expected gain.** Large on the river, and it makes #4's river work less critical.
- **Cost.** 2-4 weeks. Seconds per decision on the Mac in Python, less with a C++ core. Not for Oracle training.
- **References.** `noambrown/poker_solver` (MIT): two-player river solver, usable as the core and as a test oracle.
- **First step:** load one river spot from a logged hand, build both ranges from the blueprint, and solve it with `poker_solver`'s Python reference to time it.

## Dead ends under current constraints

- **More iterations on the current abstraction.** The pool is at the RAM ceiling and the field EV is saturating. Extra iterations polish existing infosets and do little more.
- **Chasing the scripted-field number.** It rewards exploiting stations. Use it as a sanity floor, not a target, until item 1 lands.
- **Deep CFR, ReBeL and value-network search.** All of these need a GPU and heads-up-scale data. They are not free.
- **Live search in 3-way pots, or 6-max search.** Pluribus used about 28 cores at play **[recall]**. Restrict search to heads-up rivers (#7).
- **Slumbot as a 3-max metric.** It is heads-up only and stays the holdem-cfr benchmark.
- **A 6-max blueprint before #2 and #4.** It would hit the merge ceiling at once, and it would be trained on buckets we plan to replace.
- **AGPL code** (DecisionHoldem, postflop-solver, wasm-postflop). Ideas from papers only.
- **Any real-money deployment.** The repo safety rule forbids it. Exploitation (#3) is measured in simulation.

## Open measurements that would change this ranking

1. Fallback rate of the champion in the field matches. If it is high, #4 and #5 risk more holes and need more iterations per infoset.
2. River share of the bot's losses in the TAG table. If it is small, #7 moves down.
3. Infosets per minute for the 25bb config and for action set v2.
