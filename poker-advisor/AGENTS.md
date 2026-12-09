# poker-advisor

Single-page full-table advisor: JS core (`src/core.js`, UMD, no deps), screenshot scanner (`src/scanner.js`, `src/amounts.js`), trained-bot panel (`src/trained.js`), UI in `src/index.template.html`.

## Build and test
- `python3 build.py` inlines sources into `dist/index.html`; `python3 build.py --check` fails on a stale dist.
- `dist/` is committed and served by GitHub Pages from `main`: rebuild and commit it with any `src/` change.
- Tests: `node --test tests/*.test.js`.

## Conventions
- Cards are ints `rank*4+suit` (rank 0=2 .. 12=A).
- Opponent ranges (`PROFILES`, `OPEN_PCT`) are assumptions; keep them labelled as such in the UI.
- Scanner: scan templates come from `tools/make_scan_templates.py` into `src/scan-templates.js`; amount fixtures from `tools/make_amount_fixtures.py`. Suit = pip shape gated by ink colour. Prefer returning "unread" over a wrong read.
- Scanner reliability: every real screenshot that ever scans wrong becomes a fixture in `tests/scanner.test.js`; thresholds must keep "right or unknown, never wrong" on `tests/fixtures/synthetic/` (regenerate with `tools/make_scan_fixtures.py`). History, probe results and coverage checklist: `SCANNER.md`.
- Amounts are in big blinds by default (`bb = 1`).
- `src/trained.js` must stay equal to `multiway_cfr.game` / `abstraction`; after changing either side, regenerate `tests/fixtures/trained-*` with `tools/make_trained_vectors.py` and run both test suites.
- `dist/blueprint.mwb.gz` is the one trained artifact committed on purpose; refresh it with `tools/refresh_blueprint.py` (a local snapshot) or let `.github/workflows/advisor-blueprint.yml` do it every 2 hours from the cotrain-data release (`tools/sync_blueprint.py`; skips when the pool grew <10%, fails above 40 MB, records the pool as unsigned until training signs it). Never edit the blueprint by hand.
- The folder includes a collaborator's hand-history model and scanner. Keep it as is unless asked, and never sync the folder wholesale over `main` (that once overwrote their work).
