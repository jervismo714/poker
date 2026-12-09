#!/usr/bin/env bash
# Play the heads-up Hold'em bot against Slumbot and publish the result for the hosted dashboard.
# Run it from a computer that can reach slumbot.com (the cloud sandbox cannot), e.g. daily from cron/launchd:
#   holdem-cfr/scripts/benchmark_slumbot.sh path/to/strategy.pkl [hands] [bot name]
# Needs a GitHub token that can write releases (same as `cotrain.py`); see multiway-cfr/COLLABORATE.md.
set -euo pipefail
py="${PYTHON:-python3}"  # under cron/launchd set PYTHON to the venv python that has holdem_cfr and requests
strategy="${1:?usage: benchmark_slumbot.sh STRATEGY.pkl [HANDS] [BOT NAME]}"
hands="${2:-1000}"
name="${3:-holdem-cfr heads-up bot}"
root="$(cd "$(dirname "$0")/../.." && pwd)"
out="$(mktemp -t slumbot.XXXXXX.json)"
trap 'rm -f "$out"' EXIT
"$py" -m holdem_cfr.slumbot "$strategy" --hands "$hands" --json "$out" --bot "$name" | tail -3
"$py" "$root/multiway-cfr/cotrain.py" slumbot "$out"
