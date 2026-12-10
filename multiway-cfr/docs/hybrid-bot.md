# Hybrid bot: trained blueprint with the rules + EV model as a safety net (2026-12-10)

`poker-advisor/tools/bot-vs-rules.js --hybrid-conf C --hybrid-value` scores a bot that plays the trained blueprint except where the advisor's rules + EV agent decides instead:
- **unsure**: the blueprint has no row for the spot, or its most likely action has probability below `C`;
- **value**: postflop, the hand is a strong made hand (set or better, two pair, overpair, top pair with a J+ kicker; `tools/lib/hand-class.js`).

The blueprint stores quantised probabilities, not visit counts, so "unsure" is judged by how decided the row is, not by how often it was visited.

## Scores (8,000 duplicate deals, same deals for every row, bot minus rules + EV, bb/100, 95% range)
Blueprint of about 9M iterations, rules agent with 200 Monte Carlo draws, all variance reductions on.

| bot | bot minus rules | share of decisions given to rules |
|---|---|---|
| plain blueprint | -32.8 ± 14.9 | 0% |
| defer strong made hands (`--hybrid-value`) | -5.2 ± 13.8 | 9% |
| defer unsure rows (`--hybrid-conf 0.5`) | -8.3 ± 12.7 | 10% |
| both | +0.2 ± 13.1 | 18% |

Both rules together close the gap to rules + EV (0 within error) but do not beat it. Most of the improvement comes from the value hands, which matches the value-leak report. With 82% of decisions still played by the blueprint, the hybrid is by construction close to rules + EV at the decisions it hands over, so this is a floor, not evidence the blueprint adds an edge. The next question is whether the 18% can be cut (train the blueprint on value hands) without losing the match.
