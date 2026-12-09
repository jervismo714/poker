#!/usr/bin/env node
// Mirror advisor: reads the poker table from a mirrored iPhone window on this Mac a few times a second,
// runs the advisor's scanner on it and shows advice on a local page. See README.md.
const fs = require('fs');
const path = require('path');
const {execFile} = require('child_process');
const {decodePngBuffer} = require('../../src/png.js');
const {prepareFrame, fingerprint} = require('./lib/frame.js');
const {encodePng} = require('./lib/pngenc.js');
const {Analyzer, checkSetting} = require('./lib/analyzer.js');
const {startServer} = require('./lib/server.js');
const windows = require('./lib/windows.js');

const HELP = `Usage: node tools/mirror-advisor/cli.js [options]
  --window TEXT     mirrored window to read: part of the app or window name (default: auto-detect QuickTime / AirPlay)
  --list            list on-screen windows and exit
  --image FILE      advise on one PNG screenshot and exit (no Mac capture needed)
  --interval MS     time between captures (default 500, at least 100)
  --trim-top PX     extra pixels to cut off the top of the window (title bar), default 0
  --position NAME   your seat: UTG, UTG+1, LJ, HJ, CO, BTN, SB or BB (default BTN; can be changed on the page)
  --profile NAME    opponents: tight, normal or loose (default normal)
  --port N          overlay page port (default 8765)
  --open            open the overlay page in an app-style window
  --save-frames DIR save every changed frame there as PNG (to turn a misread into a test fixture)
`;

function parseArgs(argv) {
  const opts = {interval: 500, trimTop: 0, port: 8765, position: 'BTN', profile: 'normal'};
  const flags = {'--list': 'list', '--open': 'open', '--help': 'help', '-h': 'help'};
  const values = {'--window': 'window', '--image': 'image', '--interval': 'interval', '--trim-top': 'trimTop',
    '--position': 'position', '--profile': 'profile', '--port': 'port', '--save-frames': 'saveFrames'};
  for (let i = 0; i < argv.length; i++) {
    if (flags[argv[i]]) opts[flags[argv[i]]] = true;
    else if (values[argv[i]]) {
      if (i + 1 >= argv.length) throw new Error(`${argv[i]} needs a value`);
      opts[values[argv[i]]] = ['interval', 'trimTop', 'port'].includes(values[argv[i]]) ? Number(argv[++i]) : argv[++i];
    } else throw new Error(`unknown option ${argv[i]}`);
  }
  if (![opts.interval, opts.trimTop, opts.port].every(Number.isFinite)) throw new Error('numbers expected for --interval, --trim-top, --port');
  opts.interval = Math.max(opts.interval, 100);
  opts.position = checkSetting('position', opts.position);
  opts.profile = checkSetting('profile', opts.profile);
  return opts;
}

const describe = (s) => (s.status === 'ready'
  ? `${s.shown.hole}${s.shown.board ? ' | ' + s.shown.board : ''}  ->  ${s.headline}`
  : `${s.shown ? s.shown.hole + '  ' : ''}${s.message}`);

const savePng = (dir, img, n) => fs.writeFileSync(path.join(dir, `frame-${String(n).padStart(5, '0')}.png`), encodePng(img));

async function runOnce(file, opts) {
  const analyzer = new Analyzer({position: opts.position, profile: opts.profile});
  const img = prepareFrame(decodePngBuffer(fs.readFileSync(file)), {trimTop: opts.trimTop});
  analyzer.analyze(img);
  const state = analyzer.analyze(img) || analyzer.state; // a reading is confirmed on the second look
  console.log(JSON.stringify(state, null, 2));
}

const PICK_REFRESH_MS = 5000;

async function runLive(opts) {
  const analyzer = new Analyzer({position: opts.position, profile: opts.profile});
  const {broadcast, url} = await startServer(analyzer, opts.port).catch((err) => {
    throw new Error(err.code === 'EADDRINUSE' ? `Port ${opts.port} is busy (is another mirror-advisor running?). Use --port.` : err.message);
  });
  console.log(`Overlay: ${url}`);
  if (opts.open) execFile('open', ['-na', 'Google Chrome', '--args', `--app=${url}`, '--window-size=380,520'], () => execFile('open', [url], () => {}));
  if (opts.saveFrames) fs.mkdirSync(opts.saveFrames, {recursive: true});

  let last = '', announced = '', saved = 0, win = null, pickedAt = 0;
  // Nothing current can be read: show why (and never the old advice) on the page and in the terminal once.
  const stale = (message) => {
    last = ''; win = null;
    const state = analyzer.pause(message);
    if (state) broadcast(state);
    if (message !== announced) { announced = message; console.log(message); }
  };
  for (;;) {
    try {
      if (!win || Date.now() - pickedAt > PICK_REFRESH_MS) {
        const found = windows.pickWindow(await windows.listWindows(), opts.window);
        pickedAt = Date.now();
        if (found && (!win || found.id !== win.id)) console.log(`Reading window ${found.id}: ${found.owner} "${found.title}" (${found.w}x${found.h}). Use --window to pick another.`);
        win = found;
      }
      if (!win) stale('No mirrored iPhone window found. Start QuickTime (File > New Movie Recording, pick your iPhone) or AirPlay to this Mac.');
      else {
        const img = prepareFrame(await windows.captureWindow(win.id), {trimTop: opts.trimTop});
        announced = '';
        const print = fingerprint(img);
        if (print !== last || !analyzer.settled) { // an unchanged frame still gets its confirming look
          if (print !== last && opts.saveFrames) savePng(opts.saveFrames, img, saved++);
          last = print;
          const state = analyzer.analyze(img);
          if (state) { broadcast(state); console.log(describe(state)); }
        }
      }
    } catch (err) {
      stale(`${err.message}${/not authorized|could not create image/i.test(err.message) ? ' (grant Screen Recording to the app running this: System Settings > Privacy & Security)' : ''}`);
    }
    await new Promise((resolve) => setTimeout(resolve, opts.interval));
  }
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  if (opts.help) return console.log(HELP);
  if (!opts.image && process.platform !== 'darwin') throw new Error('Live capture needs macOS. Elsewhere, use --image FILE.png to advise on a screenshot.');
  if (opts.list) return (await windows.listWindows()).filter((w) => w.layer === 0).forEach((w) => console.log(`${w.id}\t${w.owner}\t${w.title}\t${w.w}x${w.h}`));
  if (opts.image) return runOnce(opts.image, opts);
  return runLive(opts);
}

main().catch((err) => { console.error(err.message); process.exitCode = 1; });
