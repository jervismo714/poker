#!/bin/bash
# Pulls the latest advisor and starts the mirror advisor. Run by the Desktop launcher or directly.
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

pause() { echo; read -r -p "Press Return to close..." _; }
fail() { echo "Error: $1"; pause; exit 1; }

command -v node >/dev/null || fail "Node.js is not installed. Run: brew install node  (or get it from nodejs.org), then double-click again."
v=$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null); [ "${v:-0}" -ge 18 ] || fail "Node 18 or newer is needed (you have $(node -v))."

echo "Updating from GitHub..."
GIT_TERMINAL_PROMPT=0 git -C "$REPO" pull --ff-only || echo "(Could not update; starting the version you already have.)"

cd "$REPO/poker-advisor" || fail "Cannot find $REPO/poker-advisor"
echo "Starting mirror advisor. Close this window or press Ctrl+C to stop."
node tools/mirror-advisor/cli.js --open "$@"
status=$?
[ $status -eq 0 ] || { echo "Mirror advisor stopped with an error (code $status)."; pause; }
exit $status
