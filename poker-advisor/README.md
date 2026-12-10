# poker-advisor

Decision helper for full-table no-limit Hold'em (2-10 players). Enter your cards, position, stacks, pot and the bet to call; get raise/call/fold with the reasoning.

- Preflop: position-based ranges that tighten as more players are left to act, with sizing, short-stack shove/fold and limper/raise/re-raise handling.
- Postflop: Monte Carlo equity against estimated opponent ranges (any number of opponents), compared with pot odds, plus bet-sizing guidance.

```
node --test tests/core.test.js   # tests
python3 build.py                 # writes dist/index.html (single self-contained page)
```

`src/core.js` holds all logic; `src/index.template.html` is the UI. Opponent-range assumptions are in `PROFILES` / `OPEN_PCT` in the core.

## Trained bot (3-handed)

A second panel plays the strategy trained by `multiway-cfr` for 3 players at 100bb. You tap the betting as it happens (nearest of the bot's bet sizes) and, when it is your turn, it shows the bot's action mix for your cards. When the spot is inside the bot's game (3 players, stacks about 70-140bb, a betting line it can follow) its pick is the headline and the EV rows are priced around it; the rules + EV model's own pick is kept in the "why" list. Anything else falls back to the rules + EV model and the page says why ("EV model — trained bot off-domain here: …"). The gating and the line reading live in `src/bot-adapter.js`.

- `src/trained.js` reads `dist/blueprint.mwb.gz` (about 3 MB, fetched at page load, gunzipped with `DecompressionStream`), rebuilds the card buckets and the abstract betting game, and looks up the average strategy. `tests/trained.test.js` checks it against vectors generated from the Python code (`tools/make_trained_vectors.py`).
- The blueprint is written by `python -m multiway_cfr.export <snapshot.pkl[.xz]> dist/blueprint.mwb.gz`. `tools/refresh_blueprint.py <snapshot> [--push]` does that and commits the result; run it after each training snapshot (`--trust-unsigned` for snapshots saved before signatures existed). The file records `abstraction.signature()`; the exporter refuses a mismatch and the page falls back to the rules advice if it differs from the signature pinned in `trained.js`.
- The blueprint stores action probabilities only, no EVs.
