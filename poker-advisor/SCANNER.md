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
| Q♠T♦ preflop | "10" rank blank | ClubGG's slanted "10" is unlike every template: best score 0.63 (needed 0.75) although it led the next rank by 0.35 | accept a weaker match that leads by ≥ 0.2, **only on large solid glyphs** (≥ 20 px tall, width ≥ 0.3 × height, ink fill ≥ 25%) |
| K♠T♣ / 2♦5♥5♣ flop (mirror) | board read as 5 runs, 4 cards unread | rows through the big centre pips split each card in two and the row with the most runs won | pick the run count most rows agree on |
| `mirror-pokerstars-5c2s-Qc7c4sKd.png` at 75%, `table-board-only.png` at 90%, ClubGG mirror flop at 45% | every board card unread | the whitest row fell below the centre pips, which blocked the climb to the card tops | keep the earlier board row if it has at least 95% as much white as the challenger |
| (synthetic) clubs | ♣ suit blank | thin club stem came apart from the pip | re-attach small pieces under the pip |

Test several scales of each layout. Resizing can change which row wins even when the typeface and layout stay the same.

### Rank acceptance, and what it was checked against

A first version of the weak rule (score ≥ 0.5, lead ≥ 0.2, glyph ≥ 12 px) looked safe on our own
synthetic set but failed an independent review probe: 27 fonts outside the templates and fixtures,
2,268 cards at full size and downscaled to 50 / 40 / 33%. There, wrong best matches led by up to
0.39, mostly on small or hairline glyphs (K read as A, 9 as Q). With the size, aspect and fill
gates, and nothing read under 8 px, the same probe gives:

| scale | main: read / wrong | this rule: read / wrong |
|---|---|---|
| 100% | 1335 / 3 | 1728 / 3 |
| 50% | 968 / 8 | 1213 / 5 |
| 40% | 608 / 7 | 727 / 6 |
| 33% | 361 / 8 | 424 / 6 |

No wrong read comes from the weak rule. The remaining ones come from the strong rule and predate
it: a bitmap font's J looks like T (unifont), and a few 9/J/3 misreads on glyphs of 8 to 12 px. These
are open. There is no proven safety margin: the probe is a sample, and new screenshots can still
find gaps. That is why the fixtures below keep growing.

## Reliability checklist (fixtures pinned in CI)

`node --test tests/*.test.js` runs on every PR touching `poker-advisor/` (`.github/workflows/advisor-tests.yml`).

Covered now:
- [x] Real ClubGG screenshots: flop+turn (2), preflop (2): exact reads (`tests/fixtures/`).
- [x] Four-colour and two-colour decks (real screenshots recoloured; synthetic both).
- [x] Navy spades, dimmed 85% / 72%, downscaled 60 / 45 / 33%: never wrong.
- [x] Six typefaces outside the template set (italic, serif, mono, condensed): never wrong, ≥ 90% read;
  two more downscaled to 50% and 40% holding the ranks the loose rule misread (K→A, 9→Q): never wrong.
- [x] Duplicate reads flagged; a blank card reads as unknown.

Still wanted (send a screenshot whenever one of these scans wrong; it becomes a fixture):
- [ ] River board (5 cards) and a showdown with dimmed cards.
- [ ] A second app (PokerStars, GGPoker, WPT) and ClubGG with other card-face themes.
- [ ] Android screenshots, especially low-res ones; iPad / landscape layouts.
- [ ] Dark card faces (dark-mode skins).
- [ ] Tap highlights or chat bubbles over a card corner; a chip or dealer button covering a corner.
- [ ] Hairline (thin) rank fonts.
- [ ] A red ♦ whose top tip is cut off (currently can read as ♥).
- [ ] A bitmap-style font where J and T look alike (strong-rule misread, see above).
- [ ] A hand with tens on the board and in the hand at once.

Adding a real fixture: save it under `tests/fixtures/`, add its cards to `FIXTURES` in
`tests/scanner.test.js`. It then runs the exact, two-colour and never-wrong variant checks.

## Chip labels on mirror frames
On a ~914px-wide mirror frame the "B" of a "2BB" chip label scores 0.70 (blurred), below the 0.75 bar, so no bets were read. `src/seats.js` now also accepts a glyph at >=0.65 with a >=0.08 lead when it is >=14px tall; the label must still spell digits + "BB". Fixture: `mirror-pokerstars-5c2s-Qc7c4sKd.png` (test in `tests/seats.test.js`).

## Mirror frames: the badge, the time bar, checks (src/hud.js)

- **Hand badge.** ClubGG prints the hero's cards again in a green pill at the top left (white pip over a rank letter). `readHandBadge` reads it
  with the same templates (6 of 6 real fixtures exact). `mergeHole` fills an unread rank/suit from it, drops both reads when they disagree,
  and stands in for the card images when they were not found at all (QuickTime controls over the hand). A badge card already on the board is not trusted.
- **Time bar.** A thin bright stripe under a plate = that player is to act. Under the hero = hero's turn: the overlay shows YOUR TURN and,
  with a pot or bet unread, fills them from the chips on the table or a stated default instead of going blank (assumptions listed).
  Pinned on the 5 real frames that carry a bar (hero true, every opponent false).
- **Checks.** A seat whose stack figure vanishes with no chip label and nothing bet this street is a *guessed* check (`checked`), not "not readable".
  Chips-mode tables (pot/stack in chips, not BB) are still not converted: the message says to switch the table to BB.
