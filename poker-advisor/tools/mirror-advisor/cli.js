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
const {runLoop} = require('./lib/loop.js');
const windows = require('./lib/windows.js');
const {OpponentProfiler} = require('./lib/profiler.js');
const {ProfileStore} = require('./lib/profile-store.js');
const {recognizeName} = require('./lib/ocr.js');
const {onShutdown} = require('./lib/shutdown.js');
const {loadBot} = require('./lib/bot.js');
const {attachRecorder, defaultDir} = require('./lib/recorder.js');

const HELP = `Usage: node tools/mirror-advisor/cli.js [options]
  --window TEXT     mirrored window to read: part of the app or window name (default: auto-detect QuickTime / AirPlay)
  --list            list on-screen windows and exit
  --image FILE      advise on one PNG screenshot and exit (no Mac capture needed)
  --interval MS     time between captures (default 250, at least 100)
  --trim-top PX     extra pixels to cut off the top of the window (title bar), default 0
  --position NAME   your seat: UTG, UTG+1, LJ, HJ, CO, BTN, SB or BB (default BTN; can be changed on the page)
  --bb CHIPS        chips in one big blind, for tables that show chips instead of BB (e.g. 2)
  --profile NAME    opponents: tight, normal or loose (default normal)
  --port N          overlay page port (default 8765)
  --open            open the overlay page in an app-style window
  --save-frames DIR save every changed frame there as PNG (to turn a misread into a test fixture)
  --no-name-ocr     do not read opponents' names with macOS text recognition (the overlay then shows each name as a picture)
  --no-bot          leave out the trained-bot side panel (it is loaded from dist/blueprint.mwb.gz)
  --no-profiling    do not track how each opponent plays (on by default; counts live only in memory and a temp file)
  --profile-hours N forget an opponent after N hours without seeing them (default 4)
  --keep-profiles   keep the opponent notes file when this program ends (default: deleted on exit)
  --profile-file F  where the opponent notes are kept (default: a file in the system temp folder)
  --session-dir DIR where the session log for review after play goes (default ~/poker-sessions; one small text line per hand)
  --no-session-log  do not write the session log
  --record-only     only write the session log for review after play: no overlay page, no advice in the page or the
                    terminal, no opponent notes, names or bot panel (for real-money tables, where live advice is off)
`;

function parseArgs(argv) {
  const opts = {interval: 250, trimTop: 0, port: 8765, position: 'BTN', profile: 'normal'};
  const flags = {'--list': 'list', '--open': 'open', '--no-profiling': 'noProfiling', '--no-bot': 'noBot', '--no-name-ocr': 'noNameOcr', '--keep-profiles': 'keepProfiles', '--no-session-log': 'noSessionLog', '--record-only': 'recordOnly', '--help': 'help', '-h': 'help'};
  const values = {'--window': 'window', '--image': 'image', '--interval': 'interval', '--trim-top': 'trimTop',
    '--position': 'position', '--profile': 'profile', '--bb': 'bb', '--port': 'port', '--save-frames': 'saveFrames', '--profile-hours': 'profileHours', '--profile-file': 'profileFile', '--session-dir': 'sessionDir'};
  for (let i = 0; i < argv.length; i++) {
    if (flags[argv[i]]) opts[flags[argv[i]]] = true;
    else if (values[argv[i]]) {
      if (i + 1 >= argv.length) throw new Error(`${argv[i]} needs a value`);
      opts[values[argv[i]]] = ['interval', 'trimTop', 'port', 'bb', 'profileHours'].includes(values[argv[i]]) ? Number(argv[++i]) : argv[++i];
    } else throw new Error(`unknown option ${argv[i]}`);
  }
  if (![opts.interval, opts.trimTop, opts.port].every(Number.isFinite)) throw new Error('numbers expected for --interval, --trim-top, --port');
  if (opts.bb !== undefined && !(opts.bb > 0)) throw new Error('--bb needs a positive number of chips');
  if (opts.profileHours !== undefined && !(opts.profileHours > 0)) throw new Error('--profile-hours needs a positive number of hours');
  if (opts.recordOnly && opts.noSessionLog) throw new Error('--record-only writes the session log, so it cannot be used with --no-session-log');
  if (opts.recordOnly && opts.image) throw new Error('--record-only is for a live session; --image shows advice on one screenshot');
  opts.interval = Math.max(opts.interval, 100);
  opts.position = checkSetting('position', opts.position);
  opts.profile = checkSetting('profile', opts.profile);
  return opts;
}

const describe = (s) => (s.status === 'ready'
  ? `${s.shown.hole}${s.shown.board ? ' | ' + s.shown.board : ''}  ->  ${s.headline}`
  : s.status === 'folded' && s.equity !== undefined
    ? `${s.shown.hole}${s.shown.board ? ' | ' + s.shown.board : ''}  ->  folded: ${Math.round(s.equity * 100)}% vs ${s.players} still in${s.share === null ? '' : `, pot share ${s.share} BB`}`
    : `${s.shown ? s.shown.hole + '  ' : ''}${s.message}`);

const savePng = (dir, img, n) => fs.writeFileSync(path.join(dir, `frame-${String(n).padStart(5, '0')}.png`), encodePng(img));

async function runOnce(file, opts) {
  const analyzer = new Analyzer({position: opts.position, profile: opts.profile, bb: opts.bb}, {bot: makeBot(opts)});
  const img = prepareFrame(decodePngBuffer(fs.readFileSync(file)), {trimTop: opts.trimTop});
  analyzer.analyze(img);
  const state = analyzer.analyze(img) || analyzer.state; // a reading is confirmed on the second look
  console.log(JSON.stringify(state, null, 2));
}

/** The trained bot for the side panel, or null when switched off or the blueprint cannot be read (the rest still works). */
function makeBot(opts) {
  if (opts.noBot) return null;
  try { return loadBot(); } catch (err) { console.log(`Trained-bot panel off: ${err.message}`); return null; }
}

/** The opponent profiler for a live run (null when switched off): notes survive a crash within the time limit, not a clean exit. */
function makeProfiler(opts) {
  if (opts.noProfiling) return null;
  const store = new ProfileStore(opts.profileFile || undefined, opts.port);
  const profiler = new OpponentProfiler({ttlHours: opts.profileHours ?? 4, store});
  onShutdown(() => { profiler.commit(); if (!opts.keepProfiles) store.clear(); });
  return profiler;
}

/**
 * What a live run turns on. --record-only keeps the session log alone: nothing is shown while you play (no overlay
 * page, no advice or equity in the terminal) and nothing is kept about opponents (no notes, names or bot panel).
 */
function liveParts(opts) {
  const show = !opts.recordOnly;
  return {overlay: show, printAdvice: show, profiling: show && !opts.noProfiling, bot: show && !opts.noBot,
    names: show && !opts.noNameOcr, sessionLog: !opts.noSessionLog};
}

/** The terminal line for a new state, or null when it would show advice or equity and --record-only hides them. */
function terminalLine(state, parts) {
  if (!parts.printAdvice && (state.status === 'ready' || state.status === 'folded')) return null;
  return parts.printAdvice ? describe(state) : state.message || null;
}

async function runLive(opts) {
  const parts = liveParts(opts);
  let broadcast = () => {};
  const analyzer = new Analyzer({position: opts.position, profile: opts.profile, bb: opts.bb},
    {bot: parts.bot ? makeBot(opts) : null, profiler: parts.profiling ? makeProfiler(opts) : null,
      ocr: parts.names ? recognizeName : null, onNames: () => broadcast(analyzer.refreshNames())});
  let url = null;
  if (parts.overlay) {
    const started = await startServer(analyzer, opts.port).catch((err) => {
      throw new Error(err.code === 'EADDRINUSE' ? `Port ${opts.port} is busy (is another mirror-advisor running?). Use --port.` : err.message);
    });
    url = started.url;
    broadcast = started.broadcast;
    console.log(`Overlay: ${url}`);
  } else {
    console.log('Record only: no advice is shown. Hands go to the session log for review after play.');
  }
  if (!opts.noSessionLog) {
    const {file, recorder} = attachRecorder(analyzer, {dir: opts.sessionDir || defaultDir()});
    onShutdown(() => recorder.flush());
    console.log(`Session log (for review after play): ${file}`);
  }
  if (opts.open && url) execFile('open', ['-na', 'Google Chrome', '--args', `--app=${url}`, '--window-size=780,560'], () => execFile('open', [url], () => {}));
  if (opts.saveFrames) fs.mkdirSync(opts.saveFrames, {recursive: true});
  let saved = 0;
  await runLoop({
    analyzer, broadcast, windows, prepareFrame, fingerprint, log: console.log,
    onFrame: (img, changed) => { if (changed && opts.saveFrames) savePng(opts.saveFrames, img, saved++); },
    onState: (state) => { const line = terminalLine(state, parts); if (line) console.log(line); },
  }, {interval: opts.interval, trimTop: opts.trimTop, windowMatch: opts.window});
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  if (opts.help) return console.log(HELP);
  if (!opts.image && process.platform !== 'darwin') throw new Error('Live capture needs macOS. Elsewhere, use --image FILE.png to advise on a screenshot.');
  if (opts.list) return (await windows.listWindows()).filter((w) => w.layer === 0).forEach((w) => console.log(`${w.id}\t${w.owner}\t${w.title}\t${w.w}x${w.h}`));
  if (opts.image) return runOnce(opts.image, opts);
  return runLive(opts);
}

if (require.main === module) main().catch((err) => { console.error(err.message); process.exitCode = 1; });

module.exports = {parseArgs, liveParts, terminalLine};
