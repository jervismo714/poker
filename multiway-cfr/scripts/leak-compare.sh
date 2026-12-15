#!/bin/sh
# Read only: where the trained 6-max bot loses against rules + EV compared with the untrained base it started from.
# Runs on the player's own computer; nothing is sent anywhere and no service on the training machine is touched.
#
#   sh multiway-cfr/scripts/leak-compare.sh USER@TRAINING-HOST [DEALS]
#
# Copies the run's strategy.pkl (each time) and the 3-player champion (once) from the training machine with the key
# ~/.ssh/oracle_poker into ~/poker-bot, updates this checkout, then prints the gap and its biggest groups.
# All groups: ~/poker-bot/leaks.json.
set -eu
host=${1:?usage: leak-compare.sh USER@TRAINING-HOST [DEALS]}
deals=${2:-2500}
repo=$(cd "$(dirname "$0")/../.." && pwd)
bot=$HOME/poker-bot
key=$HOME/.ssh/oracle_poker
mkdir -p "$bot"

py=""
for candidate in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
    py=$candidate
    break
  fi
done
if [ -z "$py" ]; then
  echo "Needs Python 3.10 or newer (the Mac's built-in python3 is 3.9). Install one with: brew install python@3.12" >&2
  exit 1
fi
cores=$(sysctl -n hw.perflevel0.physicalcpu 2>/dev/null || getconf _NPROCESSORS_ONLN 2>/dev/null || echo 4)

echo "Updating the checkout..."
git -C "$repo" pull --ff-only --quiet
echo "Copying the bot from $host..."
scp -q -i "$key" "$host:exploit6/strategy.pkl" "$bot/strategy.pkl"
[ -s "$bot/champion.pkl" ] || scp -q -i "$key" "$host:exploit9/champion.pkl" "$bot/champion.pkl"
cd "$repo/multiway-cfr"
echo "Comparing on $deals deals with $cores workers (about 10-20 minutes)..."
PYTHONPATH=src "$py" -m multiway_cfr.leaks --strategy "$bot/strategy.pkl" --champion "$bot/champion.pkl" \
  --deals "$deals" --workers "$cores" --out "$bot/leaks.json"
