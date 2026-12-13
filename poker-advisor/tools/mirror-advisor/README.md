# Mirror advisor

Reads your poker table from your iPhone mirrored onto this Mac, a couple of times a second, and shows advice on a small local page. It reuses the advisor's own scanner (`src/scanner.js`, `src/amounts.js`) and rules (`src/core.js`), so there is one source of truth. Nothing leaves your Mac and nothing is clicked or typed into the poker app: it only looks at a window and tells you what it thinks.

## Start

**Double-click (no Terminal typing).** Once, from the repo folder on your Mac:

```sh
bash poker-advisor/tools/mirror-advisor/launcher/install.sh          # puts "Start Mirror Advisor.command" on your Desktop
bash poker-advisor/tools/mirror-advisor/launcher/install.sh --app    # also makes a "Start Mirror Advisor.app" (can go in the Dock)
```

Then double-click it whenever you play (Screen Recording permission, below, applies to Terminal even when you use the .app). It pulls the latest code, checks Node, and opens the overlay. The first time, macOS may say it is from an unidentified developer: right-click the file > Open. It points at the repo where you ran the installer, so re-run it if you move the repo.

**Or from Terminal:**

```sh
cd poker-advisor
npm run mirror-advisor -- --open        # or: node tools/mirror-advisor/cli.js --open
```

Needs Node 18+ (`node -v`; `brew install node` if missing). No packages to install.
`--open` puts the overlay at `http://127.0.0.1:8765/` in a small Chrome app window you can park next to the mirror. Without it, open that address in any browser.

## One-time Mac setup

1. **Screen Recording permission** for the app you run it from (Terminal, iTerm, or the terminal inside VS Code or Warp): System Settings > Privacy & Security > Screen & System Audio Recording > turn it on, then quit and reopen that app. Without it the helper cannot see window titles or pixels, and `--window` by title finds nothing. macOS 15 asks again every so often; allow it again.
2. **Mirror the iPhone**, either way:
   - **QuickTime over USB (most reliable, sharpest):** plug in the iPhone, tap Trust. In QuickTime Player choose File > New Movie Recording, click the arrow next to the red button and pick your iPhone as the camera (and microphone). Keep the iPhone unlocked, and keep the window visible and **big enough**: the scanner cannot read your cards below about 850 px of capture width, which is roughly half the screen height on a Retina Mac (twice that on a non-Retina screen). The helper tells you "Window too small" instead of guessing. Move the mouse pointer off the window: QuickTime's title bar and record controls cover the picture while it is over it.
   - **AirPlay to the Mac (wireless):** needs a Mac that supports AirPlay Receiver (2018 or newer MacBook Pro/Air, M-series) on macOS 12+, both devices on the same Wi-Fi. System Settings > General > AirDrop & Handoff > AirPlay Receiver on, and "Allow AirPlay for" must include your phone. On the iPhone: Control Center > Screen Mirroring > your Mac. If the window is not auto-detected, run `--list` and pass part of its name with `--window`.
3. Keep the mirrored window **on screen and not covered or minimised** (macOS only captures windows that are visible). Hold the phone in portrait with the table showing.

## What it shows

Your hand and board as read, then the advisor's action, why, rough EV per action, and the assumptions it had to make. A reading must repeat on two frames before it is advised on (the second look is taken about 0.1 s after the first, and a picture that has stopped moving is still re-checked every 2 s), so card flips and chip animations do not flicker the advice.

**Wrong or unread card?** Tap it in the overlay: a 52-card grid opens (cards already on the table are greyed out). Tap the right card and the advice is redone at once. A hand-picked card has a green outline; "Use what was read" in the grid drops the pick, and a new hand clears all picks. The "+" after the board adds a card the reader missed.

It cannot read everything off the screen yet:
- **Your seat** is read from the dealer button (the round "D" disc): the seat nearest it is the dealer and positions follow clockwise around the table. If the button is not on screen, the overlay falls back to the "You are" choice (default BTN) and says so.
- **Chip tables:** amounts shown in chips ("196" rather than "98 BB") are converted when you give the chips in one big blind (`--bb 2`, or the "1 BB =" box on the page). Without it the overlay asks for it, or for BB display.
- **Who is still in, and who bet,** comes from the seat reader (card backs and chip labels), the same way the web page reads a screenshot. Players it cannot see cards for count as folded. Post-flop assumes the pot was raised.
- **Postflop advice is withheld** unless the pot, the bet to call and your stack were all read; you see "could not read the pot" instead of a guess.
- **What failed, in words.** Under the advice the overlay lists everything it could not read ("The pot was not read", "Amounts are shown in chips", "Hand only partly read: card 1 (suit)", "something covers the bottom-left: move the mouse pointer off the window"). A black picture and a frozen mirror ("No new picture for 6s") are reported separately.
- When the window disappears, capture fails, or the window is too small, the page says so and shows no advice rather than the last hand's.
- It only works for the portrait ClubGG-style layout the scanner was built on.

## Session log (for review after play)

**Record only.** `--record-only` writes the session log and nothing else: no overlay page, no advice or equity in the terminal, no opponent notes, names or bot panel. Use it at any table where live advice is off (real-money tables), then review after play. For a Desktop shortcut: `bash poker-advisor/tools/mirror-advisor/launcher/install.sh --record-only` adds "Record Poker Session.command".


While it runs, the helper writes one short text line per hand to `~/poker-sessions/session-DATE-TIME.jsonl` (a few hundred bytes a hand, no pictures): your cards, the board, your stack at the start of the hand, the chips you put in on each street, the advice it showed on your turn, and any opponent's cards turned face up at showdown (stored as a seat number only: no names, no counted habits). A board card that was read on any frame of the hand is kept, so a flop the live overlay missed can still show in the review; a card that never read is left empty and the review marks the hand incomplete. The log only watches what was already read and advised: it never changes the advice. `--session-dir DIR` writes it elsewhere, `--no-session-log` turns it off.

After the session: `npm run review -- --open` (from `poker-advisor/`) opens a report on the newest log. See `tools/session-review/README.md`.

## Options

`--window TEXT`, `--list`, `--interval MS` (250, at least 100), `--trim-top PX` (cuts that many pixels off the top before the black bars are cropped; for a window title bar that is part of the capture, about 56 on a Retina Mac. Start with 0: if QuickTime draws its title bar over the picture, cutting would remove real table), `--position` (UTG, UTG+1, LJ, HJ, CO, BTN, SB, BB), `--profile` (tight, normal, loose), `--port`, `--open`, `--session-dir DIR`, `--no-session-log`, `--record-only`, `--help`.

- `--image FILE.png` advises on one screenshot and exits. It runs anywhere, with no mirroring.
- `--save-frames DIR` keeps every changed frame as a PNG. If the helper misreads a hand, send that frame: every misread becomes a scanner test fixture (see `SCANNER.md`).

## How it works

`lib/windows.js` finds the window (CoreGraphics through `osascript`) and grabs it with `screencapture -l`; `lib/frame.js` cuts pure-black letterbox bars (and `--trim-top`) so the scanner's screen fractions line up; `lib/analyzer.js` scans and debounces; `lib/advice.js` maps the read to the advisor's inputs; `lib/server.js` serves the page and streams state over server-sent events (loopback only).

Tests: `node --test tests/mirror.test.js` (part of the normal advisor suite). The macOS-only parts (window listing and `screencapture`) are not covered by CI.

## Opponent actions (live)

After you fold, the overlay keeps your last hand and shows a dashed "You folded this hand" panel: your chance to win (and expected pot share when the pot is read) against the opponents still in, updated as the board runs out, cleared when the board clears or new cards are dealt. It is for curiosity only: opponents are assumed to hold their profile's top-% range and their bets do not narrow it. An all-in keeps your cards on screen, so it is never treated as a fold.

The helper follows the table over frames (`src/actions.js`): who folded (card backs gone; sticky for the hand),
who bet or raised (chip labels, the first seat to reach the top bet), who called, and who is all-in (a seat whose
stack figure vanished with a large chip label at its old place). "Check" is shown as "in, no bet". The overlay lists
each opponent; a seat it cannot read is highlighted and has a dropdown (in / folded / all-in) that applies to the
current hand only. Not read yet: limpers (1 BB chips look like blinds), the dealer button, and the app's own action
text on the name plates (no real frame of it yet: send one from `--save-frames`).

## Opponent notes (live)
The helper counts how each opponent seat plays (VPIP, PFR, 3-bet, c-bet, aggression, hands shown at showdown) and, from 20 hands on, prices the advice against that player instead of the table setting. The overlay's "Opponent notes" fold shows the numbers and a wipe button. Notes sit in memory and a temp file, are forgotten after 4 hours without seeing a seat (`--profile-hours N`), and the file is deleted when the helper ends (`--keep-profiles` to keep it, `--no-profiling` to turn it off). Each seat's player is told apart by the name on the plate: the overlay shows the real name (read with macOS text recognition; `--no-name-ocr` to switch it off, then it shows the name as a small picture), and a different name at a seat for about a second starts fresh notes. When a name cannot be read the seat's place decides, as before. A name you type in the overlay overrides the read one. Name text recognition has not been run on a real Mac yet; the picture-based tracking works without it. Details: `research/live-opponent-profiling.md`.

## Main panel: trained bot (hybrid), rules + EV on the right

The left (main) panel shows what the latest trained bot (`dist/blueprint.mwb.gz`, same loader as the web page) would do, as odds per action, with the most likely action as the headline. The bot plays 3-handed at about 100 BB, so at a bigger table it is asked once everyone before the button has folded (you are the button, or the small blind with the button folded); every other spot shows the rules + EV headline with the reason. The rules + EV advice, EVs and sizes always stay in the right panel (below the main panel when the window is narrow). The mirror cannot see postflop betting, so the bot answers preflop only. `--no-bot` leaves it out.
