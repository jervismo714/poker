# holdem-cfr

External-sampling MCCFR from Leduc poker up to an abstracted heads-up no-limit
Hold'em bot, with a client for the public Slumbot benchmark. Pure Python.

```
pip install -e .[dev]
python -m holdem_cfr --iterations 100000            # Leduc, prints exploitability
python -m holdem_cfr.train_nlhe --minutes 25 --out strategy.pkl
python -m holdem_cfr.evaluate strategy.pkl           # vs simple baselines (abstract game)
python -m holdem_cfr.slumbot strategy.pkl --hands 20 # vs Slumbot (needs internet)
pytest
```

## Layout
- `mccfr.py` generic external-sampling MCCFR (CFR+ flooring, linear averaging)
- `best_response.py` exact exploitability for small games
- `games/leduc.py` Leduc poker; `games/cards.py` 7-card evaluator
- `games/nlhe.py` heads-up NLHE engine + action abstraction; `games/abstraction.py` card buckets
- `agent.py` strategy lookup and real-bet to abstract-action translation
- `slumbot.py` API client (unverified against the live service, see its docstring)

## Limits
Only for benchmarking against Slumbot or local bots. Do not use on real-money sites.
The Hold'em abstraction is deliberately small and the training budget is laptop-sized:
expect a weak bot (see results in the thread report), not a strong one.
