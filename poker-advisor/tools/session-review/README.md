# Session review

Review after play: reads the session log the mirror advisor writes (`~/poker-sessions/session-*.jsonl`, one line per hand) and makes a report you can open in the browser. Nothing here runs while you play.

```sh
cd poker-advisor
npm run review -- --open                 # newest log in ~/poker-sessions
npm run review -- path/to/session.jsonl  # a given log
npm run review -- --list                 # the logs you have
```

It prints a short summary in the terminal and writes `session-....html` next to the log.

## What the report shows

- **Session totals:** net result, bb/100, hands, hands won and lost, VPIP and PFR, and the same by position.
- **Biggest wins and losses**, with a link to each hand.
- **Lost at showdown:** your hand, the cards the opponent turned face up, and the board.
- **Played differently from the advice:** streets where what you did (fold / check or call / bet or raise) was not what the overlay advised on your turn, with the hand's result.
- **All hands:** position, cards, board, result, what you did and what was advised on each street; filters for lost, differs from advice, showdown and incomplete.

## What it cannot tell (shown as such, never guessed)

- A board card the reader never read shows as `??` and the hand is marked incomplete.
- The result is your next hand's starting stack minus this hand's. It is left out (n/a) when your stack was not read, when the stack jumps by more than the pot (a rebuy or top-up), or across a pause of more than 5 minutes. The last hand uses the last stack seen in it (marked `*`).
- What you did is worked out from the chips seen in front of you, so a quick call can be missed ("not seen").
- On a chips table without the overlay's "1 BB =" setting, results are in chips and bb/100 is not shown.

## Opponents, offline

Normal review imports the selected log and shows the opponents in it. The observed column uses all logs previously reviewed in the same folder for each matching identity. Review each older log once to include it. Earlier v1 logs without action history still show the hero report. They cannot supply opponent statistics. Replaying a hand with the same UID adds nothing.

- VPIP counts preflop chips above the player's blind or initial first-to-act 2 BB straddle. Limps and small blind completes count. A checked big blind counts as a decision with no VPIP. Big blind walks are excluded from both VPIP and PFR, including for the hero. PFR counts a raise above the previous high bet.
- A 3-bet opportunity requires acting or folding after exactly one raise seen in an earlier frame. A simultaneous response has unknown order. A continuation bet is the last preflop raiser's first bet into an unopened flop. AF counts postflop bets and raises over calls, including a bet later raised.
- Each fraction gives the numerator and known opportunities plus an unknown count. Percentages require 20 known opportunities per stat. Missing positions, late starts, raw chip units and gaps can leave decisions unknown. A shutdown or pause over five minutes cuts off the open street. Completed streets remain usable. Only completed hands advance verification.
- In **All hands**, expand **Keys** for the hand UID and seat keys. To correct a shown pair or position, use `npm run review -- LOG --fix UID KEY shown=AsKd` or `pos=BB`. A correction appends to the log. The last correction per field wins when reviewing it. Two matching reads and an identified seat are required for automatic reveals. Conflicting cards are omitted. Cards shown at showdown are only the hands that got there; they are not this player's range.

### Manual verification

Open **Edit or clear** under an opponent. Enter the source profile's values, choose an operation and interval, and prepare the command. Run it from `poker-advisor/` and reload the report. The HTML is local and static, so preparing the command alone saves nothing. You can also use the CLI directly.

```sh
npm run review -- --snapshot ID hands=51 vpip=52.08 pfr=31.25 won=27.45
npm run review -- --snapshot ID hands=52 won=28 --scope table
npm run review -- --snapshot-clear ID --scope table
npm run review -- --verify-every 10
```

Use the ID printed in the report. Each entry replaces the selected scope (default `session`, alternative `table`). Select that scope on subsequent reviews. Omitted values stay blank, so include all values you want to keep. Hands must be whole and nonnegative. Percentages accept 0–100 with up to two decimals. Source percentages can use different denominators. They are never converted into counts or combined with observed counts. Observed won percentage is unavailable because the recorder has no reliable pot winner.

A snapshot verifies through the latest completed hand reviewed for that identity. **Due** appears every 15 distinct completed hands by default (`--verify-every` accepts 10–20 per run). **Unreliable** flags missing actions or uncertain identity, including session-only IDs, conflicting seat IDs and unidentified observations in the same place. New reminders appear once in the terminal and report, then stay listed quietly until verification. Clearing preserves history and removes the verification point.

### Local data

The recorder adds raw chip changes and seat metadata to the session log. Existing name readings are used only to compute a salted identifier. Matching across sessions requires the same normalized OCR text and exact name fingerprint. Small changes may split one person into separate groups. A fingerprint alone uses a session-specific ID. Without identity evidence, actions contribute only to unattributed totals. No names or pictures are saved by this feature.

The log folder (normally `~/poker-sessions`) holds the private `.salt` and an `opponents/` directory (0700) containing `observations.jsonl`, append-only `snapshots.jsonl` and announced keys in `prompts.jsonl`. Files and reports are private (0600). Keep the salt to preserve matching across sessions. Review one log at a time. These files are never used by live advice.
