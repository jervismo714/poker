# kuhn-cfr

Counterfactual regret minimization (CFR) for Kuhn poker, written from scratch.
Self-play with regret matching converges to a Nash equilibrium; the code measures
how close via exploitability.

```bash
pip install -e ".[dev]"
python -m kuhn_cfr --iterations 100000
pytest
```

Layout: `game.py` (rules), `cfr.py` (trainer), `exploitability.py` (best response).

Sample result (100k iterations): game value -0.0558 (Nash -1/18 = -0.0556),
exploitability 0.0006 chips/hand, bet(J)/bet(K) = 0.332 (Nash: 1/3).

Kuhn has a one-parameter family of equilibria: P0 bets the jack with probability
alpha in [0, 1/3] and the king with 3*alpha; the jack:king ratio is always 1/3.
