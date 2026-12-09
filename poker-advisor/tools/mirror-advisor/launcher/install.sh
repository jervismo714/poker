#!/bin/bash
# Puts "Start Mirror Advisor" on your Desktop: a .command file (double-click to run) and,
# with --app, a small Mac app wrapper that can also go in the Dock.
set -e
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="${DESKTOP:-$HOME/Desktop}"
NAME="Start Mirror Advisor"

chmod +x "$HERE/start.sh"
cat > "$DEST/$NAME.command" <<CMD
#!/bin/bash
exec "$HERE/start.sh"
CMD
chmod +x "$DEST/$NAME.command"
echo "Created $DEST/$NAME.command"

if [ "${1:-}" = "--app" ]; then
  command -v osacompile >/dev/null || { echo "--app needs macOS (osacompile)"; exit 1; }
  rm -rf "$DEST/$NAME.app"
  osacompile -o "$DEST/$NAME.app" -e "tell application \"Terminal\"
  activate
  do script \"exec '$HERE/start.sh'\"
end tell"
  echo "Created $DEST/$NAME.app"
fi
echo "Done. First time only: right-click the file > Open if macOS says it is from an unidentified developer."
