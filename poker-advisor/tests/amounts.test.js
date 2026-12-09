const test = require('node:test');
const assert = require('node:assert');
const path = require('path');
const {decodePng} = require('./png.js');
const V = require('./variants.js');
const {scan} = require('../src/scanner.js');
const A = require('../src/amounts.js');

const fixture = (name) => decodePng(path.join(__dirname, 'fixtures', name));
const TABLES = ['table-qd6c-3c5sAs3s.png', 'table-5c2s-Qc7c4sKd.png'];
const BB = (value) => ({value, unit: 'BB'});
const readTable = (img) => A.read(img, scan(img));

for (const name of TABLES) {
  test(`${name}: pot, call, hero and opponent stack`, () => {
    assert.deepStrictEqual(readTable(fixture(name)), {pot: BB(4), toCall: BB(2), hero: BB(99), others: [BB(97)]});
  });
}

test('works without a board (pot found by position)', () => {
  const img = fixture(TABLES[0]);
  assert.deepStrictEqual(A.read(img).pot, BB(4));
});

test('decimal amounts: 6.5 BB pasted onto the call button', () => {
  const img = fixture(TABLES[0]);
  // "6.5 BB" from the 75% raise button (x 905..1085, y 2095..2170) over "2 BB" on the call button.
  const patched = V.copyBlock(img, 905, 2095, 180, 75, 520, 2420);
  assert.deepStrictEqual(readTable(patched).toCall, BB(6.5));
});

/** Reads every 90px band of a synthetic fixture: two fonts, each repeating `expected`. */
function readBands(name, expected) {
  const img = fixture(name);
  return [...expected, ...expected].map((_, i) => A.readRegion(img, {x0: 0, y0: i * 90, x1: img.width, y1: i * 90 + 90}, A.gold));
}

test('digits 0 and 1 and the decimal point, in typefaces the templates were not built from', () => {
  const expected = [10.5, 100, 0.5, 70.5];
  const got = readBands('amounts-synthetic.png', [...expected, 1000, 1000, 6.5]);
  [...expected, 1000, 1000, 6.5, ...expected, 1000, 1000, 6.5].forEach((value, i) => assert.deepStrictEqual(got[i], BB(value), `band ${i}`));
});

test('1.000 and 1,000 are a thousand, 6,5 is six and a half', () => {
  const [, , , , dot, comma, decimalComma] = readBands('amounts-synthetic.png', [0, 0, 0, 0, 0, 0, 0]);
  assert.deepStrictEqual([dot, comma, decimalComma], [BB(1000), BB(1000), BB(6.5)]);
});

test('touching digits are cut apart: "100" is not read as 1', () => {
  const expected = [100, 10, 25, 110, 1001];
  const got = readBands('amounts-tight.png', expected);
  // First typeface: every line reads exactly. Second: right or unsure, never a different number.
  expected.forEach((value, i) => assert.deepStrictEqual(got[i], BB(value), `band ${i}`));
  expected.forEach((value, i) => { if (got[i + 5]) assert.deepStrictEqual(got[i + 5], BB(value), `band ${i + 5}`); });
});

test('"Check" on the call button is a positive no-bet signal; a missing figure alone is not', () => {
  const toCall = (name) => A.read(fixture(`button-${name}.png`)).toCall;
  assert.deepStrictEqual(toCall('check'), BB(0));
  assert.deepStrictEqual(toCall('check-inter'), BB(0));
  for (const name of ['call-grey', 'fold-only', 'blank']) assert.strictEqual(toCall(name), null, name);
});

test('a table whose call figure is erased is unknown, not a check', () => {
  const img = fixture(TABLES[0]);
  const blank = V.copyBlock(img, 380, 2330, 300, 100, 520, 2410);
  assert.strictEqual(A.read(blank, scan(blank)).toCall, null);
});

test('without hole cards the hero is unknown and no stack is counted as an opponent by mistake', () => {
  const img = fixture(TABLES[0]);
  const got = A.read(img, {board: scan(img).board});
  assert.strictEqual(got.hero, null);
  assert.deepStrictEqual(got.others, [BB(99), BB(97)]); // the page ignores these without a hero stack
});

test('a screenshot with no table reads nothing', () => {
  const img = {width: 400, height: 800, data: new Uint8ClampedArray(400 * 800 * 4).fill(40)};
  assert.deepStrictEqual(A.read(img), {pot: null, toCall: null, hero: null, others: []});
});

for (const [label, make] of [
  ['dimmed to 85%', (img) => V.dim(img, 0.85)],
  ['downscaled to 60%', (img) => V.downscale(img, 0.6)],
  ['downscaled to 45%', (img) => V.downscale(img, 0.45)],
]) {
  test(`${label}: every amount is right or unread, never wrong`, () => {
    const got = readTable(make(fixture(TABLES[0])));
    const want = {pot: BB(4), toCall: BB(2), hero: BB(99)};
    for (const key of Object.keys(want)) {
      if (got[key]) assert.deepStrictEqual(got[key], want[key], key);
    }
    for (const o of got.others) assert.deepStrictEqual(o, BB(97));
  });
}

test('an unrecognised mark between two digits makes the number unread, never joined ("1,5" is not 15)', () => {
  const img = fixture('amounts-stray-mark.png');
  for (let row = 0; row < 2; row++) {
    assert.strictEqual(A.readRegion(img, {x0: 0, y0: row * 90, x1: img.width, y1: row * 90 + 90}, A.gold), null, `row ${row}`);
  }
});

// Real mirrored PokerStars frame (`mirror-advisor --save-frames`): bold app font, hero "kamingg" bottom-left
// with a cyan "99 BB" on a dark pill under the hole cards. Used to read as null: the cyan ink is a lighter
// (r up to ~140) than the other skins and its digits score 0.73-0.80 against the templates (a smaller, softer mirror frame).
test('mirrored PokerStars frame: hero stack 99 BB, opponent 97 BB', () => {
  const img = fixture('mirror-pokerstars-5c2s-Qc7c4sKd.png');
  assert.deepStrictEqual(readTable(img), {pot: BB(4), toCall: BB(2), hero: BB(99), others: [BB(97)]});
});

test('small frames: the looser digit rule never turns ClubGG 100.5 into 1005', () => {
  const img = V.downscale(fixture('clubgg-QsTd-preflop.png'), 0.4);
  const {hero} = readTable(img);
  assert.ok(hero === null || hero.value === 100.5, `hero read as ${JSON.stringify(hero)}`);
});
