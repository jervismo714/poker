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
- A call that closes the betting goes straight into the pot, so its chips are often never seen in front of you. When you faced a bet and stayed in (a later street or a later fold), the review counts it as a call; on the last street it does so only when your stack dropped by exactly that amount. These show as "(from the chips that went in)" and count in what a fold lost.
- The log keeps the advisor's last advice on each street. When that advice cannot fit the bet you faced (an open raise smaller than the bet, or a check while facing a bet), it was not updated for your later decision: it shows as not updated and is not compared. After a fold or an all-in, no later street is shown. A bet that was raised and then called is compared as the call.
- A deal the recorder split in two (a capture break mid-hand) shows as one hand: a later record with the same two hole cards, within 90 seconds, a higher tracker count, no board card read differently, and either not started from a deal or sharing a board card, adds its streets, board cards and final stack to the first part. The terminal summary counts the parts joined. Opponents' actions after the split are not joined.
- The result is your next hand's starting stack minus this hand's. It is left out (n/a) when your stack was not read, when the stack jumps by more than the pot (a rebuy or top-up), or across a pause of more than 5 minutes. The last hand uses the last stack seen in it (marked `*`).
- What you did is worked out from the chips seen in front of you, so a quick call can be missed ("not seen").
- On a chips table without the overlay's "1 BB =" setting, results are in chips and bb/100 is not shown.

## Next to the trained bot (preflop)

If the folder with the log holds `bot-chart-6max.json` (or you pass `--bot FILE`), the report also shows, for hands at 4 to 7 players, what the 6-max bot would do before the flop in your spot, and lists where you played differently. It covers two spots only: first in (everyone before you folded), and facing one open with everyone in between folded. A seat maps to the 6-max seat with the same number of players left to act behind it. Limps, callers before you, re-raises before you and an unclear order are left out. The bot was trained against scripted bots, so the chart shows what beat them, not sound play; "base" marks hands the bot has not trained yet.

Make the chart on the training machine and copy it next to your logs:

```sh
python -m multiway_cfr.review_chart --champion ~/exploit9/champion.pkl --strategy ~/exploit6/strategy.pkl --label 6人-R1-v1 --out ~/bot-chart-6max.json
```

## The bot over every hand, offline

`multiway-cfr/scripts/session-bot.sh USER@HOST` replays every hand in `~/poker-sessions` through the trained 6-max bot on every street and prints three totals over the same hands: what you actually won, what following the advisor would have won, and what the bot would have won. It copies the run's `strategy.pkl` (and once the 3-player champion) from the training machine into `~/poker-bot`, pulls this checkout, writes the hands with `node tools/session-review/export-hands.js` and runs `python -m multiway_cfr.session_bot` (Python 3.10 or newer).

Where the bot or the advisor does what you did, the hand goes on as it really went; where it does something else, the rest is an estimate (a fold is exact; a call or a bet is settled by equity against a range on the real board). A second pair of totals takes your luck out of those hands by estimating your own line the same way, which is the fairer comparison. Hands whose seats could not be placed, older logs without seats, and hands whose result is unknown are left out and counted. Review only, after play.

### A fixed benchmark on your own hands

The same replay can score every new version of the 6-max bot on one unchanging set of your hands. Copy a snapshot of `~/poker-bot/hands.json` (written by `session-bot.sh`) to the training machine, outside the run's work folder and outside any checkout, and start the trainer with `--replay-hands` pointing at it. After each hourly score the bot replays those hands and the history keeps only the totals: the bot's result minus yours with luck taken out (`replay_mean` ± `replay_se`, bb/100; above 0 the bot would have done better), the same for following the advisor, how often each did not fold at the first preflop decision, how often the bot took your kind of action, and a short digest of the hand file so a changed set shows. No card, board or hand number leaves the machine; the dashboard shows the totals under "重播你嘅真實手牌". The version that was latest when the benchmark is turned on gets a score at start-up. On about 300 hands the replay takes seconds.

### Training the bot on your own hands, offline

`multiway-cfr/scripts/hand-train.sh USER@HOST` gives the 6-max bot extra training on the spots of the hands in `~/poker-sessions`: each round takes one of your hands, seats the bot where you sat, deals your two cards and the board cards that were seen (the rest at random) and lets it try every action against opponents built from your tables' pooled numbers (`styles.RealPool`: loose, limps a lot, calls raises wide, folds about half the time to a bet). It continues from the run's bot (a spot keeps the old choice unless the new rounds show a better one) and writes the result to `~/poker-bot/strategy-hands.pkl`; the training machine's bot is not changed. One hand in five is kept out of training, and the report compares the old and the new bot on those kept-out hands (the same luck-evened estimate as `session-bot.sh`) and at duplicate tables of the real-table opponent, the TAG regular and the aggro station. A few hundred hands give a rough answer, not a proof: the first run, on 297 hands, found no gain (the new bot matched the old one on the kept-out hands and lost a little at the duplicate tables), so treat it as a check to repeat when more hands are recorded. `ITERATIONS=240000` trains longer; `VILLAINS=real=1` trains against the real-table opponent alone (the default mixes in the TAG regular and the aggro station).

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

### Results report

The HTML report has a filter panel (date range, table size, stake when recorded, include estimated results), an overview, a cumulative-profit chart over hands with a result, and a results table grouped **By Position / By Session / By Date** with **Basic / Advanced** columns. Filters apply to Overview, Results and Opponents. Hands and the terminal summary cover the full session and exclude estimates from totals and rankings. Mixed BB and chip results have no combined profit, chart or ranking. Each hand shows its own unit. By Table is disabled: the log has no table id. MP = HJ and LJ, EP = UTG and earlier; SB/BTN (heads-up) and unknown positions get their own rows.

How each hand's profit is found (`method` in the hand list), best first:
1. **exact**: `endStack`, the hero stack once it read the same on 3 frames in a row after the next deal (payout finished). Not available for the last hand of a session.
2. **stack-delta**: the next hand's starting stack, only when that hand directly follows (hand ids are consecutive; a hand dropped from the log no longer shifts profit onto its neighbour).
3. **action-based**: a fold, so minus the chips put in over the streets.
4. **estimated**: the last stack seen in the hand, which can be before the payout. Left out of totals unless "Include estimated results" is ticked, and marked `*`.

The recorder uses the same balance for the previous payout and the next opening stack, including chips already posted. Three consecutive preflop readings must agree in the previous hand's unit. Unread frames and unit changes restart confirmation. If the balance remains uncertain, the recorder marks the affected boundaries with `endUncertain` and `startUncertain`. Both hands need checking and stay out of totals. A profitable fold always needs checking.

Stack-based results are cross-checked against what the hero put in (blinds, calls, bets, raises): the result must lie between losing that and winning the pot, and a fold must equal minus it. If not, the hand is **needs check**: no profit is used for it and the overview counts it. Antes are not visible to the recorder, so they are in neither figure. A blind the client already took off the stack is added back (`startAdded` in the log). Rebuys and top-ups (stack growing more than the pot) are still rejected. Pot winner and rake are not recorded, so the cross-check is a range, not an exact match.

Profit in BB needs a big-blind log or the `bb` setting recorded in the log; chips need a chips log or `bb`. Anything else shows **unknown**, never 0. Recorder fields added to `v:1` (additive; old logs still parse): `endStack`, `startAdded`, `bb`.
