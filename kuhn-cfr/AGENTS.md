# kuhn-cfr

Resolved project: vanilla CFR on Kuhn poker. Change only for bug fixes.

- Layout and commands: `README.md`. Tests: `pytest` from this folder.
- `web/index.html` is the browser demo (published as the "Kuhn Poker: CFR Bot vs Other Bots" artifact); its strategy is hard-coded from a 100k-iteration run, so regenerate it if the trainer changes.
- Kuhn has a family of equilibria; assert on invariants, not exact probabilities.
