# CLAUDE.md
JS core (`src/core.js`, UMD, no deps) + single-page UI; `build.py` inlines the core into `dist/index.html`. Tests: `node --test tests/core.test.js`.
- Cards are ints `rank*4+suit` (rank 0=2 .. 12=A).
- Opponent ranges are assumptions (`PROFILES`, `OPEN_PCT`); keep them labelled as such in the UI.
- Owner prefers clean, non-tutorial code. Never wire this to real-money sites.
