#!/bin/bash
# Puts "Start Mirror Advisor" on your Desktop: a .command file (double-click to run) and,
# with --app, a small Mac app wrapper that can also go in the Dock.
set -e
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="${DESKTOP:-$HOME/Desktop}"
NAME="Start Mirror Advisor"

[ -d "$DEST" ] || { echo "Folder not found: $DEST"; exit 1; }
printf '#!/bin/bash\nexec /bin/bash %q\n' "$HERE/start.sh" > "$DEST/$NAME.command"
chmod +x "$DEST/$NAME.command"
echo "Created $DEST/$NAME.command"

if [ "${1:-}" = "--app" ]; then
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
