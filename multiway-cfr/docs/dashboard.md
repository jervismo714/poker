# Hosted dashboard

`scripts/monitor.py --static OUT.html` builds https://jervismo714.github.io/poker/dashboard/ from the
`cotrain-data` release alone. The Oracle VM rebuilds it every 10 minutes (`scripts/publish_dashboard.sh`,
which pulls `main` first, so a change to `monitor.py` goes live with no VM step); `dashboard.yml` is the backup.

The page is written for someone who does not know what runs behind it, in plain Cantonese:

1. A green band: what the bot is in one sentence, and each table's newest score, large, in words.
2. 而家訓練緊: one card per table (9 人枱, 3 人枱) for its newest run: training or silent (no score for
   4 hours), training speed (iterations per hour of wall time over the last three versions, scoring
   time included; shown once a run has two versions), the scores against rules + EV, TAG regulars and the mixed table as number, ± range and a verdict
   (明顯贏 / 明顯輸 / 未分勝負 when the 95% range covers 0), a chart of the run's versions, how it plays
   (VPIP and friends, explained), the run's settings, and the 冠軍 when one was promoted.
3. 點睇啲數字？: bb/100, ±, duplicate scoring, the opponents, and why tables are not comparable.
4. 訓練電腦: CPU, memory, uptime of the VM (from `stats.json`), with a warning when it stops reporting.
5. 舊紀錄 (folded): every earlier run, and the paused self-play system with its English technical pages
   (the rules + EV comparison and the machines ledger).

Dropped from the page in Dec 2026: the composite strength index, the 2 TAG and per-opponent self-play
scores, the warm vs cold start curve, the CPU / memory / swap history charts and the service table. Their
data is still published to the release.
