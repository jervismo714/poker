const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {spawnSync} = require('node:child_process');
const {HandRecorder} = require('../tools/mirror-advisor/lib/recorder.js');
const {reviewSession, parseLog, summarizeOpponents} = require('../tools/session-review/review.js');
const {htmlReport, aggregateOpp, oppTableHtml, oppDetailHtml} = require('../tools/session-review/render.js');
const {read, upsert} = require('../tools/session-review/observations.js');
const {dueReminders, sinceVerification} = require('../tools/session-review/snapshots.js');

const cards = value => value.match(/../g)?.map(([rank, suit]) => ({rank, suit})) || [];
const tmp = t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'offline-'));
  t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
  return dir;
};

// Clockwise from the button: hero, SB, BB, CO (first to act).
function record(frames, {button = 0, dir, complete = true, text = 'anonymous-test', reveal = 'QhQd', readReveal = (img, s) => (s.hasCards ? null : reveal)} = {}) {
  let result;
  const rec = new HandRecorder({write: line => { result = JSON.parse(line); }, now: () => 10, dir, readReveal});
  for (const [bets, board = '', folded = []] of frames) {
    const seats = [[.5,.9], [.15,.45], [.5,.1], [.85,.45]].map(([x,y], i) => ({
      x, y, hero: !i, bet: bets[i], plate: {}, dealer: i === button,
      hasCards: !folded.includes(i), name: i === 3 ? {sig: 'test-sig'} : null,
    }));
    rec.frame({tracker: {hands: 1}, profiler: {find: () => ({id: 's3', sig: 'test-sig', text})},
      read: {seats, amounts: {hero: {value: 99, unit: 'BB'}}, folded: folded.includes(0),
        cards: {hole: cards('AsKd'), board: cards(board)}}}, {});
  }
  rec.flush(complete);
  return result;
}

const deal = [[0,.5,1,0]];
const flop = [[0,0,0,0], '2c3c4d'];
const review = h => reviewSession(JSON.stringify(h));
const players = h => review(h).hands[0].opponents.sort((a,b) => +a.k.split(',')[0] - +b.k.split(',')[0]);
const yes = {n: 1, opp: 1, unknown: 0};
const no = {n: 0, opp: 1, unknown: 0};
const unknown = {n: 0, opp: 0, unknown: 1};

test('A, B, D: raw limps, completes and checked options', () => {
  const h = record([deal, [[0,.5,1,1]], [[0,1,1,1]], flop]);
  const [sb, bb, co] = players(h);
  assert.deepEqual(co.stats.vpip, yes);
  assert.deepEqual(sb.stats.vpip, yes);
  assert.deepEqual(bb.stats.vpip, no);
  assert.deepEqual([co.line, sb.line, bb.line], ['limp','complete','bb-check']);
  assert.deepEqual(h.opp[0].bets[0], [[.5,1],[1,3]]);
});

test('C, E, F: walks, late frames and straddles', () => {
  const walk = record([deal, [[0,.5,1,0], '', [0,1,3]]]);
  assert.equal(players(walk)[1].line, 'walk');
  assert.equal(players(walk)[1].stats.vpip.opp, 0);
  assert.equal(review(walk).opponents.find(g => !g.id).walks, 1);
  const hero = record([[[1,0,0,.5]], [[1,0,0,.5], '', [1,2,3]]], {button: 2});
  assert.equal(review(hero).summary.walks, 1);
  assert.equal(review(hero).summary.vpipPct, null);
  const late = record([[[0,.5,1,0], '', [3]]]);
  assert.deepEqual(players(late)[2].stats.vpip, unknown);
  const posts = [[[0,.5,1,2]], [[6,.5,1,2]], [[6,.5,1,2], '', [3]]];
  const straddle = players(record(posts))[2];
  assert.deepEqual(straddle.stats.vpip, no);
  assert.deepEqual(straddle.stats.pfr, no);
  assert.deepEqual(players(record(posts, {button: null}))[2].stats.vpip, unknown);
});

test('G, H: ordered raises and simultaneous open/call', () => {
  const g = record([deal, [[0,.5,1,3]], [[0,9,1,3]], [[0,9,1,9]], flop]);
  const [sb,,co] = players(g);
  assert.deepEqual(sb.stats.threeBet, yes);
  assert.deepEqual(co.stats.pfr, yes);
  assert.equal(co.line, 'open');
  const h = players(record([deal, [[0,3,1,3]], flop]));
  assert.deepEqual(h[2].stats.pfr, yes);
  assert.deepEqual(h[0].stats.threeBet, unknown);
  assert.equal(h[0].coverage.order, 'unknown');
});

test('concurrent folds leave a single 3-bet known but the folders’ opportunities uncertain', () => {
  const frames = [deal, [[0,.5,1,3]], [[0,9,1,3], '', [0,2]], [[0,9,1,9], '', [0,2]],
    [[0,0,0,0], flop[1], [0,2]], [[0,5,0,0], flop[1], [0,2]]];
  const [sb, bb] = players(record(frames));
  assert.equal(sb.line, '3bet');
  assert.equal(sb.coverage.order, 'known');
  assert.deepEqual(sb.stats.pfr, yes);
  assert.deepEqual(sb.stats.threeBet, yes);
  assert.deepEqual(sb.stats.cbet, yes);
  assert.deepEqual(bb.stats.threeBet, unknown);
  const [raiser,, caller] = players(record([deal, [[0,.5,1,3]], [[0,9,1,9], '', [0,2]]]));
  assert.deepEqual(raiser.stats.threeBet, unknown);
  assert.deepEqual(caller.stats.pfr, unknown);
});

test('checked straddle has its own known line without a voluntary contribution', () => {
  const co = players(record([[[0,.5,1,2]], [[2,.5,1,2]], flop]))[2];
  assert.deepEqual(co.stats.vpip, no);
  assert.deepEqual(co.stats.pfr, no);
  assert.equal(co.line, 'straddle-check');
});

test('C-bet and AF retain the bet before a raise, cutoffs mark only open streets unknown', () => {
  const frames = [deal, [[0,.5,1,3]], [[0,3,1,3]], flop, [[0,0,0,4],flop[1]], [[0,12,0,4],flop[1]]];
  const co = players(record(frames))[2];
  assert.deepEqual(co.stats.cbet, yes);
  assert.deepEqual(co.stats.af, {n: 1, opp: 0, unknown: 0});
  const partial = players(record(frames, {complete: false}))[2];
  assert.deepEqual(partial.stats.vpip, yes);
  assert.deepEqual(partial.stats.cbet, unknown);
  assert.deepEqual(players(record([deal], {complete: false}))[2].stats.vpip, unknown);
});

const river = [[0,0,0,0], '2c3c4d5h6s', [3]];
const shown = dir => record([deal, [[0,.5,1,3]], flop, [[0,0,0,0], '2c3c4d5h'], river, river], {dir});

test('showdown needs repeat confirmation, matching identity and non-conflicting cards', t => {
  const dir = tmp(t), h = shown(dir);
  assert.equal(players(h)[2].cls, 'QQ');
  assert.equal(record([deal, river], {dir}).shown.length, 0);
  assert.ok(!JSON.stringify(h).includes('anonymous-test'));
  assert.equal(fs.statSync(path.join(dir,'.salt')).mode & 0o777, 0o600);
  h.shown[0].pid = '0000000000000000';
  assert.equal(players(h)[2].shown, null);
  h.shown[0].pid = h.opp[2].pid;
  h.shown[0].cards = 'AsQd';
  assert.equal(players(h)[2].shown, null);
  h.opp[2].pid = null;
  h.opp[2].named = false;
  h.shown[0] = {k: h.opp[2].k, cards: 'QhQd'};
  assert.equal(players(h)[2].shown, null);
});

test('face-up cards are read even while the seat still looks like it holds card backs', t => {
  const full = [[0,0,0,0], '2c3c4d5h6s'];
  const h = record([deal, full, full], {dir: tmp(t), readReveal: (img, s) => (s.x > 0.8 ? 'QhQd' : null)});
  assert.equal(players(h)[2].cls, 'QQ');
});

test('old and partial logs review without inventing identities or counting fix lines as hands', () => {
  const h = record([deal]);
  delete h.opp;
  delete h.hero;
  assert.match(htmlReport(review(h), 'old'), /actions not recorded/i);
  assert.equal(review(h).summary.vpipPct, null);
  const parsed = parseLog([h,h,{v:1,hole:{}},{v:1,kind:'fix',uid:h.uid,set:{}}].map(JSON.stringify).join('\n'));
  assert.equal(parsed.hands.length, 1);
  assert.equal(parsed.skipped, 1);
  assert.equal(parsed.fixes.length, 1);
});

function cli(t) {
  const dir = tmp(t), file = path.join(dir,'session-a.jsonl');
  const h = shown(dir);
  const write = hands => fs.writeFileSync(file, hands.map(h => JSON.stringify(h)).join('\n'));
  write([h]);
  const run = (...args) => spawnSync(process.execPath, [path.join(__dirname, '..', 'tools', 'session-review', 'cli.js'), file, ...args], {encoding: 'utf8'});
  const ok = (...args) => {
    const r = run(...args);
    assert.equal(r.status, 0, r.stderr);
    return r.stdout;
  };
  const store = name => path.join(dir, 'opponents', name + '.jsonl');
  return {dir, h, id: h.opp[2].pid, run, ok, write, store, html: () => fs.readFileSync(file.replace('.jsonl','.html'),'utf8')};
}

test('I: normal review upserts, applies corrections, keeps scoped manual history separate', t => {
  const {h, id, ok, store, html} = cli(t);
  ok();
  const file = store('observations');
  const before = read(file);
  assert.match(ok(), /0 new, 0 updated/);
  assert.deepEqual(read(file), before);
  assert.match(ok('--fix', h.uid, h.opp[2].k, 'shown=JhJd'), /0 new, 1 updated/);
  assert.equal(read(file).find(r => r.id).cls, 'JJ');
  ok('--snapshot', id, 'hands=51','vpip=52.08','pfr=31.25','won=27.45');
  assert.match(html(), /52\.08%[\s\S]+31\.25%[\s\S]+27\.45%/);
  assert.match(html(), /they are not this player's range/);
  assert.match(html(), /Verified at hand .*0 distinct/);
  ok('--scope','table','--snapshot', id, 'hands=4');
  assert.doesNotMatch(html(), /52\.08%/);
  ok('--snapshot', id, 'hands=52','vpip=20.00');
  assert.match(html(), /20\.00%/);
  ok('--snapshot-clear', id);
  ok();
  assert.doesNotMatch(html(), /20\.00%/);
  const snaps = read(store('snapshots'));
  assert.equal(snaps.length, 4);
  assert.equal(snaps[2].supersedes, snaps[0].snap);
  assert.equal(snaps[3].kind, 'clear');
  for (const f of [file,store('snapshots')]) {
    assert.equal(fs.statSync(f).mode & 0o777, 0o600);
    assert.doesNotMatch(fs.readFileSync(f,'utf8'), /anonymous-test/);
  }
});

test('changing verification interval announces each due threshold once in the same store', t => {
  const {h, write, ok, html} = cli(t);
  const hands = Array.from({length:20}, (_,i) => ({...h, uid:'u'+i, t0:i+1}));
  write(hands.slice(0,15));
  assert.match(ok('--verify-every','15'), /due, 15/);
  write(hands);
  assert.match(ok('--verify-every','20'), /due, 20/);
  assert.match(html(), /<strong>New<\/strong>/);
  assert.doesNotMatch(ok('--verify-every','20'), /Verify /);
  assert.doesNotMatch(html(), /<strong>New<\/strong>/);
  assert.doesNotMatch(ok('--verify-every','15'), /Verify /);
});

test('custom report commands preserve the selected output path', t => {
  const {dir, ok} = cli(t);
  const out = path.join(dir, 'custom report.html');
  ok('--out', out);
  const html = fs.readFileSync(out, 'utf8');
  assert.match(html, /data-base="[^"]+ --out &#39;[^"]+custom report.html&#39;"/);
  assert.match(html, /--out &#39;[^<]+custom report.html&#39; --scope table/);
});

test('invalid input writes nothing', t => {
  const {dir, id, run} = cli(t);
  for (const args of ['hands=-1','hands=2.5','vpip=100.5','won=3.123'].map(v => ['--snapshot',id,v])
    .concat([['--snapshot','unknown','hands=1'],['--verify-every','9'],['--verify-every','21']])) {
    assert.equal(run(...args).status, 1);
  }
  assert.deepEqual(fs.readdirSync(dir).sort(), ['.salt','session-a.jsonl']);
});

test('verification thresholds, persistent prompt dedupe, reset and unknown evidence', t => {
  const {h, id, write, ok, store, html} = cli(t);
  const hands = Array.from({length:15}, (_,i) => ({...h, uid: 'hand'+i, t0:i+1}));
  write(hands.slice(0,14));
  assert.doesNotMatch(ok(), /Verify /);
  write([...hands,...hands]);
  assert.match(ok(), /due, 15/);
  assert.doesNotMatch(ok(), /Verify /);
  assert.match(html(), /due · 15/);
  assert.equal(fs.statSync(store('prompts')).mode & 0o777, 0o600);
  ok('--snapshot',id,'won=0');
  assert.doesNotMatch(html(), /due ·/);
  const rows = read(store('observations')).filter(r => r.id);
  assert.equal(sinceVerification(rows,id,null).size,15);
  assert.equal(dueReminders(rows.slice(0,10),[],[],'session',10)[0].reason,'due');
  const bad = players(record([deal]))[2];
  const prompt = dueReminders([bad],[],[]);
  assert.equal(prompt[0].reason,'unreliable');
  assert.equal(dueReminders([bad],[],prompt)[0].fresh,false);
});

test('identity grouping, replay and opportunity gates', t => {
  const row = players(shown(tmp(t)))[2];
  const second = {...row, uid:'second', log:'another'};
  const other = {...row, uid:'third', id:'1111111111111111'};
  const rows = upsert(upsert([], [row,second,other]).records,[row]).records;
  const groups = summarizeOpponents(rows,2);
  assert.equal(groups.length,2);
  assert.equal(groups[0].hands,2);
  assert.equal(groups[0].stats.vpip.pct,100);
  assert.equal(groups[0].stats.threeBet.pct,null);
  assert.equal(groups[1].stats.vpip.pct,null);
  assert.equal(dueReminders([row,{...second, id:null, log:row.log}],[],[])[0].reason,'unreliable');
});

test('live code never imports the offline stores', () => {
  for (const dir of ['src','tools/mirror-advisor']) {
    for (const name of fs.readdirSync(dir,{recursive:true}).filter(f => f.endsWith('.js'))) {
      assert.doesNotMatch(fs.readFileSync(path.join(dir,name),'utf8'), /require\(['"][^'"]*(observations|snapshots|identity)\.js/);
    }
  }
});

test('replaying the original after a correction preserves it and distinct logs merge only by verified identity', t => {
  const {h,id,ok,write,store} = cli(t);
  ok('--fix', h.uid, h.opp[2].k, 'shown=JhJd');
  write([h]);
  ok();
  assert.equal(read(store('observations')).find(r => r.id === id).shown, 'JhJd');
  const next = {...h, uid:'second', session:'1234567890abcdef'};
  write([next]);
  ok();
  assert.equal(read(store('observations')).filter(r => r.id === id).length,2);
  const a = players(record([deal]))[2];
  const b = players(record([deal]))[2];
  assert.notEqual(a.id,b.id);
  const noName = record([deal,river,river]);
  noName.opp[2].named = false;
  assert.equal(players(noName)[2].id,null);
});

// Manual figures (51 hands, 52.08%) must not show up in observed stat cells. Only cell text is checked: the player id is random
// hex and may legitimately contain "51" in an attribute or the id cell.
const statText = html => [...html.matchAll(/<td\b[^>]*>([\s\S]*?)<\/td>/g)].map(m => m[1].replace(/<[^>]*>/g, '')).join('|');
const noManualInStats = html => assert.doesNotMatch(statText(html), /52\.08|\b51\b/);

test('observed cells ignore a player id containing 51 but still catch manual values leaking in', () => {
  const id = 'a51a51a51a51a51a', rows = Array.from({length: 12}, (_, i) => ({id, uid: 'u' + i, t0: i, players: 6, pos: 'CO', line: 'open', cls: null, shown: null, fixed: false,
    v: [[i < 10 ? 1 : 0, 1, 0], [0, 1, 0], [0, 0, 0], [0, 0, 0], [0, 0, 0]]}));
  const g = aggregateOpp(rows)[0], meta = {[id]: {tpl: 0, manual: true, verify: null}};
  const page = oppTableHtml([g], {key: 'hands', dir: -1}, meta) + oppDetailHtml(g, meta);
  assert.match(page, /a51a51/);                       // the raw HTML does contain 51
  noManualInStats(page);                              // the stat cells do not
  const leak = structuredClone(g); leak.stats.vpip.n = 51;
  assert.throws(() => noManualInStats(oppTableHtml([leak], {key: 'hands', dir: -1}, meta)));            // 51 in a stat cell
  assert.throws(() => noManualInStats(page.replace('<td>12</td>', '<td>52.08%</td>')));                  // manual VPIP in a cell
  assert.throws(() => noManualInStats(oppDetailHtml(leak, meta)));
});

test('manual column and observed opportunities stay separate, including different denominators', t => {
  const {h,id,ok,write,html} = cli(t);
  const fold = record([deal, [[0,.5,1,0],'',[3]]]);
  fold.opp[2].pid = id;
  write(Array.from({length:12}, (_,i) => ({...(i < 10 ? h : fold), uid:'u'+i, t0:i+1})));
  ok('--snapshot', id, 'hands=51', 'vpip=52.08', 'pfr=31.25', 'won=27.45');
  const page = html();
  const json = (name) => JSON.parse(page.match(new RegExp('<script type="application/json" id="' + name + '">([\\s\\S]*?)</script>'))[1]);
  const meta = json('ometa'), rows = json('orows').filter(r => r.id === id);
  // Manual snapshot: the template this same player's meta points at.
  const manual = page.match(new RegExp('<template id="opp-tpl-' + meta[id].tpl + '">[\\s\\S]*?</template>'))[0];
  assert.match(manual, /<td>51<\/td>/);
  assert.match(manual, /<td>52\.08%<\/td>/);
  // Observed: 10 of 12 hands VPIP'd, rendered for the same id, apart from the manual figures.
  const g = aggregateOpp(rows)[0];
  assert.deepEqual([g.id, g.hands, g.stats.vpip.n, g.stats.vpip.opp], [id, 12, 10, 12]);
  const tr = oppTableHtml([g], {key: 'hands', dir: -1}, meta).match(/<tr class="orow"[\s\S]*?<\/tr>/)[0];
  assert.ok(tr.includes('data-opp="' + id + '"'));
  assert.match(tr, /10\/12/);
  const rendered = page.match(new RegExp('<tr class="orow"[^>]*data-opp="' + id + '"[^>]*>[^]*?</tr>'))[0];
  assert.match(rendered, /<td>12<\/td><td><span[^>]*>10\/12<\/span>/);
  noManualInStats(rendered);
  assert.match(oppDetailHtml(g, meta), /VPIP<\/th><td>10\/12<\/td>/);                  // 12 opportunities: counts only, no percentage
  noManualInStats(tr + oppDetailHtml(g, meta));
  assert.doesNotMatch(manual, /10\/12/);
  const section = manual;
  assert.doesNotMatch(section, /<td>(25|61|63|26\.56%?)<\/td>/);
});

test('ambiguous ties, missing button and incomplete showdown are not silently attributed', t => {
  const tie = players(record([deal, [[0,3,1,3]], flop], {button:null}));
  assert.deepEqual(tie[0].stats.pfr,unknown);
  assert.deepEqual(tie[2].stats.threeBet,unknown);
  const h = shown(tmp(t));
  h.complete = false;
  assert.equal(players(h)[2].shown,null);
  h.complete = true;
  h.opp[0].pid = h.opp[2].pid;
  assert.equal(players(h)[2].id,null);
  assert.equal(players(h)[2].shown,null);
});
