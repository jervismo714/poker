STATUS: NOT APPROVED (prepared only; ask Jervis before starting any training run)

# Mac: controlled P1a, rules + EV share against the real-table share

Question: does training more against rules + EV and less against RealPool recover the rules + EV score, compared with
simply training on? Shares (field residual included, 100%):

| opponent | control (R4 mix) | trial |
|---|---:|---:|
| Rules + EV | 20 | 40 |
| RealPool | 30 | 10 |
| AggroStation, TAG | 10 each | 10 each |
| Population, LAG, CounterTag, Shover | 5 each | 5 each |
| field / league | 10 | 10 |

Both arms start from one copy of the latest R4 state (seat checkpoints, field, league, caches, and the rules tables and
rotation when copied), use the unit's flags, the same champion and opponent versions, `--promote-hold` (the field is
never written) and no upload. A fresh copy from the VM is a read on the VM: ask first; without it the arms start from
the 15 Dec copy with the pre-filled rules table.

## Run (one arm at a time, from `multiway-cfr/`)

```sh
S=~/poker-compare/<state copy>; O=~/poker-compare/p1a-$(date +%Y%m%d)
for arm in control trial; do
  PYTHONPATH=src caffeinate -i python3 scripts/p1a.py run $arm --state $S/r4 --champion $S/champion.pkl \
    --unit $S/unit-r4.service --out $O --hours 72 --approved
done
```

Without `--approved` it only prints the command. Watch `vm_stat` swap-outs; if the Mac swaps, stop and say so.
72 h per arm is six days in all.

## Review at 24 h and 72 h

1. Equal traversals per seat: `PYTHONPATH=src python3 scripts/p1a.py match $O 24` (then 72).
2. Score both matched arms on one new set of deals, a new output directory per arm and review:
   `python3 -m multiway_cfr.export_compare --layer R4=$O/matched-24h/control --champion ... --unit ... --variants A,C
   --seed-offset 1000000 --out $O/eval-24h-control` (same for `trial`), then pair trial minus control per deal with
   `export_compare.paired` on the `R4-C-<opponent>.json` files. `match` output has no field or league files: copy
   `field.pkl` and `league/` from the state copy when variants B or W are wanted.
3. Then equal CPU time (the 24 h / 72 h snapshots themselves), reported beside it.
4. Also report: traversals by seat, rows used, how often each arm's action differs from the starting export
   (`leaks.compare` with `other=`), regret sizes, VPIP / PFR / 3-bet.

An unchanged score after 72 h is inconclusive if few high-impact rows changed or the interval is wider than the
effect looked for (about ±10 bb/100 on rules + EV needs ~6,400 deals).
