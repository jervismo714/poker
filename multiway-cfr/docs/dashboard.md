# Hosted dashboard

`scripts/monitor.py --static OUT.html` builds https://jervismo714.github.io/poker/dashboard/ from the
`cotrain-data` release alone. The Oracle VM rebuilds it every 10 minutes (`scripts/publish_dashboard.sh`,
which pulls `main` first, so a change to `monitor.py` goes live with no VM step); `dashboard.yml` is the backup.

The page is written for someone who does not know what runs behind it, in plain Cantonese:

1. A green band: what the bot is in one sentence, and each table's newest score, large, in words.
2. 而家訓練緊: one card per table (9 人枱, 3 人枱) for its newest run: training or silent (no score for
   4 hours), training speed (iterations per hour of wall time over the last three versions, scoring
   time included; shown once a run has two versions), the scores against rules + EV, TAG regulars and the mixed table as number, ± range and a verdict
   (明顯贏 / 明顯輸 / 未分勝負 when the 95% range covers 0), a chart of the run's versions, the run's settings, and the 冠軍 when one was promoted.
   When the table had a run before this one, the chart's x axis is time: the previous run's last 12 versions are
   drawn faded, a dashed line marks when the current run started, and no line joins the two runs (a run with new
   settings, such as 6人-R4 with its learned rows reset, starts lower and that is not a drop). While the current run
   has 6 versions or fewer, a line under the chart says so. The start time is the 6-max trainer's `started_at` in
   `stats.json` when it falls between the two runs' scores; it is kept in `dashboard/run-starts.json`
   (`monitor.py --run-starts`), so a later restart does not move it. Without one the line sits between the runs and
   呢輪開始 shows the first score's time.
3. 每個 bot 點打？: per table size, the play stats a poker app shows (牌局, VPIP, PFR, 贏 = share of hands that
   won chips, C-Bet, 3-bet, WT = went to showdown after the flop, WSD) for the strongest AI version (the champion
   when it has stats, otherwise the best average of its rules + EV, TAG and mixed-table scores) and for every rule
   opponent (rules + EV, TAG, LAG, nit, station, and a raise-every-hand test bot). Each column header shows a rough
   range for a solid human regular; a number above it gets an orange chip with ▲, one below it a blue chip with ▼.
   The AI row is tinted and set apart from the opponents, hands played sit under each name, and the name column
   stays put while the numbers scroll sideways on a phone. Every bot plays one seat per deal in turn with rules + EV
   everywhere else. The AI row is the stats stored with its score; the rule bots' rows come from
   `dashboard/bot-stats.json`, which the `bot-stats` workflow measures with the code on main whenever that code
   changes (`python -m multiway_cfr.botstats --out dashboard/bot-stats.json`; the file records a code hash).
4. 點睇啲數字？: bb/100, ±, duplicate scoring, the opponents, and why tables are not comparable.
5. 訓練電腦: CPU, memory, uptime of the VM (from `stats.json`), with a warning when it stops reporting.
6. 舊紀錄 (folded): every earlier run, and the paused self-play system with its English technical pages
   (the rules + EV comparison and the machines ledger).

Dropped from the page in Dec 2026: the composite strength index, the 2 TAG and per-opponent self-play
scores, the warm vs cold start curve, the CPU / memory / swap history charts and the service table. Their
data is still published to the release.

### Leak checks and the LAG score

Every scored version also reports, at the rules + EV table (`playstats.observe`), four leak checks, shown as extra
columns in the bot table for the AI row and every rule opponent:

- **盲位 3-bet** (`blind_threebet`): re-raises from the small or big blind against one raise.
- **被 3-bet 棄牌** (`fold_to_threebet`): folds after its own raise is re-raised.
- **對半池注棄牌** (`fold_to_half_pot`): folds after the flop to one bet of about half the pot (a menu size of 40-60%).
- **河牌詐唬** (`river_bluff`): river bets and raises made with a hand whose cards add nothing to the board (the same
  hand class as the board alone, at most two pair), as a share of all its river bets and raises.

These have no "common range" on the page, so they are never coloured. The trainer also scores each version against
a table of LAG players (`lag_mean`, `--lag-deals`, default the mixed-table deals; 0 skips it), drawn as a third line
in the run chart and a score box. The LAG score is reported only: it is not a run setting and does not start a run.
