#!/bin/bash
# Puts "Start Mirror Advisor" on your Desktop: a .command file (double-click to run) and,
# with --app, a small Mac app wrapper that can also go in the Dock.
# With --record-only it also puts "Record Poker Session" there: it only writes the session log for review after play
# (no advice on screen), for tables where live advice is off.
set -e
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="${DESKTOP:-$HOME/Desktop}"
NAME="Start Mirror Advisor"

[ -d "$DEST" ] || { echo "Folder not found: $DEST"; exit 1; }
APP=0; RECORD=0
for arg in "$@"; do
  case "$arg" in
    --app) APP=1 ;;
    --record-only) RECORD=1 ;;
    *) echo "Unknown option: $arg (use --app and/or --record-only)"; exit 1 ;;
  esac
done

printf '#!/bin/bash\nexec /bin/bash %q\n' "$HERE/start.sh" > "$DEST/$NAME.command"
chmod +x "$DEST/$NAME.command"
echo "Created $DEST/$NAME.command"

if [ "$RECORD" = 1 ]; then
  printf '#!/bin/bash\nexec /bin/bash %q --record-only\n' "$HERE/start.sh" > "$DEST/Record Poker Session.command"
  chmod +x "$DEST/Record Poker Session.command"
  echo "Created $DEST/Record Poker Session.command"
fi

if [ "$APP" = 1 ]; then
  command -v osacompile >/dev/null || { echo "--app needs macOS (osacompile)"; exit 1; }
  rm -rf "$DEST/$NAME.app"
  cmd=$(printf 'exec /bin/bash %q' "$HERE/start.sh")
  cmd=${cmd//\\/\\\\}; cmd=${cmd//\"/\\\"}   # escape for the AppleScript string
  osacompile -o "$DEST/$NAME.app" -e "tell application \"Terminal\"
  do script \"$cmd\"
  activate
end tell"
  echo "Created $DEST/$NAME.app"
fi
echo "Done. First time only: right-click the file > Open if macOS says it is from an unidentified developer."
