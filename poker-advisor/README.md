# poker-advisor

Decision helper for full-table no-limit Hold'em (2-10 players). Enter your cards, position, stacks, pot and the bet to call; get raise/call/fold with the reasoning.

- Preflop: position-based ranges that tighten as more players are left to act, with sizing, short-stack shove/fold and limper/raise/re-raise handling.
- Postflop: Monte Carlo equity against estimated opponent ranges (any number of opponents), compared with pot odds, plus bet-sizing guidance.

```
node --test tests/core.test.js   # tests
python3 build.py                 # writes dist/index.html (single self-contained page)
```

`src/core.js` holds all logic; `src/index.template.html` is the UI. Opponent-range assumptions are in `PROFILES` / `OPEN_PCT` in the core.
