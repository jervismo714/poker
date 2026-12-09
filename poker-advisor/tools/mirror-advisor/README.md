# Mirror advisor

Reads your poker table from your iPhone mirrored onto this Mac, a couple of times a second, and shows advice on a small local page. It reuses the advisor's own scanner (`src/scanner.js`, `src/amounts.js`) and rules (`src/core.js`), so there is one source of truth. Nothing leaves your Mac and nothing is clicked or typed into the poker app: it only looks at a window and tells you what it thinks.

## Start

```sh
cd poker-advisor
npm run mirror-advisor -- --open        # or: node tools/mirror-advisor/cli.js --open
```

Needs Node 18+ (`node -v`; `brew install node` if missing). No packages to install.
`--open` puts the overlay at `http://127.0.0.1:8765/` in a small Chrome app window you can park next to the mirror. Without it, open that address in any browser.

## One-time Mac setup

1. **Screen Recording permission** for the terminal you run it from: System Settings > Privacy & Security > Screen & System Audio Recording > turn on Terminal (or iTerm), then restart the terminal. Without it the helper cannot see window titles or pixels.
2. **Mirror the iPhone**, either way:
   - **QuickTime over USB (most reliable, sharpest):** plug in the iPhone, tap Trust. In QuickTime Player choose File > New Movie Recording, click the arrow next to the red button and pick your iPhone as the camera (and microphone). Leave the window visible (it can be small, but the bigger the sharper the card corners).
   - **AirPlay to the Mac (wireless):** Mac on macOS 12+, System Settings > General > AirDrop & Handoff > AirPlay Receiver on. On the iPhone: Control Center > Screen Mirroring > your Mac. If the window is not auto-detected, run `--list` and pass part of its name with `--window`.
3. Keep the mirrored window **on screen and not covered or minimised** (macOS only captures windows that are visible). Hold the phone in portrait with the table showing.

## What it shows

Your hand and board as read, then the advisor's action, why, rough EV per action, and the assumptions it had to make. A reading must repeat on two frames before it is advised on, so card flips and chip animations do not flicker the advice.

It cannot read everything off the screen yet:
- **Your seat** (dealer button) is not read: pick it in the overlay (default BTN). Preflop advice depends on it.
- **Pre-flop action** is guessed from the call amount (nothing = open, 1BB = limp, more = a raise). Post-flop assumes the pot was raised.
- **Postflop advice is withheld** unless the pot, the bet to call and your stack were all read; you see "could not read the pot" instead of a guess.
- It only works for the portrait ClubGG-style layout the scanner was built on.

## Options

`--window TEXT`, `--list`, `--interval MS` (500), `--trim-top PX` (cuts the window's title bar off the top; start with 0, try 56 on a Retina Mac if cards are missed), `--position`, `--profile`, `--port`, `--open`, `--help`.

- `--image FILE.png` advises on one screenshot and exits. It runs anywhere, with no mirroring.
- `--save-frames DIR` keeps every changed frame as a PNG. If the helper misreads a hand, send that frame: every misread becomes a scanner test fixture (see `SCANNER.md`).

## How it works

`lib/windows.js` finds the window (CoreGraphics through `osascript`) and grabs it with `screencapture -l`; `lib/frame.js` cuts pure-black letterbox bars (and `--trim-top`) so the scanner's screen fractions line up; `lib/analyzer.js` scans and debounces; `lib/advice.js` maps the read to the advisor's inputs; `lib/server.js` serves the page and streams state over server-sent events (loopback only).

Tests: `node --test tests/mirror.test.js` (part of the normal advisor suite). The macOS-only parts (window listing and `screencapture`) are not covered by CI.
