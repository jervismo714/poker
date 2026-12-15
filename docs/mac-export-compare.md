STATUS: READY

# Mac: paired comparison of the 6-max exports (15 Dec 2026)

For a Claude Code session on Jervis's Mac (folder `poker`). Jervis approved this on 15 Dec: compare on the Mac, from
COPIES of the VM's R3 and R4 checkpoints, with the originals untouched. The VM is only read (ssh, scp): no unit
change, no `git pull` there, no restart, never a reboot. Nothing here is committed: the copies and results stay in
`~/poker-compare/` (checkpoints, field and champion are private training data, and `*.pkl`/`*.ckpt` never go in git).

What it answers first (Jervis's three questions):

1. R4 with the TAG slack off (variant D) and the TAG preference off (E) against the current export (C): is the
   learned strategy held down by the export?
2. R4 against RealPool with fair sizes (`real`) and with the old sizing tell (`real-legacy`), old and new all-in
   settlement: how much of `real` +156 is real?
3. R4 against the bare base (A), paired per deal: has training made it stronger?

## 1. Copy (read only on the VM)

```sh
VM=ubuntu@<VM>; K=~/.ssh/oracle_poker     # the address is in your own notes, never in this repo
D=~/poker-compare/$(date +%Y%m%d-%H%M); mkdir -p $D/r4 $D/r3
ssh -i $K $VM 'du -sh ~/exploit6 ~/exploit6-r3-layer ~/exploit9/champion.pkl; cd ~/poker-exploit9 && git log -1 --oneline' | tee $D/vm-info.txt
ssh -i $K $VM 'systemctl cat poker-exploit6' > $D/unit-r4.service
ssh -i $K $VM 'cat ~/poker-exploit6.service.bak-r4' > $D/unit-r3.service     # the unit the R3 rows were trained under
scp -i $K "$VM:exploit6/seat*.ckpt" "$VM:exploit6/field.pkl" "$VM:exploit6/field-score.json" "$VM:exploit6/field-sides.json" $D/r4/
scp -i $K -r "$VM:exploit6/league" $D/r4/
scp -i $K "$VM:exploit6-r3-layer/seat*.ckpt" $D/r3/
scp -i $K "$VM:exploit9/champion.pkl" $D/
ssh -i $K $VM 'sha256sum ~/exploit6/field.pkl ~/exploit9/champion.pkl' > $D/vm-fixed.sha
(cd $D && shasum -a 256 r4/* r3/* champion.pkl > local.sha); cat $D/vm-fixed.sha; grep -E 'field.pkl|champion' $D/local.sha
chmod -R a-w $D/r4 $D/r3 $D/champion.pkl
```

Checkpoints are saved with a temporary file and a rename, so a copy taken while training runs is a whole file. The
field and champion hashes must match the VM's; the seat checkpoints keep changing there, so record theirs locally.
If the free space on the Mac is below twice `du`, stop and say so.

## 2. Run

```sh
cd ~/poker && git pull --ff-only && cd multiway-cfr
python3 -m pytest -q tests/test_export_compare.py           # 4 pass
```

Stage 1, the three questions (about 1.5-2 h at `--jobs 4`; the rules + EV jobs are the slow ones):

```sh
PYTHONPATH=src caffeinate -i python3 -m multiway_cfr.export_compare --layer R4=$D/r4 \
  --unit R4=$D/unit-r4.service --champion $D/champion.pkl --out $D/results \
  --variants A,A0,B,C,D,E --opponents rules,real,real-legacy --old-scorer --jobs 4 2>&1 | tee -a $D/run.log
```

Add `--trust-unsigned` only if the unit's ExecStart has it. Before stage 2, `git pull` in the repo: variants X3 (fix 3)
and X4 (fix 4) came after stage 1 started. Stage 2, everything (same `--out`: finished jobs are skipped, so a stopped
run resumes):

```sh
PYTHONPATH=src caffeinate -i python3 -m multiway_cfr.export_compare --layer R4=$D/r4 --layer R3=$D/r3 \
  --unit R4=$D/unit-r4.service --unit R3=$D/unit-r3.service --champion $D/champion.pkl --out $D/results \
  --jobs 4 2>&1 | tee -a $D/run.log
```

Stage 3, unseen deals for the best candidate (pick by stage 2's rules + EV and `real` scores) against A and C:

```sh
PYTHONPATH=src caffeinate -i python3 -m multiway_cfr.export_compare --layer R4=$D/r4 --unit R4=$D/unit-r4.service \
  --champion $D/champion.pkl --out $D/results-unseen --variants A,C,<best> --seed-offset 500000 --jobs 4
```

Watch memory with `top -o mem` during the first minutes; if the Mac swaps, stop it and rerun with `--jobs 2`.

## 3. Report back

`$D/results/report.md` (and `results-unseen/report.md`), `$D/vm-info.txt`, the row counts printed at the start, and the
seconds / peak MB columns. Also training speed and memory per training fix (one seat, 5 minutes each, as the VM trains;
first line = the VM today, then RealPool fix, exact river, monster read, new lineups):

```sh
PYTHONPATH=src python3 scripts/speed_bench.py --minutes 5 --coarse-spots --runouts 32 --real-legacy-sizes
PYTHONPATH=src python3 scripts/speed_bench.py --minutes 5 --coarse-spots --runouts 32
PYTHONPATH=src python3 scripts/speed_bench.py --minutes 5 --coarse-spots --runouts 32 --exact-river
PYTHONPATH=src python3 scripts/speed_bench.py --minutes 5 --coarse-spots --runouts 32 --monster-on-board
PYTHONPATH=src python3 scripts/speed_bench.py --minutes 5 --coarse-spots --runouts 32 --new-lineups
```

Do not change anything on the VM, do not resume promotion, do not publish results anywhere but this report.
