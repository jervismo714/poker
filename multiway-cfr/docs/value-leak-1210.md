# Value extraction: does the bot bet its strong hands? (2026-12-10)

Tool: `poker-advisor/tools/value-leak.js` (reads `dist/blueprint.mwb.gz`, about 9.05M iterations). It plays random hands with the bot in all three seats and, at every postflop decision, compares the blueprint's play with the rules + EV agent's choice in the same spot. 20,000 hands, seed 2 (seed 1 with 6,000 hands gives the same picture). Columns: total probability of a bet or raise ("bot raise"), how often its single most likely action is a raise ("argmax"; purification, which only drops actions below 20% and renormalises, lies between this and the mixed play), the rules agent's raise rate, average bet size as a share of the pot, all-in share.

## Result: the bot checks its monsters too often and bets them small, mostly on the flop and turn
| hand | street, spot | bot raise | bot argmax | rules raise | bot size | rules size |
|---|---|---|---|---|---|---|
| Set or trips | flop, nobody has bet | 51% | 36% | 98% | 0.64 | 0.99 |
| Set or trips | turn, nobody has bet | 63% | 53% | 95% | 0.70 | 0.98 |
| Set or trips | river, nobody has bet | 71% | 71% | 80% | 0.84 | 0.96 |
| Straight or better | flop, nobody has bet | 52% | 41% | 99% | 0.62 | 0.98 |
| Straight or better | turn, nobody has bet | 63% | 57% | 94% | 0.71 | 0.94 |
| Straight or better | river, nobody has bet | 74% | 75% | 85% | 0.85 | 0.95 |
| Overpair | flop, nobody has bet | 56% | 49% | 83% | 0.61 | 0.74 |
| Top pair, good kicker | flop, nobody has bet | 52% | 42% | 80% | 0.63 | 0.69 |
| Set or trips | flop, facing a bet | 36% | 29% | 74% | 0.66 | 0.50 |
| Straight or better | turn, facing a bet | 38% | 31% | 61% | 0.67 | 0.50 |

- On the flop and turn the bot bets a set or a straight or better only about half to two thirds of the time, where the rules agent bets about 95%. When it bets it uses roughly 0.65 pot, where the rules agent asks for about 0.75 pot (the table shows 0.9-1.0 because its request is rounded to the nearest size in the tree). Facing a bet it raises its monsters about half as often as the rules agent.
- By the river the gap mostly closes (about 71-75% vs 80-85%), and sizes are 0.85 vs 0.95.
- The bot raises top pair facing a bet 27% of the time where the rules agent almost never does (5%); that is a different kind of leak (over-raising medium hands) and is not the value issue.
- **Purification does not help.** Even playing only the most likely action (a stronger step than purification, which drops actions below 20%) makes it more passive on the flop and turn (set on the flop: 36% vs 51% mixed). The check is the mode of the blueprint there, not noise from mixing, so a cleanup pass on the mixed strategy cannot fix it.

## What it means
- Part of this is a deliberate equilibrium feature (slow-playing, protecting the check range), and the rules agent's near-100% betting is built for an average opponent, so "more bets" is not automatically better against good players. Against a typical weaker field the rules agent's habit earns more, and Jervis wants the value bets.
- The abstraction has only two sizes (0.5 and 1.0 pot) and the postflop card buckets are coarse (30 on the flop and turn, 14 on the river), so a monster shares a bucket with weaker hands whose best play is a check.
- Fixes to test, in order of cost: (1) the hybrid bot: use the rules agent where the blueprint is thin or where the hand is a monster that the bot checks; (2) warm-start seeding or a bias towards betting monsters during training; (3) a finer value-hand abstraction (more river and flop buckets for strong hands).
