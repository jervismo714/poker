# Hybrid bot: trained blueprint with the rules + EV model as a safety net (2026-12-10)

`poker-advisor/tools/bot-vs-rules.js --hybrid-conf C --hybrid-value` scores a bot that plays the trained blueprint except where the advisor's rules + EV agent decides instead:
- **unsure**: the blueprint has no row for the spot, or its most likely action has probability below `C` (a mixed, undecided row; it does not mean rarely visited);
- **value**: postflop, the hand is a strong made hand (set or better, two pair, overpair, top pair with a J+ kicker; `tools/lib/hand-class.js`).

The blueprint stores quantised probabilities, not visit counts, so "unsure" can only mean a mixed row, not a rarely visited one.

## Scores (8,000 duplicate deals, same deals for every row, bot minus rules + EV, bb/100, 95% range)
Blueprint of about 9M iterations, rules agent with 200 Monte Carlo draws, all variance reductions on.

| bot | bot minus rules | share of decisions given to rules |
|---|---|---|
| plain blueprint | -32.8 ± 14.9 | 0% |
| defer strong made hands (`--hybrid-value`) | -5.2 ± 13.8 | 9% |
| defer unsure rows (`--hybrid-conf 0.5`) | -8.3 ± 12.7 | 10% |
| both | +0.2 ± 13.1 first run, -7.5 ± 13 on a re-run | 18% |

Both rules together close most of the gap to rules + EV but do not beat it: the first +0.2 was a lucky draw (a re-run gave -7.5 ± 13), so the honest reading is "a bit below rules + EV, within noise". Most of the improvement comes from the value hands, which matches the value-leak report. With 82% of decisions still played by the blueprint, the hybrid is by construction close to rules + EV at the decisions it hands over, so this is a floor, not evidence the blueprint adds an edge. The next question is whether the 18% can be cut (train the blueprint on value hands) without losing the match.

## What this says
The trained part is at best break-even on the 82% of decisions it keeps; the whole gain comes from the rules fallback on strong and unsure spots, so the hybrid does not beat rules + EV and is not proposed as the live advisor's voice.

A warm start does not fix the passivity either: with nobody having bet, a set on the flop is bet 62% by the cold bot at 178k iterations and 57% by the strongly seeded warm bot at 158k (rules agent: 93-94%); the seed is washed out by training. The checking is a property of what CFR converges to under this abstraction, so the next lever has to change what the trainer sees (for example training against opponents who call too much, so value bets pay) rather than the starting point.
