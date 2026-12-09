// The live capture loop: pick the window, grab it, skip frames that did not change, analyse, broadcast.
// Dependencies are injected so the timing and failure handling can be tested without a Mac.

const PICK_REFRESH_MS = 5000;   // how often the window list is re-read (in the background, never blocking a frame)
const RESCAN_MS = 2000;         // an unchanged frame is still analysed this often, in case the fingerprint missed a small change
const CONFIRM_DELAY_MS = 100;   // a new reading waits for a second look: take it quickly instead of a whole interval later
const HEARTBEAT_MS = 1500;      // overlay refresh so it can tell "table unchanged" from "frames stopped"

/**
 * Runs until `signal.stopped`. Returns after stopping. Options: `interval` ms between frames (a frame's own
 * work counts toward it), `trimTop`, `windowMatch`; hooks `onFrame(img, changed)` and `log(text)`.
 */
async function runLoop(deps, opts, signal = {stopped: false}) {
  const {analyzer, broadcast, windows, prepareFrame, fingerprint, now = Date.now, sleep, log = () => {}, onFrame = () => {}, onState = () => {}} = deps;
  const wait = sleep || ((ms) => new Promise((resolve) => setTimeout(resolve, ms)));
  let win = null, print = '', announced = '', pickedAt = -Infinity, scannedAt = -Infinity, beatAt = 0, picking = null;

  // Nothing current can be read: show why (and never the old advice) on the page and in the terminal once.
  const stale = (message) => {
    print = ''; win = null; pickedAt = -Infinity;
    const state = analyzer.pause(message);
    if (state) broadcast(state);
    if (message !== announced) { announced = message; log(message); }
  };

  // Window list refresh runs beside the frame loop: listing windows through osascript is slow.
  const refreshWindow = () => {
    if (picking) return;
    picking = windows.listWindows().then((list) => {
      const found = windows.pickWindow(list, opts.windowMatch);
      if (found && (!win || found.id !== win.id)) log(`Reading window ${found.id}: ${found.owner} "${found.title}" (${found.w}x${found.h}). Use --window to pick another.`);
      win = found; pickedAt = now();
    }).catch((err) => { win = null; pickedAt = now(); announced = ''; stale(`Could not list windows: ${err.message}`); })
      .finally(() => { picking = null; });
    return picking;
  };

  while (!signal.stopped) {
    const started = now();
    try {
      if (!win) { await refreshWindow(); }
      else if (now() - pickedAt > PICK_REFRESH_MS) refreshWindow();
      if (!win) { if (!announced) stale('No mirrored iPhone window found. Start QuickTime (File > New Movie Recording, pick your iPhone) or AirPlay to this Mac.'); }
      else {
        const img = prepareFrame(await windows.captureWindow(win.id), {trimTop: opts.trimTop});
        announced = '';
        analyzer.frameAt = now();
        const next = fingerprint(img);
        const changed = next !== print;
        if (changed || !analyzer.settled || now() - scannedAt >= RESCAN_MS) {
          print = next; scannedAt = now();
          onFrame(img, changed);
          const state = analyzer.analyze(img);
          if (state) { broadcast(state); onState(state); }
        }
        if (now() - beatAt >= HEARTBEAT_MS) { beatAt = now(); broadcast(analyzer.state); }
      }
    } catch (err) {
      stale(`${err.message}${/not authorized|could not create image/i.test(err.message) ? ' (grant Screen Recording to the app running this: System Settings > Privacy & Security)' : ''}`);
    }
    const spent = now() - started;
    await wait(analyzer.settled ? Math.max(0, opts.interval - spent) : Math.max(0, Math.min(opts.interval, CONFIRM_DELAY_MS) - spent));
  }
}

module.exports = {runLoop, PICK_REFRESH_MS, RESCAN_MS, CONFIRM_DELAY_MS, HEARTBEAT_MS};
