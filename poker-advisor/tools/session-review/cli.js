#!/usr/bin/env node
// Review after play: reads a session log written by the mirror advisor and writes an HTML report next to it.
// Usage: node tools/session-review/cli.js [LOG.jsonl | DIR] [--out FILE.html] [--open]
const fs = require('fs');
const path = require('path');
const {execFile} = require('child_process');
const {defaultDir} = require('../mirror-advisor/lib/recorder.js');
const {read, save, upsert} = require('./observations.js');
const {parseSnapshotArgs, snapshot, dueReminders, latest, sinceVerification} = require('./snapshots.js');
const {positionNames} = require('../../src/core.js');
const {reviewSession, parseLog, summarizeOpponents, pair} = require('./review.js');
const {textSummary, htmlReport} = require('./render.js');
const {loadChart} = require('./bot-chart.js');

const HELP = `Usage: node tools/session-review/cli.js [LOG | DIR] [options]
  LOG          a session log (session-*.jsonl); DIR: the newest log in that folder (default ~/poker-sessions)
  --out FILE   where the HTML report goes (default: next to the log, same name with .html)
  --open       open the report in the browser
  --snapshot ID [hands=N vpip=P pfr=P won=P]   enter or replace a manual snapshot
  --snapshot-clear ID   clear a snapshot
  --scope session|table   select manual scope (default session)
  --verify-every K   remind after 10 to 20 completed hands (default 15)
  --fix UID KEY shown=AsKd|pos=BB   correct a logged observation
  --bot FILE   the bot's preflop chart (python -m multiway_cfr.review_chart); default bot-chart-6max.json next to the log
  --list       list the session logs in the folder and exit
`;

function parseArgs(argv) {
  const opts = {scope: 'session', every: 15};
  const fields = [];
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--open') opts.open = true;
    else if (a === '--list') opts.list = true;
    else if (a === '--help' || a === '-h') opts.help = true;
    else if (a === '--bot') { if (i + 1 >= argv.length) throw new Error('--bot needs a file'); opts.bot = argv[++i]; }
    else if (a === '--out') { if (i + 1 >= argv.length) throw new Error('--out needs a file'); opts.out = argv[++i]; }
    else if (a === '--scope') opts.scope = argv[++i];
    else if (a === '--verify-every') {
      const k = argv[++i];
      if (!/^(1[0-9]|20)$/.test(k)) throw new Error('Verification interval must be 10 to 20');
      opts.every = +k;
    } else if (a === '--snapshot' || a === '--snapshot-clear') {
      if (opts.kind || opts.fix) throw new Error('Only one edit at a time');
      opts.kind = a === '--snapshot' ? 'set' : 'clear';
      opts.id = argv[++i];
      if (!opts.id) throw new Error('Missing opponent ID');
    } else if (a === '--fix') {
      if (opts.kind || opts.fix) throw new Error('Only one edit at a time');
      opts.fix = {uid: argv[++i], opp: argv[++i], field: argv[++i]};
    } else if (a.includes('=')) fields.push(a);
    else if (a.startsWith('--') || opts.target) throw new Error(`unknown option ${a}`);
    else opts.target = a;
  }
  if (!['session', 'table'].includes(opts.scope)) throw new Error('Invalid scope');
  if (fields.length && opts.kind !== 'set') throw new Error('Values require --snapshot');
  if (opts.kind === 'set' && !fields.length) throw new Error('Supply at least one stat');
  opts.values = parseSnapshotArgs(fields);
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

function correction(text, {uid, opp, field}) {
  const h = parseLog(text).hands.find(h => h.uid === uid);
  if (!h?.opp?.some(p => p.k === opp)) throw new Error('Unknown hand or opponent key');
  const [name, value, ...extra] = (field || '').split('=');
  if (extra.length || !(name === 'shown' && pair(value) || name === 'pos' && positionNames(h.opp.length + 1).includes(value)))
    throw new Error('Expected shown=AsKd or a valid pos=BB');
  return '\n' + JSON.stringify({v: 1, kind: 'fix', uid, opp, set: {[name]: value}}) + '\n';
}

function update(review, file, opts) {
  const dir = path.join(path.dirname(file), 'opponents');
  const observations = path.join(dir, 'observations.jsonl');
  const snapshots = path.join(dir, 'snapshots.jsonl');
  const prompts = path.join(dir, 'prompts.jsonl');
  const rows = review.hands.flatMap(h => h.opponents);
  const history = read(snapshots), announced = read(prompts);
  const {records, added, updated, unattributed} = upsert(read(observations), rows);
  const current = new Set(rows.map(r => r.uid));
  const ids = new Set(records.filter(r => current.has(r.uid)).map(r => r.id));
  if (opts.kind) {
    if (!ids.has(opts.id)) throw new Error('Unknown opponent in this review');
    const entry = snapshot(records, history, opts);
    save(snapshots, [entry], true);
    history.push(entry);
  }
  if (!rows.length) return;
  save(observations, records);
  const visible = records.filter(r => r.id ? ids.has(r.id) : current.has(r.uid));
  review.opponentRows = visible;
  review.opponents = summarizeOpponents(visible);
  review.scope = opts.scope;
  review.every = opts.every;
  review.target = path.resolve(file);
  if (opts.out) review.out = path.resolve(opts.out);
  for (const g of review.opponents) {
    const snap = latest(history, g.id, opts.scope);
    if (snap?.kind === 'set') g.manual = snap;
    g.since = sinceVerification(visible, g.id, g.manual?.asOf).size;
  }
  review.reminders = dueReminders(records, history, announced, opts.scope, opts.every).filter(p => ids.has(p.id));
  const fresh = review.reminders.filter(p => p.fresh);
  if (fresh.length) save(prompts, fresh.map(({key}) => ({key})), true);
  console.log(`Observations: ${added} new, ${updated} updated, ${unattributed} unattributed`);
  for (const p of fresh) console.log(`Verify ${p.id} (${p.reason}, ${p.hands} completed hands)`);
}

function main() {
  const opts = parseArgs(process.argv.slice(2));
  if (opts.help) return console.log(HELP);
  if (opts.list) return logsIn(opts.target || defaultDir()).forEach((f) => console.log(f));
  const file = pickLog(opts.target);
  const text = fs.readFileSync(file, 'utf8');
  const fix = opts.fix ? correction(text, opts.fix) : '';
  const chartFile = opts.bot || path.join(path.dirname(file), 'bot-chart-6max.json');
  const chart = loadChart(chartFile);
  if (opts.bot && !chart) throw new Error(`${opts.bot} is not a bot chart`);
  const review = reviewSession(text + fix, path.basename(file), {chart});
  if (!review.hands.length) throw new Error(`${file} has no hands with cards read yet.`);
  const out = opts.out || file.replace(/\.jsonl$/, '') + '.html';
  if (path.resolve(out) === path.resolve(file)) throw new Error('Report would overwrite the log');
  if (fix) {
    const row = review.hands.find(h => h.uid === opts.fix.uid)?.opponents.find(r => r.k === opts.fix.opp);
    if (opts.fix.field.startsWith('shown=') && !row?.shown) throw new Error('Unverified identity, incomplete hand or conflicting cards');
    fs.appendFileSync(file, fix);
  }
  update(review, file, opts);
  fs.writeFileSync(out, htmlReport(review, path.basename(file)), {mode: 0o600});
  fs.chmodSync(out, 0o600);
  console.log(textSummary(review, file));
  console.log(`\nReport: ${out}`);
  if (opts.open) execFile(process.platform === 'darwin' ? 'open' : 'xdg-open', [out], () => {});
}

try { main(); } catch (err) { console.error(err.message); process.exitCode = 1; }
