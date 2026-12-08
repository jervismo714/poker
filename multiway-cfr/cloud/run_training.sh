#!/usr/bin/env bash
# Train a blueprint on a fresh Linux VM (Ubuntu/Debian) and keep it running after logout.
#   bash cloud/run_training.sh 3 600     # 3 players, 600 minutes
# Resumes automatically from blueprint<N>.ckpt, so it is safe to re-run after a spot interruption.
set -euo pipefail
PLAYERS=${1:-3}
MINUTES=${2:-600}
cd "$(dirname "$0")/.."
command -v python3 >/dev/null || { sudo apt-get update -y && sudo apt-get install -y python3 python3-venv; }
python3 -m venv .venv
.venv/bin/pip install -q -e .
mkdir -p runs
WORKERS=$(nproc)
nohup .venv/bin/python -m multiway_cfr.train \
  --players "$PLAYERS" --minutes "$MINUTES" --workers "$WORKERS" \
  --round-seconds 120 --max-infosets 40000000 \
  --out "runs/blueprint${PLAYERS}.pkl" >> "runs/train${PLAYERS}.log" 2>&1 &
echo "started with $WORKERS workers; follow with: tail -f runs/train${PLAYERS}.log"
echo "download when done: scp <vm>:$(pwd)/runs/blueprint${PLAYERS}.pkl ."
