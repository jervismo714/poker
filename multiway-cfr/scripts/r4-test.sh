#!/usr/bin/env bash
# Short check before the 6人-R4 switch (docs/vm-rollout-r4.md), run on the VM from the repo checkout while
# poker-exploit6 is STOPPED:
#
#     bash multiway-cfr/scripts/r4-test.sh
#
# Two 6-max seats side by side on the two cores for MINUTES (default 5) each, with the 6人-R3 shares
# (scripts/speed_bench.py) and the VM's own rules + EV lookup table (all rules-table-*.json.gz in WORKDIR merged):
#   old: exact spot keys (R3)          new: --coarse-spots --runouts 32 (R4)
# Prints traversals per second and how many visits each row gets (more = less noise per row). Writes only to /tmp.
set -uo pipefail
cd "$(dirname "$0")/.."
UNIT="${UNIT:-poker-exploit6}"
MINUTES="${MINUTES:-5}"
WORKDIR="${WORKDIR:-$HOME/exploit6}"
if [ "$(systemctl is-active "$UNIT")" = active ]; then
  echo "$UNIT is running: stop it first (the test needs both cores)"; exit 1
fi
OUT=$(mktemp -d /tmp/r4-test.XXXX)
PY=$(systemctl show -p ExecStart "$UNIT" | grep -o 'path=[^ ;]*' | head -1 | cut -d= -f2)
[ -x "${PY:-}" ] || PY=python3
export PYTHONPATH="$PWD/src"
"$PY" -m multiway_cfr.rules_table merge --workdir "$WORKDIR" --out "$OUT/vm-table.json.gz" || \
  cp data/rules-table-prewarm.json.gz "$OUT/vm-table.json.gz"
cp "$OUT/vm-table.json.gz" "$OUT/old.json.gz"
cp "$OUT/vm-table.json.gz" "$OUT/new.json.gz"
echo "running $MINUTES min, old and new side by side"
"$PY" scripts/speed_bench.py --minutes "$MINUTES" --mode table --table "$OUT/old.json.gz" > "$OUT/old.log" 2>&1 &
"$PY" scripts/speed_bench.py --minutes "$MINUTES" --mode table --table "$OUT/new.json.gz" --coarse-spots \
  --runouts 32 > "$OUT/new.log" 2>&1 &
wait
echo "== old (exact keys, R3) =="; tail -n 2 "$OUT/old.log"
echo "== new (coarse keys + runouts, R4) =="; tail -n 2 "$OUT/new.log"
echo "logs: $OUT"
