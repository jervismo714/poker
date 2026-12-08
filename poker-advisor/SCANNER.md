# Screenshot scanner: how it fails and how it is tested

`src/scanner.js` finds the cards on a table screenshot and reads each card's corner: the rank by
matching rendered font templates, the suit from the pip's shape (the ink colour only narrows which
suits are possible). The rule that matters: **a card is read right or left unknown, never read as a
different card.** Unknown cards go to the picker; a wrong card silently gives wrong advice.

## Failures so far, and what each one taught

| Screenshot | Symptom | Root cause | Fix |
|---|---|---|---|
| Q♦6♣ / 3♣5♠A♠3♠ | everything went to the picker | rank reader was a stub; suit counted felt pixels | template ranks, pip-shape suits |
| 5♣2♠ / Q♣7♣4♠K♦ | "5 board cards", K♦ suit blank | the big ♦ grazed the scan row and split the K in two | join white runs cut by a hairline of ink |
| Q♠T♦ preflop | "10" rank blank | ClubGG's slanted "10" is unlike every template: best score 0.63 (needed 0.75) although it led the next rank by 0.35 | accept a weaker match when it leads by ≥ 0.2 |
| (synthetic) clubs | ♣ suit blank | thin club stem came apart from the pip | re-attach small pieces under the pip |

The pattern: every miss was a **typeface or layout the tests had never seen**, and every threshold was
tuned on one real screenshot. Thresholds are now checked against fonts outside the template set
(`tools/make_scan_fixtures.py`): across ~900 synthetic cards, wrong best matches never led the
runner-up by more than 0.1, so the 0.2 lead rule keeps a 2x safety margin.

## Reliability checklist (fixtures pinned in CI)

`node --test tests/*.test.js` runs on every PR touching `poker-advisor/` (`.github/workflows/advisor-tests.yml`).

Covered now:
- [x] Real ClubGG screenshots: flop+turn (2), preflop (2): exact reads (`tests/fixtures/`).
- [x] Four-colour and two-colour decks (real screenshots recoloured; synthetic both).
- [x] Navy spades, dimmed 85% / 72%, downscaled 60 / 45 / 33%: never wrong.
- [x] Six typefaces outside the template set (italic, serif, mono, condensed): never wrong, ≥ 90% read.
- [x] Duplicate reads flagged; a blank card reads as unknown.

Still wanted (send a screenshot whenever one of these scans wrong; it becomes a fixture):
- [ ] River board (5 cards) and a showdown with dimmed cards.
- [ ] A second app (PokerStars, GGPoker, WPT) and ClubGG with other card-face themes.
- [ ] Android screenshots, iPad / landscape layouts.
- [ ] A hand with tens on the board and in the hand at once.

Adding a real fixture: save it under `tests/fixtures/`, add its cards to `FIXTURES` in
`tests/scanner.test.js`. It then runs the exact, two-colour and never-wrong variant checks.
