#!/usr/bin/env bash
# The 10-minute training speed test on the VM (run from the repo checkout, as the trainer's user):
#
#     bash multiway-cfr/scripts/speed-test.sh
#
# It stops poker-exploit6 for the test and starts it again afterwards with the same unit (also on an error or
# Ctrl-C), so the trainers lose at most their last --save-minutes of work. Two 5-minute rounds, two runs side by
# side on the two cores, each one 6-max seat with the 6人-R3 shares (scripts/speed_bench.py):
#   round 1: CPython and PyPy, real rules bot      round 2: CPython and PyPy, lookup table (--rules-table)
# The table starts from the pre-filled one in the repo (multiway-cfr/data/rules-table-prewarm.json.gz). Without PyPy
# (scripts/pypy-setup.sh failed) the PyPy runs are skipped. Then checks the pre-filled table against the real rules bot
# (about 2 more minutes). Prints the traversals per second of each run and the agreement at the end.
set -uo pipefail
cd "$(dirname "$0")/.."
UNIT="${UNIT:-poker-exploit6}"
MINUTES="${MINUTES:-5}"
OUT=$(mktemp -d /tmp/speed-test.XXXX)
PY=$(systemctl show -p ExecStart "$UNIT" | grep -o 'path=[^ ;]*' | head -1 | cut -d= -f2)
[ -x "${PY:-}" ] || PY=python3
SRC=$("$PY" -c 'import multiway_cfr, os; print(os.path.dirname(os.path.dirname(os.path.abspath(multiway_cfr.__file__))))' 2>/dev/null || echo "$PWD/src")
PYPY=$(bash scripts/pypy-setup.sh 2>"$OUT/pypy-setup.log" | tail -n 1) || PYPY=""
[ -n "$PYPY" ] || { echo "PyPy not available (see $OUT/pypy-setup.log); CPython only"; }
cp data/rules-table-prewarm.json.gz "$OUT/prewarm.json.gz" 2>/dev/null || echo "no pre-filled table: the table runs start empty"

was_active=$(systemctl is-active "$UNIT")
restart() { [ "$was_active" = active ] && sudo systemctl start "$UNIT"; echo "$UNIT: $(systemctl is-active "$UNIT")"; }
trap restart EXIT
[ "$was_active" = active ] && sudo systemctl stop "$UNIT"

run() {  # name interpreter mode
  local table=()
  if [ "$3" = table ]; then
    [ -f "$OUT/prewarm.json.gz" ] && cp "$OUT/prewarm.json.gz" "$OUT/$1.json.gz"
    table=(--table "$OUT/$1.json.gz")
  fi
  PYTHONPATH="$SRC" "$2" scripts/speed_bench.py --minutes "$MINUTES" --mode "$3" "${table[@]}" > "$OUT/$1.log" 2>&1
}
for mode in real table; do
  echo "round $mode: $MINUTES min"
  run "cpython-$mode" "$PY" "$mode" &
  [ -n "$PYPY" ] && run "pypy-$mode" "$PYPY" "$mode" &
  wait
done
if [ -f "$OUT/prewarm.json.gz" ]; then  # the lookup table against the real rules bot, on spots it was not filled from
  mkdir -p "$OUT/check" && cp "$OUT/prewarm.json.gz" "$OUT/check/rules-table-prewarm.json.gz"
  PYTHONPATH="$SRC" "$PY" -m multiway_cfr.rules_table check --workdir "$OUT/check" --traversals 30 > "$OUT/check.log" 2>&1
fi
echo "== results (traversals per second, one seat each, two runs sharing the 2 cores) =="
for f in "$OUT"/cpython-real.log "$OUT"/pypy-real.log "$OUT"/cpython-table.log "$OUT"/pypy-table.log; do
  [ -f "$f" ] && echo "$(basename "$f" .log): $(tail -n 1 "$f")"
done
[ -f "$OUT/check.log" ] && { echo "== lookup table vs real rules bot =="; cat "$OUT/check.log"; }
echo "logs: $OUT"
