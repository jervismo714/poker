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

test('digits 0 and 1 and the decimal point, in typefaces the templates were not built from', () => {
  const img = fixture('amounts-synthetic.png');
  const expected = [10.5, 100, 0.5, 70.5, 10.5, 100, 0.5, 70.5];
  expected.forEach((value, i) => {
    const box = {x0: 0, y0: i * 90, x1: img.width, y1: i * 90 + 90};
    assert.deepStrictEqual(A.readRegion(img, box, A.gold), BB(value), `band ${i}`);
  });
});

test('a table without a call amount reads as a check (call 0)', () => {
  const img = fixture(TABLES[0]);
  const {box} = scan(img).board[0];
  // Paint over the call button's figure with its own background colour.
  const blank = V.copyBlock(img, 380, 2330, 300, 100, 520, 2410);
  const {toCall} = A.read(blank, {board: [{box}]});
  assert.ok(toCall === null || toCall.value === 0, 'never a wrong amount');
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
