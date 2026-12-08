# kuhn-cfr

Counterfactual regret minimization (CFR) for Kuhn poker, written from scratch in Python.
Self-play with regret matching learns a Nash equilibrium; exploitability measures how close.

## Layout
- `src/kuhn_cfr/game.py`: rules (cards, terminal histories, payoffs, infoset keys). Payoff is to the player to move at the terminal history.
- `src/kuhn_cfr/cfr.py`: `CFRTrainer` (vanilla full-tree CFR, regret matching, average strategy).
- `src/kuhn_cfr/exploitability.py`: best-response exploitability in chips per hand (0 at Nash).
- `src/kuhn_cfr/__main__.py`: CLI that trains, prints strategy, exploitability and bluff ratio.
- `tests/test_kuhn.py`: payoffs, game value (-1/18), exploitability, bluff ratio.
- `web/index.html`: single-file web app (CFR bot vs simple bots, plus play-it-yourself mode). The CFR strategy is hard-coded from a 100k-iteration run; regenerate it if the trainer changes.

## Commands
```bash
pip install -e ".[dev]"          # numpy + pytest
python -m kuhn_cfr --iterations 100000
pytest                           # about 6 s
```
Open `web/index.html` directly in a browser; there is no build step.

## Conventions
- Clean, typed, idiomatic Python (3.10+), small functions, docstrings that explain why. Not tutorial-style: no step-by-step narration comments.
- Infoset keys are card + history, e.g. `Qpb`; actions are `p` (pass/check/fold) and `b` (bet/call).
- Kuhn has a family of equilibria (jack bets alpha in [0, 1/3], king bets 3*alpha). Assert on the invariants (ratio, king never folds), not on exact probabilities.
- Re-run only failing tests while fixing; run the full suite once before committing.

## Related work
`/mnt/project-files/holdem-cfr/` is a separate Hold'em thread (Slumbot benchmarking). It is independent of this package.
