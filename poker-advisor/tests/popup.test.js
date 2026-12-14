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
const seat = (p, name) => { const s = p.seatAt(0.5, 0.2); s.text = name; s.lastSeen = p.now(); return s; };

test('parsePopup reads name and the four figures, and refuses anything incomplete', () => {
  assert.deepStrictEqual(parsePopup(SHEET), {name: 'Tester_one', hands: 496, vpip: 59.79, pfr: 30.1, win: 33.06, cbet: null, threeBet: null, wt: null, wsd: null, table: null});
  assert.strictEqual(parsePopup(SHEET.filter((l) => l.text !== '30.1%')), null);
  assert.strictEqual(parsePopup(SHEET.filter((l) => l.text !== 'PFR')), null);
  assert.strictEqual(parsePopup(SHEET.map((l) => (l.text === '59.79%' ? L('159.79%', l.x, l.y) : l))), null);
});

// The app's two-section sheet (made-up player): 總金額 on top, 當前牌桌狀態 below, each with a second row of C-Bet / 3-bet / WT / WSD.
const section = (head, y0, [h, v, p, w, c, t, wt, wsd]) => [L(head, 0.04, y0), L('牌局', 0.18, y0 - 0.06), L('VPIP', 0.40, y0 - 0.06), L('PFR', 0.60, y0 - 0.06), L('贏', 0.82, y0 - 0.06),
  L(h, 0.18, y0 - 0.09), L(v, 0.40, y0 - 0.09), L(p, 0.60, y0 - 0.09), L(w, 0.82, y0 - 0.09),
  L('C-Bet', 0.18, y0 - 0.12), L('3個下注', 0.40, y0 - 0.12), L('WT', 0.60, y0 - 0.12), L('WSD', 0.82, y0 - 0.12),
  L(c, 0.18, y0 - 0.15), L(t, 0.40, y0 - 0.15), L(wt, 0.60, y0 - 0.15), L(wsd, 0.82, y0 - 0.15)];
const TWO = [L('Tester_two', 0.25, 0.7), ...section('總金額', 0.6, ['300', '31.5%', '20.25%', '17%', '14%', '2.5%', '16%', '38%']),
  ...section('當前牌桌狀態', 0.3, ['90', '30%', '21%', '19.5%', '20%', '3.5%', '14%', '50%'])];

test('parsePopup reads both sections: lifetime figures are the main ones, the current table is kept as secondary', () => {
  const p = parsePopup(TWO);
  assert.deepStrictEqual([p.name, p.hands, p.vpip, p.pfr, p.win, p.cbet, p.threeBet, p.wt, p.wsd], ['Tester_two', 300, 31.5, 20.25, 17, 14, 2.5, 16, 38]);
  assert.deepStrictEqual(p.table, {hands: 90, vpip: 30, pfr: 21, win: 19.5, cbet: 20, threeBet: 3.5, wt: 14, wsd: 50});
  assert.ok(isProfile(TWO.filter((l) => l.text !== '當前牌桌狀態')));
  const onlyTotal = parsePopup(TWO.filter((l) => l.y > 0.4));
  assert.deepStrictEqual([onlyTotal.hands, onlyTotal.table], [300, null]);
  const onlyTable = parsePopup(TWO.filter((l) => l.y < 0.5 && l.text !== 'Tester_two').concat(L('Tester_two', 0.25, 0.4)));
  assert.deepStrictEqual([onlyTable.hands, onlyTable.vpip], [90, 30]);
  const broken = parsePopup(TWO.map((l) => (l.text === '31.5%' ? L('931.5%', l.x, l.y) : l)));
  assert.deepStrictEqual([broken.hands, broken.vpip, broken.table], [90, 30, null]); // the damaged section is dropped, never guessed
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
  assert.ok(!p.setPopup('Someone_else', {vpip: 1, pfr: 1}));
  const twin = p.seatAt(0.8, 0.8); twin.text = 'Tester_one';
  assert.ok(!p.setPopup('Tester_one', {vpip: 5, pfr: 5}));
});

test('a short seat name never matches a longer popup name; seats from earlier tables are ignored', () => {
  let t = 1e9;
  const p = new OpponentProfiler({now: () => t});
  seat(p, 'Tim');
  assert.ok(!p.setPopup('Timothy', {vpip: 5, pfr: 5, hands: 9}));
  t += 11 * 60 * 1000;
  assert.ok(!p.setPopup('Tim', {vpip: 5, pfr: 5, hands: 9}));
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
