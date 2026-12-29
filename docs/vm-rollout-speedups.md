STATUS: DONE, DO NOT RUN AGAIN (15 Dec 2026, CPython kept; poker-exploit6 has since been replaced by R6)

# VM rollout: lookup-table rules bot, PyPy, DCFR (poker-exploit6)

For the Claude Code session on Jervis's Mac (folder `~/poker`, ssh key `~/.ssh/oracle_poker`, user `ubuntu`). The VM
address is not in this public repo: use the one Jervis gave you. Read `CLAUDE.md` ("Training speed") first.
Jervis asked for this rollout (15 Dec); the replay benchmark `--replay-hands /home/ubuntu/hands-bench.json` stays on.
Rules share stays 0.2. Do not reboot the VM. Do not touch `~/strategy-v12.pkl` or anything Screen Advisor.

Run each step as one ssh command (`ssh -i ~/.ssh/oracle_poker ubuntu@$VM '...'`) and keep the output for the report.

## 1. Pull and note the speed before

```bash
cd ~/poker-exploit9 && git pull -q && git log -1 --oneline
systemctl is-active poker-exploit6
grep -E "seat [0-9]+: .* traversals" ~/exploit6.log | tail -n 8
free -m
```

The old log lines have no rate; the rate is the difference of two lines of the same seat divided by the minutes
between them (saves are every 10 minutes).

## 2. The 10-minute test (stops poker-exploit6 for about 13 minutes, then starts it again unchanged)

```bash
cd ~/poker-exploit9 && bash multiway-cfr/scripts/speed-test.sh 2>&1 | tee ~/speed-test.txt
systemctl is-active poker-exploit6
```

It installs PyPy to `~/pypy` (no sudo; skipped with a note if the download fails), takes the pre-filled table
(`multiway-cfr/data/rules-table-prewarm.json.gz`), runs CPython and PyPy with the real rules bot (5 min), then
with the lookup table (5 min), then checks the table against the real rules bot. The end of `~/speed-test.txt` has
one line per run (`... = N/s`) and the agreement (`pre: ... same action as the real bot X%`, same for `post`).
Expect the table runs clearly faster than the real ones and preflop agreement near 100%, postflop near 90%
(local test: pre 82% answered / 100% same, post 56% answered / 89.6% same; real 23.7/s vs table 113.9/s on x86).
If `poker-exploit6` is not `active` afterwards: `sudo systemctl start poker-exploit6`.

## 3. Switch the unit on (lookup table + DCFR, PyPy if step 2 installed it)

```bash
set -e
cd ~/poker-exploit9
U=/etc/systemd/system/poker-exploit6.service
cp $U ~/poker-exploit6.service.bak-speed
PY=$(systemctl show -p ExecStart poker-exploit6 | grep -o 'path=[^ ;]*' | head -1 | cut -d= -f2)
SRC=$($PY -c 'import multiway_cfr, os; print(os.path.dirname(os.path.dirname(os.path.abspath(multiway_cfr.__file__))))')
cp multiway-cfr/data/rules-table-prewarm.json.gz ~/exploit6/rules-table-prewarm.json.gz
OPTS=(--flag rules-table --flag dcfr)
if [ -x ~/pypy/bin/pypy3 ] && PYTHONPATH=$SRC ~/pypy/bin/pypy3 -c 'import multiway_cfr.exploit'; then
  OPTS+=(--python /home/ubuntu/pypy/bin/pypy3 --env PYTHONPATH=$SRC)
fi
$PY multiway-cfr/scripts/exploit_unit.py $U "${OPTS[@]}" > /tmp/p6.service
grep -q -- "--rules-table" /tmp/p6.service && grep -q -- "--dcfr" /tmp/p6.service
grep -q -- "--replay-hands /home/ubuntu/hands-bench.json" /tmp/p6.service
grep -o -- "--rules-share [0-9.]*" /tmp/p6.service || echo "rules share: default"
diff $U /tmp/p6.service || true
sudo cp /tmp/p6.service $U && sudo systemctl daemon-reload && sudo systemctl restart poker-exploit6
sleep 60; systemctl is-active poker-exploit6; tail -n 5 ~/exploit6.log
```

If any `grep -q` fails, stop: nothing was changed (the copy happens after the checks).

## 4. What success looks like (check 12 to 15 minutes after the restart, then after the hourly score)

```bash
systemctl is-active poker-exploit6
grep -E "traversals/s" ~/exploit6.log | tail -n 6
grep -E "Traceback|Error|MemoryError|Killed" ~/exploit6.log | tail -n 5
ls -la --time-style=+%H:%M ~/exploit6/seat*.ckpt ~/exploit6/rules-table-*.json.gz
free -m
grep SCORE ~/exploit6.log | tail -n 2
```

- `active`; each training seat logs `seat N: ... traversals, ..., R traversals/s, rules table answers H% (...)` every
  10 minutes, R well above the step-1 rate and H rising toward 70-90%.
- Fresh `seat*.ckpt` and `rules-table-<seat>.json.gz` every 10 minutes; no traceback after the restart (a
  `SystemExit: 0` from the old process is normal).
- Memory stays well below the VM's total (PyPy uses more than CPython).
- The next hourly `SCORE` line appears as before, with the replay (`on your N recorded hands`). The run label stays
  6人-R3 (none of these switches is a run setting).

## 5. Rollback (any problem: crash loop, memory, scores look broken)

```bash
sudo cp ~/poker-exploit6.service.bak-speed /etc/systemd/system/poker-exploit6.service \
  && sudo systemctl daemon-reload && sudo systemctl restart poker-exploit6 && sleep 30 \
  && systemctl is-active poker-exploit6
```

Checkpoints written under PyPy load under CPython, so nothing else needs undoing. The `rules-table-*.json.gz` files
are only read with `--rules-table` and can stay. DCFR only rescaled the tables (no data lost). To keep the table and
PyPy but drop DCFR: `exploit_unit.py $U --drop dcfr`, same backup/copy/restart steps.

## 6. Report to Jervis

The before rate (step 1), the four test rates and the agreement (step 2), whether PyPy is on, the first two
`traversals/s` lines after the switch, and anything that went wrong. Keep the VM address out of anything committed.
