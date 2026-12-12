#!/usr/bin/env node
// Review after play: reads a session log written by the mirror advisor and writes an HTML report next to it.
// Usage: node tools/session-review/cli.js [LOG.jsonl | DIR] [--out FILE.html] [--open]
const fs = require('fs');
const path = require('path');
const {execFile} = require('child_process');
const {defaultDir} = require('../mirror-advisor/lib/recorder.js');
const {reviewSession} = require('./review.js');
const {textSummary, htmlReport} = require('./render.js');

const HELP = `Usage: node tools/session-review/cli.js [LOG | DIR] [options]
  LOG          a session log (session-*.jsonl); DIR: the newest log in that folder (default ~/poker-sessions)
  --out FILE   where the HTML report goes (default: next to the log, same name with .html)
  --open       open the report in the browser
  --list       list the session logs in the folder and exit
`;

function parseArgs(argv) {
  const opts = {};
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--open') opts.open = true;
    else if (a === '--list') opts.list = true;
    else if (a === '--help' || a === '-h') opts.help = true;
    else if (a === '--out') { if (i + 1 >= argv.length) throw new Error('--out needs a file'); opts.out = argv[++i]; }
    else if (a.startsWith('--')) throw new Error(`unknown option ${a}`);
    else opts.target = a;
  }
  return opts;
}

const logsIn = (dir) => (fs.existsSync(dir) ? fs.readdirSync(dir).filter((f) => /^session-.*\.jsonl$/.test(f)).sort().map((f) => path.join(dir, f)) : []);

function pickLog(target) {
  const where = target || defaultDir();
  if (fs.existsSync(where) && fs.statSync(where).isFile()) return where;
  const logs = logsIn(where);
  if (!logs.length) throw new Error(`No session logs in ${where}. Play a session with the mirror advisor first (it writes one there unless started with --no-session-log).`);
  return logs[logs.length - 1];
}

function main() {
  const opts = parseArgs(process.argv.slice(2));
  if (opts.help) return console.log(HELP);
  if (opts.list) return logsIn(opts.target || defaultDir()).forEach((f) => console.log(f));
  const file = pickLog(opts.target);
  const review = reviewSession(fs.readFileSync(file, 'utf8'));
  if (!review.hands.length) throw new Error(`${file} has no hands with cards read yet.`);
  const out = opts.out || file.replace(/\.jsonl$/, '') + '.html';
  fs.writeFileSync(out, htmlReport(review, path.basename(file)));
  console.log(textSummary(review, file));
  console.log(`\nReport: ${out}`);
  if (opts.open) execFile(process.platform === 'darwin' ? 'open' : 'xdg-open', [out], () => {});
}

try { main(); } catch (err) { console.error(err.message); process.exitCode = 1; }
