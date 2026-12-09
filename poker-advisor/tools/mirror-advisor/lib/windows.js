// Finding and capturing the mirrored iPhone window on macOS. Listing uses CoreGraphics through JXA
// (`osascript -l JavaScript`, no installs); capturing uses the built-in `screencapture`.
// Both need Screen Recording permission for the terminal app (README).
const {execFile} = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const {decodePngBuffer} = require('./png.js');

const LIST_SCRIPT = `
ObjC.import('CoreGraphics');
const flags = $.kCGWindowListOptionOnScreenOnly | $.kCGWindowListExcludeDesktopElements;
const raw = ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(flags, $.kCGNullWindowID)));
JSON.stringify(raw.map((w) => ({
  id: w.kCGWindowNumber, owner: w.kCGWindowOwnerName || '', title: w.kCGWindowName || '',
  layer: w.kCGWindowLayer, w: w.kCGWindowBounds.Width, h: w.kCGWindowBounds.Height,
})));`;

const run = (cmd, args) => new Promise((resolve, reject) => {
  execFile(cmd, args, {maxBuffer: 64 * 1024 * 1024, encoding: 'buffer'}, (err, stdout, stderr) => {
    if (err) reject(new Error(`${cmd} failed: ${stderr.toString().trim() || err.message}`));
    else resolve(stdout);
  });
});

const listWindows = async () => JSON.parse((await run('osascript', ['-l', 'JavaScript', '-e', LIST_SCRIPT])).toString());

// Apps that show a mirrored iPhone: QuickTime (USB "Movie Recording"), AirPlay receivers.
const MIRROR_APPS = /quicktime|airplay|airserver|reflector|lonelyscreen|iphone mirroring/i;

/**
 * Picks the window to read. `match` (from --window) wins: a case-insensitive substring of the owner app or
 * the window title. Otherwise the best portrait window of a known mirroring app.
 */
function pickWindow(windows, match) {
  const usable = windows.filter((w) => w.layer === 0 && w.w >= 150 && w.h >= 300);
  if (match) {
    const m = match.toLowerCase();
    return usable.find((w) => `${w.owner} ${w.title}`.toLowerCase().includes(m)) || null;
  }
  const score = (w) => (MIRROR_APPS.test(w.owner) ? 4 : 0) + (/iphone|ipad/i.test(w.title) ? 2 : 0) + (w.h > w.w * 1.3 ? 1 : 0);
  const best = usable.map((w) => [score(w), w]).filter(([s]) => s >= 4).sort((a, b) => b[0] - a[0])[0];
  return best ? best[1] : null;
}

async function captureWindow(id) {
  const file = path.join(os.tmpdir(), `mirror-advisor-${process.pid}.png`);
  try {
    await run('screencapture', ['-x', '-o', '-l', String(id), '-t', 'png', file]);
    return decodePngBuffer(fs.readFileSync(file));
  } finally {
    fs.rmSync(file, {force: true});
  }
}

module.exports = {listWindows, pickWindow, captureWindow};
