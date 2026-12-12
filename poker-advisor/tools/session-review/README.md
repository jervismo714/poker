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
