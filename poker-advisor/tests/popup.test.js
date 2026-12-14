const test = require('node:test');
const assert = require('node:assert');
const path = require('path');
const {decodePng} = require('./png.js');
const {sheetOpen, parsePopup, isProfile} = require('../tools/mirror-advisor/lib/popup.js');
const {OpponentProfiler} = require('../tools/mirror-advisor/lib/profiler.js');
const {villainProfile} = require('../tools/mirror-advisor/lib/villain.js');
const {Analyzer} = require('../tools/mirror-advisor/lib/analyzer.js');

// OCR lines of the profile sheet (Traditional Chinese labels) with a made-up player, as Vision reports them (fractions, y up).
const L = (text, x, y) => ({text, x, y});
const SHEET = [L('底池', 0.46, 0.57), L('Tester_one D', 0.25, 0.47), L('59', 0.04, 0.42), L('當前牌桌狀態', 0.02, 0.36), L('NLH', 0.45, 0.32),
  L('牌局', 0.14, 0.28), L('VPIP', 0.35, 0.28), L('PFR', 0.56, 0.28), L('贏', 0.77, 0.28),
  L('496', 0.13, 0.25), L('59.79%', 0.31, 0.25), L('30.1%', 0.53, 0.25), L('33.06%', 0.74, 0.25), L('請輸入備註', 0.05, 0.14)];
const panel = (w = 900, h = 1900) => {
  const data = new Uint8ClampedArray(w * h * 4);
  for (let i = 0; i < data.length; i += 4) { data[i] = 36; data[i + 1] = 39; data[i + 2] = 44; data[i + 3] = 255; }
  return {width: w, height: h, data};
};
const seat = (p, name, y = 0.2) => { const s = p.seatAt(0.5, y); s.text = name; s.lastSeen = p.now(); return s; };

test('parsePopup reads name and the four figures, and refuses anything incomplete', () => {
  assert.deepStrictEqual(parsePopup(SHEET), {name: 'Tester_one', hands: 496, vpip: 59.79, pfr: 30.1, win: 33.06});
  assert.strictEqual(parsePopup(SHEET.filter((l) => l.text !== '30.1%')), null);
  assert.strictEqual(parsePopup(SHEET.filter((l) => l.text !== 'PFR')), null);
  assert.strictEqual(parsePopup(SHEET.map((l) => (l.text === '59.79%' ? L('159.79%', l.x, l.y) : l))), null);
});

test('the hero own sheet (總金額 header) is not an opponent popup: still a profile, never parsed', () => {
  const hero = SHEET.concat(L('總金額', 0.04, 0.5));
  assert.ok(isProfile(hero));
  assert.strictEqual(parsePopup(hero), null);
});

test('parsePopup: PFR above VPIP, thousands separator, comma decimals, OCR letter-for-digit', () => {
  const with_ = (t, v) => SHEET.map((l) => (l.text === t ? L(v, l.x, l.y) : l));
  assert.strictEqual(parsePopup(with_('30.1%', '60.5%')), null);
  assert.strictEqual(parsePopup(with_('496', '1,234')).hands, 1234);
  const c = parsePopup(with_('59.79%', '59,79%'));
  assert.strictEqual(c.vpip, 59.79);
  const o = parsePopup(with_('59.79%', '59.79%').map((l) => (l.text === '496' ? L('4O6', l.x, l.y) : l.text === '30.1%' ? L('3O.l%', l.x, l.y) : l)));
  assert.deepStrictEqual([o.hands, o.pfr], [406, 30.1]);
});

test('sheetOpen: the flat panel yes, a real table frame no', () => {
  assert.ok(sheetOpen(panel()));
  const busy = panel(); // a tall sheet has figures on the bottom rows: only the side margins count
  for (let y = Math.floor(0.86 * busy.height); y < busy.height; y++) for (let x = 100; x < 800; x++) busy.data.set([230, 230, 230, 255], (y * busy.width + x) * 4);
  assert.ok(sheetOpen(busy));
  assert.ok(!sheetOpen(decodePng(path.join(__dirname, 'fixtures', 'mirror-clubgg-8-opponent-names.png'))));
});

test('popup figures fill the matching seat; typed edits still win; unknown or ambiguous names store nothing', () => {
  const p = new OpponentProfiler();
  const s = seat(p, 'Tester_one');
  assert.ok(p.setPopup('Tester_one', {hands: 496, vpip: 59.79, pfr: 30.1, win: 33.06}));
  assert.deepStrictEqual([p.stats(s).vpip, p.stats(s).pfr, p.stats(s).reliable, p.stats(s).edited], [59.79, 30.1, true, false]);
  p.setOverride(0.5, 0.2, {vpip: 20});
  assert.deepStrictEqual([p.stats(s).vpip, p.stats(s).pfr], [20, 30.1]);
  assert.notStrictEqual(p.setPopup('Someone_else', {vpip: 1, pfr: 1}), true);
  const twin = p.seatAt(0.8, 0.8); twin.text = 'Tester_one';
  assert.notStrictEqual(p.setPopup('Tester_one', {vpip: 5, pfr: 5}), true);
});

test('a 3-hand popup (50%/50%/66.66%) is shown but low confidence: app-sourced, not reliable', () => {
  const p = new OpponentProfiler();
  const s = seat(p, 'Tester_one');
  assert.ok(p.setPopup('Tester_one', {hands: 3, vpip: 50, pfr: 50, win: 66.66}));
  assert.deepStrictEqual([p.stats(s).reliable, p.stats(s).app, p.stats(s).vpip], [false, true, 50]);
});

test('a short seat name never matches a longer popup name; seats from earlier tables are ignored', () => {
  let t = 1e9;
  const p = new OpponentProfiler({now: () => t});
  seat(p, 'Tim');
  assert.notStrictEqual(p.setPopup('Timothy', {vpip: 5, pfr: 5, hands: 9}), true);
  t += 11 * 60 * 1000;
  assert.notStrictEqual(p.setPopup('Tim', {vpip: 5, pfr: 5, hands: 9}), true);
});

test('popup figures lapse with time and when local hands outgrow them', () => {
  let t = 1e9;
  const p = new OpponentProfiler({now: () => t});
  const s = seat(p, 'Tester_one');
  p.setPopup('Tester_one', {hands: 50, vpip: 59, pfr: 30, win: 1});
  assert.strictEqual(p.stats(s).vpip, 59);
  s.hands = 60; s.vpip = 6; // counted 10%
  assert.strictEqual(p.stats(s).vpip, 10);
  s.hands = 20; s.vpip = 2;
  assert.strictEqual(p.stats(s).vpip, 59);
  t += 5 * 3600 * 1000;
  assert.strictEqual(p.stats(s).vpip, 10);
});

test('villain profile takes the app figures as given', () => {
  const p = new OpponentProfiler();
  const s = seat(p, 'Tester_one');
  p.setPopup('Tester_one', {hands: 496, vpip: 59.79, pfr: 30.1, win: 33});
  assert.match(villainProfile(p.stats(s)).name, /app profile: VPIP 60%/);
});

test('analyzer reads the sheet once per opening and skips the table scan meanwhile', async () => {
  const profiler = new OpponentProfiler();
  const s = seat(profiler, 'Tester_one');
  let asked = 0;
  const a = new Analyzer({}, {profiler, ocrLines: async () => { asked++; return SHEET; }});
  a.watchSheet(panel());
  await new Promise((r) => setImmediate(r));
  assert.strictEqual(a.analyze(panel()), null); // confirmed by the title: the table scan is skipped
  assert.strictEqual(asked, 1);
  assert.strictEqual(profiler.stats(s).vpip, 59.79);
});

test('analyzer: another grey dialog neither suspends the scan nor re-runs OCR in a flicker; a late seat name still matches', async () => {
  const profiler = new OpponentProfiler();
  let asked = 0, lines = [L('Settings', 0.4, 0.5)];
  const a = new Analyzer({}, {profiler, ocrLines: async () => { asked++; return lines; }});
  assert.ok(!a.watchSheet(panel()));       // OCR started, nothing confirmed yet
  assert.ok(!a.watchSheet(panel()));       // in flight: no second run
  await new Promise((r) => setImmediate(r));
  assert.strictEqual(asked, 1);
  assert.ok(!a.watchSheet(panel()));       // still no title: the scan stays on
  // a real sheet whose seat is named only afterwards
  const b = new Analyzer({}, {profiler, ocrLines: async () => SHEET});
  b.watchSheet(panel());
  await new Promise((r) => setImmediate(r));
  assert.ok(b.watchSheet(panel()));
  b.matchPopup();
  const s = seat(profiler, 'Tester_one');
  b.matchPopup();
  assert.strictEqual(profiler.stats(s).vpip, 59.79);
});

test('an unparsed sheet is re-read while open; an unmatched name is retried and reported until it is seen', async () => {
  const profiler = new OpponentProfiler();
  let asked = 0;
  const a = new Analyzer({}, {profiler, ocrLines: async () => (++asked < 2 ? [L('當前牌桌狀態', 0.5, 0.6)] : SHEET)});
  const tick = () => new Promise((r) => setImmediate(r));
  a.watchSheet(panel()); await tick();
  assert.strictEqual(a.popupDiag.reason, 'parse failed');
  a.sheetOcr.at = 0; a.watchSheet(panel()); await tick();
  assert.strictEqual(asked, 2);
  a.matchPopup();
  assert.strictEqual(a.popupDiag.reason, 'waiting: name not seen at a seat (0 of 0 seats have a name)');
  const s = seat(profiler, 'Tester_one');
  a.matchPopup();
  assert.strictEqual(a.popupDiag.reason, 'matched a seat');
  assert.strictEqual(profiler.stats(s).vpip, 59.79);
});

test('a failed read after the title was confirmed keeps the table scan suspended until the sheet closes', async () => {
  let n = 0;
  const a = new Analyzer({}, {profiler: new OpponentProfiler(), ocrLines: async () => (++n === 1 ? SHEET : null)});
  const tick = () => new Promise((r) => setImmediate(r));
  a.watchSheet(panel()); await tick();
  a.sheetOcr.done = false; a.sheetOcr.at = 0;
  a.watchSheet(panel()); await tick();
  assert.strictEqual(n, 2);
  assert.ok(a.watchSheet(panel()));
});

test('tolerant popup match: one OCR slip still finds the single seat; ties and short names never do', () => {
  const fig = {hands: 80, vpip: 30, pfr: 20, win: 10};
  const p = new OpponentProfiler();
  const s = seat(p, 'Tester_0ne'); // 0 read for o
  assert.strictEqual(p.setPopup('tester_one', fig), true);
  assert.strictEqual(p.stats(s).vpip, 30);
  const q = new OpponentProfiler();
  const a = seat(q, 'Alexander_k'), b = seat(q, 'Alexander_m', 0.6);
  assert.strictEqual(q.setPopup('Alexander_x', fig), 'ambiguous');
  assert.ok(!a.popup && !b.popup);
  const r = new OpponentProfiler();
  const t = seat(r, 'Tom');
  assert.notStrictEqual(r.setPopup('Tim', fig), true); // 3 chars: exact only
  assert.ok(!t.popup);
  assert.strictEqual(r.nameCount().named, 1);
});

test('name OCR is retried until letters come back, and stops at its cap', async () => {
  const profiler = new OpponentProfiler();
  const s = seat(profiler, null);
  profiler.setText = (id, sig, text) => { s.text = text; return true; }; // the fingerprint check is not under test
  let asked = 0;
  const a = new Analyzer({}, {profiler, ocr: async () => (++asked < 2 ? '?' : 'Tester_one')});
  const tick = () => new Promise((r) => setImmediate(r));
  const seen = [{x: s.x, y: s.y, name: {image: {}}}];
  for (let i = 0; i < 8; i++) { a.readNames(seen); await tick(); for (const v of a.ocrAsked.values()) v.at = 0; }
  assert.strictEqual(asked, 2); // second read gave letters: no more asks
  assert.strictEqual(s.text, 'Tester_one');
  const q = new OpponentProfiler();
  const s2 = seat(q, null);
  let n = 0;
  const b = new Analyzer({}, {profiler: q, ocr: async () => { n++; return '?'; }});
  for (let i = 0; i < 10; i++) { b.readNames([{x: s2.x, y: s2.y, name: {image: {}}}]); await tick(); for (const v of b.ocrAsked.values()) v.at = 0; }
  assert.strictEqual(n, 4);
});
