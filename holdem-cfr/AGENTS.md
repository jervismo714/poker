# holdem-cfr

Python project: external-sampling MCCFR poker bots (Kuhn -> Leduc -> abstracted heads-up NLHE) plus a Slumbot benchmark client. Owner prefers clean, non-tutorial code.

## Commands
- Install: `pip install -e .[dev]`
- Tests: `pytest` (fast; Leduc convergence test takes a few seconds)
- Leduc: `python -m holdem_cfr --iterations 100000`
- Parallel training: `python -m holdem_cfr.train_parallel` (see its README)
- Train Hold'em: `python -m holdem_cfr.train_nlhe --minutes 25 --out strategy.pkl`
- Local baselines: `python -m holdem_cfr.evaluate strategy.pkl`
- Slumbot (run locally; the cloud sandbox cannot reach slumbot.com): `python -m holdem_cfr.slumbot strategy.pkl --hands 20`

## Layout
- `src/holdem_cfr/mccfr.py`: generic solver. Games implement the state protocol (`is_terminal`, `is_chance`, `chance_outcomes`/`apply_chance`, `player`, `legal_actions`, `apply`, `utility`, `infoset`).
- `games/`: `leduc.py`, `nlhe.py` (engine + action abstraction), `abstraction.py` (card buckets), `cards.py` (evaluator).
- `agent.py` / `slumbot.py`: play a stored strategy; translate real bets to abstract actions.
- The sibling `kuhn-cfr/` project is the original vanilla-CFR Kuhn implementation.

## Conventions and gotchas
- Seat 0 = small blind/button (acts first preflop). Slumbot `client_pos` 1 = small blind, so our seat = `1 - client_pos`.
- Slumbot bet sizes (`b<N>`) are the total chips on the current street, not the whole hand.
- NLHE deals are pre-sampled (no chance nodes); an infoset key is `bucket:history`, so changing the abstraction invalidates saved strategies.
- Unseen infosets fall back to check/call; always report the fallback rate with results.
- Only benchmark against Slumbot or local bots. Never connect it to real-money sites (against their rules, and cheating real players).
