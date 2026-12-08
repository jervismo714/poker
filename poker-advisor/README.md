# poker-advisor

Decision helper for full-table no-limit Hold'em (2-10 players). Enter your cards, position and stacks, then log each player's action as the hand plays out; pot, bet to call and players left are worked out from that log, and you get raise/call/fold with the reasoning whenever it is your turn.

- Hand history: `newHand` / `act` / `replayHand` in the core replay the action list (blinds, acting order, min-raises, all-ins, street changes); `spotFor` turns it into the advisor inputs.

- Preflop: position-based ranges that tighten as more players are left to act, with sizing, short-stack shove/fold and limper/raise/re-raise handling.
- Postflop: Monte Carlo equity against estimated opponent ranges (any number of opponents), compared with pot odds, plus bet-sizing guidance.

```
node --test tests/core.test.js   # tests
python3 build.py                 # writes dist/index.html (single self-contained page)
```

`src/core.js` holds all logic; `src/index.template.html` is the UI. Opponent-range assumptions are in `PROFILES` / `OPEN_PCT` in the core.
