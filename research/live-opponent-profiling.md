# Live opponent profiling (mirror advisor)

Advisor side only; the trainer is untouched.

## What it does
While the mirror advisor reads a live table it counts, per opponent seat, what that player does each hand and shades the advisor's range assumptions against them once the sample is big enough. The notes live in memory plus one small owner-only JSON file in the system temp folder. No database.

| Piece | File | Role |
|---|---|---|
| Counting | `lib/profiler.js` | VPIP, PFR, 3-bet (of chances), c-bet, aggression factor, showdown hands, per seat. Fed by the existing action tracker (PR #38); counts only actions read with certainty `read`. |
| Showdown reader | `lib/showdown.js` | Reads two face-up cards above an opponent's plate with the scanner's card reader, on a blanked copy of the frame so the hero's hand and the board cannot be read as theirs. A reveal counts only after the same two cards are read twice. |
| Ranges | `lib/villain.js` | Counts to a PROFILES-shaped object for core. |
| Storage | `lib/profile-store.js` | JSON file, mode 0600, `os.tmpdir()/mirror-advisor-opponents.json`. |
| Core | `src/core.js` | `profile` may now be an object (`profileOf`); named profiles behave as before. |

## How the counts become ranges
- Fewer than 20 hands on a seat: the table setting (tight/normal/loose) is used unchanged (`--profile`, the overlay menu). `minHands` is a constructor option.
- From 20 hands: VPIP is smoothed against the setting (the setting counts as 10 hands) and never goes below the setting, because limps are not read (the tracker takes 1 BB chips for blinds), so a limper would look tight. Then every PROFILES field is interpolated between the tight (15%), normal (25%) and loose (40%) anchors, extended to 8-60%. So a loose-passive player gets wider call and postflop ranges, a nit narrower ones.
- PFR blends into the opener range (up to half weight), 3-bet% into the re-raise range (setting counts as 8 chances), aggression factor widens or narrows the range a bet shows by (AF / 1.5)^0.25, clamped to 0.85-1.2.
- With several opponents in the pot the fields are averaged; opponents without a read stay at the setting. The overlay says which read was used. Every number here is an assumption, not a solved result.

## Privacy and lifetime
- Default 4 hours without seeing a seat, then it is forgotten (`--profile-hours N`).
- The file is deleted when the program ends (`--keep-profiles` keeps it; after a crash it is reloaded if still fresh).
- "Wipe opponent notes now" in the overlay (`POST /wipe`) clears memory and file. `--no-profiling` switches it all off.
- Nothing is kept across sessions unless asked for.

## Known limits
- Seats are identified by place, not by name (names are not read). A seat nobody is read at for 90 seconds is forgotten, so a newcomer starts fresh; a player swapped within a minute still inherits the notes (use the wipe button); a nickname box per seat is only a label. Switching tables with the same seat layout mixes notes the same way.
- Counting is as good as the tracker. Preflop 1 BB chips read as blinds, so limps are not seen as VPIP (hence the VPIP floor); a blind that calls a raise is. A bettor who is then raised looks like a caller. Both are noted in earlier PRs and undercount a little.
- The showdown reader is tested with real card pixels pasted above a real plate, not with a real ClubGG showdown frame (none saved yet). Run with `--save-frames` through a showdown to get one. Hands are read only after the river or an all-in. Revealed hands are shown in the overlay as the hand class and average preflop strength; they do not yet move the ranges.
- A hand that ends the program before the next deal is committed on exit.

## Tests
`tests/profiler.test.js`: scripted frame sequences through the tracker into the profiler (opens, calls, 3-bets, hero open, c-bet, repeated frames, guessed actions), expiry, wipe and file mode, range mapping, core with a profile object, the showdown reader, and the analyzer's use of reads.
