# Rulesets: trained bot vs the advisor's rules + EV model

`python cotrain.py rulesets --every 60` (beside `champion`) compares the champion with the web advisor's headline play and publishes `rulesets.json` to the cotrain-data release; the hosted dashboard's **Rulesets** tab reads it.

- **Rules bot** (`rules_bot.py`, `poker-advisor/tools/rules-worker.js`): engine state -> advisor input (positions, limpers, callers, raise size, pot, to-call, SPR inputs) -> `preflopAdvice` + `reconcilePreflop` (EV override) or `postflopAdvice` -> nearest abstract action by size ratio. Stateless; Monte Carlo seeded from the spot; 1,500 draws (the page uses 6,000-10,000); decisions cached. Postflop BET uses the advisor's pot fraction, RAISE is 3x the bet.
- **Same tests as the champion gate** (`compare.rules_rows`): 4 rule-based tables, off-tree sizers, a best attacker trained against the rules bot (30,000 traversals), scored with `champion.composite_ev`. The trained bot's rows are reused from the champion runner's history when the settings match.
- **Head-to-head** (`compare.head_to_head_chunk`): 1 subject vs 2 copies, both ways round, chunks of 2,500 deals until the edge's standard error is <= 5 bb/100 (shown as ± about 10 at 95%; cap 30,000). Edge per seat = (1.5 x trained-subject result - 1.5 x rules-subject result) / 2.
- **Disagreement**: at every decision of the subject both bots give a headline (trained: its most likely action; rules: the advisor's action); counted by type (fold/call/raise/all-in) and exact size, by street, with a confusion matrix and the trained bot's mixed probability on the rules action.
- **Time per decision**: trained = wall time of `choose`; rules = advisor time per uncached decision, plus a benchmark-vs-page-iterations timing on the same spots.

The rules bot's best-attacker test (hours on the shared VM) runs after its fast rows are published; until it exists both composites leave the attacker out.

Changing `core.js`, the worker or `rules_bot.py` changes `rules_code` and recomputes the rules rows. Not a convergence claim.
