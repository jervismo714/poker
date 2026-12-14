#!/bin/sh
# After play only: replay the hands in ~/poker-sessions through the trained 6-max bot and print three totals
# (actual, follow the advisor, bot). Runs on the player's own computer; nothing is sent anywhere.
#
#   sh multiway-cfr/scripts/session-bot.sh USER@TRAINING-HOST [SESSIONS-DIR]
#
# Copies the run's strategy.pkl (each time) and the 3-player champion (once) from the training machine with the key
# ~/.ssh/oracle_poker into ~/poker-bot, updates this checkout, then runs the replay. TAG_PREFLOP=1 plays the
# BlackRain TAG ranges before the flop and the trained bot after it.
set -eu
host=${1:?usage: session-bot.sh USER@TRAINING-HOST [SESSIONS-DIR]}
sessions=${2:-$HOME/poker-sessions}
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

echo "Updating the checkout..."
git -C "$repo" pull --ff-only --quiet
echo "Copying the bot from $host..."
scp -q -i "$key" "$host:exploit6/strategy.pkl" "$bot/strategy.pkl"
[ -s "$bot/champion.pkl" ] || scp -q -i "$key" "$host:exploit9/champion.pkl" "$bot/champion.pkl"
node "$repo/poker-advisor/tools/session-review/export-hands.js" "$sessions" --out "$bot/hands.json"
cd "$repo/multiway-cfr"
PYTHONPATH=src "$py" -m multiway_cfr.session_bot "$bot/hands.json" --strategy "$bot/strategy.pkl" \
  --champion "$bot/champion.pkl" --out "$bot/session-bot.json" ${TAG_PREFLOP:+--tag-preflop}
echo "Each hand's three results: $bot/session-bot.json"
