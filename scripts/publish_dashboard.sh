#!/usr/bin/env bash
# Rebuilds the hosted co-training dashboard and pushes it to main (GitHub Pages serves main).
# Runs every 10 minutes from the systemd timer in deploy/dashboard/ (the GitHub schedule is only a backup).
#
# Always writes dashboard/last-publish.json {"ts", "status", "detail"}; the page warns when it is over 20 minutes old.
# Env: PUBLISH_DIR (a dedicated clone, default ~/poker-publish), GITHUB_TOKEN (read the cotrain-data release),
#      COTRAIN_REPO (default jervismo714/poker).
set -uo pipefail

DIR="${PUBLISH_DIR:-$HOME/poker-publish}"
export COTRAIN_REPO="${COTRAIN_REPO:-jervismo714/poker}"
cd "$DIR" || { echo "no clone at $DIR" >&2; exit 2; }

now() { date +%s; }
heartbeat() {  # status, detail
  python3 -c 'import json, sys, time; print(json.dumps({"ts": int(time.time()), "status": sys.argv[1], "detail": sys.argv[2]}))' \
    "$1" "$2" > dashboard/last-publish.json
}
publish() {  # commit message
  git add dashboard
  git -c user.name="poker-train dashboard" -c user.email="dashboard@poker-train.invalid" commit -q -m "$1" || return 0
  git pull -q --rebase origin main || { git rebase --abort; return 1; }
  git push -q origin HEAD:main
}

# The clone is dedicated to publishing, so always recover from a half-finished earlier run.
git rebase --abort 2>/dev/null; rm -f .git/index.lock
git fetch -q origin main && git reset -q --hard origin/main && git checkout -q -B main origin/main \
  || { echo "fetch failed" >&2; exit 1; }
mkdir -p dashboard /tmp/dashboard-site

# Six-hour R6 scores (deploy/r6-cycle/): taken only if valid and append-only; a bad outbox never stops the publish.
outbox="${R6_CYCLE_OUTBOX:-$HOME/r6-cycle/public/r6-cycle-scores.json}"
if [ -f "$outbox" ]; then
  python3 multiway-cfr/scripts/r6_cycle.py import-outbox "$outbox" dashboard/r6-cycle-scores.json || true
fi

if python3 multiway-cfr/scripts/monitor.py --static /tmp/dashboard-site/index.html \
     --entries /tmp/dashboard-site/ledger.json --stats /tmp/dashboard-site/stats.json \
     --bot-stats dashboard/bot-stats.json 2>/tmp/dashboard-site/err.txt; then
  built=$(cat dashboard/built-at.txt 2>/dev/null); age=$(( $(now) - ${built:-0} ))
  code=$(cat multiway-cfr/scripts/monitor.py multiway-cfr/scripts/r6_publish_verified.py dashboard/bot-stats.json dashboard/r6-verified.json dashboard/r6-forward-benchmark.json dashboard/r6-cycle-scores.json multiway-cfr/scripts/r6_cycle.py multiway-cfr/scripts/simple_page.py dashboard/experiments.json 2>/dev/null | sha256sum | cut -c1-16)
  if ! cmp -s /tmp/dashboard-site/ledger.json dashboard/ledger.json || [ "$age" -ge 3600 ] \
     || [ "$code" != "$(cat dashboard/built-from.txt 2>/dev/null)" ]; then
    cp /tmp/dashboard-site/index.html /tmp/dashboard-site/details.html /tmp/dashboard-site/ledger.json dashboard/
    cp /tmp/dashboard-site/stats.json dashboard/ 2>/dev/null || true
    now > dashboard/built-at.txt
    echo "$code" > dashboard/built-from.txt
  fi
  heartbeat ok "built"
else
  detail=$(tail -n 1 /tmp/dashboard-site/err.txt | tr -d '"\\' | cut -c1-200)
  heartbeat error "build failed: $detail"
fi

publish "Update training dashboard" || { echo "push failed" >&2; exit 1; }
