STATUS: DONE, DO NOT RUN AGAIN (rolled out 15 Dec 2026; poker-exploit6 has since been replaced by R6)

# VM rollout: 6人-R4 (coarse spot keys, runouts, steadier rows, mix promotion) on poker-exploit6

For the Claude Code session on Jervis's Mac (folder `~/poker`, ssh key `~/.ssh/oracle_poker`, user `ubuntu`). The VM
address is not in this public repo: use the one Jervis gave you. Background: `docs/exploit-history.md`.
Jervis approved this on 15 Dec, including restarting the 6-max learned rows from zero (audit items 1-4). Do not
reboot the VM. Do not touch `~/strategy-v12.pkl`, `~/exploit9` (the champion) or anything Screen Advisor.
Nothing here costs money.

Run each step as one ssh command (`ssh -i ~/.ssh/oracle_poker ubuntu@$VM '...'`) and keep the output for the report.

What changes: the seats' learned rows (`seat*.ckpt`, `strategy.pkl`) start again from zero with coarse spot keys,
so the scores drop for a while and climb back faster than R3 did. The promoted field (`field.pkl`, `league/`), the
history, the rules + EV lookup tables and every R3 opponent share stay. The run label becomes 6人-R4.

## 1. Pull and look

```bash
cd ~/poker-exploit9 && git pull -q && git log -1 --oneline
systemctl is-active poker-exploit6
df -h ~ | tail -n 1; du -sh ~/exploit6
grep SCORE ~/exploit6.log | tail -n 2
grep -E "traversals/s" ~/exploit6.log | tail -n 4
```

Free disk must be at least twice the `du` figure (the backup is a full copy).

## 2. Stop and back up everything (the restore point)

```bash
set -e
sudo systemctl stop poker-exploit6
B=~/exploit6-bak-r3-$(date -u +%Y%m%d-%H%M)
cp -a ~/exploit6 "$B"
cp /etc/systemd/system/poker-exploit6.service ~/poker-exploit6.service.bak-r4
ls "$B"/seat*.ckpt "$B"/strategy.pkl && du -sh "$B" && echo "backup: $B"
```

Write the backup folder name into the report. poker-exploit6 stays stopped until step 5.

## 3. The 10-minute test (old keys vs new keys side by side)

```bash
cd ~/poker-exploit9 && MINUTES=5 bash multiway-cfr/scripts/r4-test.sh 2>&1 | tee ~/r4-test.txt
```

Two 5-minute runs share the two cores, both with the VM's own lookup table: R3 settings, and R4 settings
(`--coarse-spots --runouts 32`). Each prints `table: N traversals ... = R/s` and
`rows (...): V visits per spot, P% of visits in spots seen 30+ times`. Expect the new run's V several times the old
one's and its P far higher (local 12-minute test: 24 vs 4.9 visits per spot, 83% vs 42%), and its R/s above the old one's
(local 4-minute test: old 63/s, R4 73/s; runouts cost ~10% per hand, the memos of this change win it back). If the new run crashed, stop here and do
step 7.

## 4. Move the R3 learned rows aside (from-zero restart of the 6-max layer)

```bash
set -e
mkdir -p ~/exploit6-r3-layer
cd ~/exploit6
mv seat*.ckpt strategy.pkl ~/exploit6-r3-layer/
ls ~/exploit6
```

Kept in `~/exploit6`: `field.pkl`, `league/`, `field-score.json`, `rotation.json`, `exploit-history.json`,
`rules-table-*.json.gz`, `rules-table-prewarm.json.gz`. A seat that still found an R3 checkpoint would refuse to start
("... keys its rows as 'exact', not 'coarse1'"), so this step cannot be skipped by mistake.

## 5. New unit and start

```bash
set -e
cd ~/poker-exploit9
U=/etc/systemd/system/poker-exploit6.service
PY=$(systemctl show -p ExecStart poker-exploit6 | grep -o 'path=[^ ;]*' | head -1 | cut -d= -f2)
$PY multiway-cfr/scripts/exploit_unit.py $U --flag coarse-spots --opt runouts=32 --opt row-margin=0.2 \
  --opt promote-on=mix --opt score-minutes=120 > /tmp/p6.service
for f in coarse-spots "runouts 32" "promote-on mix" rules-table dcfr "replay-hands /home/ubuntu/hands-bench.json" \
    "promote-guard aggro,real" "prefer-tag-preflop 2"; do grep -q -- "--$f" /tmp/p6.service || { echo "missing --$f"; exit 1; }; done
diff $U /tmp/p6.service || true
sudo cp /tmp/p6.service $U && sudo systemctl daemon-reload && sudo systemctl start poker-exploit6
sleep 90; systemctl is-active poker-exploit6; tail -n 8 ~/exploit6.log
```

If a `grep` check fails, nothing was changed: start the old unit with `sudo systemctl start poker-exploit6` and report.

## 6. What success looks like (check 15 minutes after the start, then after the first score, about 2 hours)

```bash
systemctl is-active poker-exploit6
grep -E "traversals/s" ~/exploit6.log | tail -n 6
grep -E "Traceback|Error|MemoryError|Killed" ~/exploit6.log | tail -n 5
ls -la --time-style=+%H:%M ~/exploit6/seat*.ckpt
free -m
grep SCORE ~/exploit6.log | tail -n 2
```

- `active`; each seat logs `... traversals/s, rules table answers H% ...` every 10 minutes, the rate close to the
  new run in step 3; fresh `seat*.ckpt` every 10 minutes; no traceback after the start.
- Memory: coarse keys make fewer rows than R3, so memory should be at or below R3's.
- The first `SCORE` line (about 2 hours in) is labelled 6人-R4 and includes `training mix X ± se (field Y)`. Early
  scores are low (few rows have 30+ visits yet); that is expected for the first day.

## 7. Rollback (crash loop, memory, anything broken): back to R3 exactly as it was

```bash
set -e
sudo systemctl stop poker-exploit6
B=$(ls -d ~/exploit6-bak-r3-* | tail -n 1); echo "restoring $B"
mv ~/exploit6 ~/exploit6-r4-failed-$(date -u +%Y%m%d-%H%M)
cp -a "$B" ~/exploit6
sudo cp ~/poker-exploit6.service.bak-r4 /etc/systemd/system/poker-exploit6.service
sudo systemctl daemon-reload && sudo systemctl start poker-exploit6
sleep 60; systemctl is-active poker-exploit6; tail -n 5 ~/exploit6.log
```

The R3 code paths are unchanged by this release (exact keys are still the default), so the old unit runs on the new
code. Keep the backup folder and `~/exploit6-r3-layer` until Jervis says R4 is better.

## 8. Report to Jervis

The backup folder name, the two test lines per run from step 3, the first two `traversals/s` lines after the start,
and later the first R4 `SCORE` line. Anything that went wrong, and whether you rolled back. Keep the VM address out of
anything committed.
