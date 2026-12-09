const test = require('node:test');
const assert = require('node:assert');
const path = require('path');
const {decodePng} = require('./png.js');
const V = require('./variants.js');
const {scan} = require('../src/scanner.js');
const K = require('../src/seats.js');

const fixture = (name) => decodePng(path.join(__dirname, 'fixtures', name));
const TABLES = ['table-5c2s-Qc7c4sKd.png', 'table-qd6c-3c5sAs3s.png'];
const seatsOf = (img) => K.readSeats(img, scan(img));

for (const name of TABLES) {
  test(`${name}: hero and one opponent with cards and a 2 BB bet in front`, () => {
    const seats = seatsOf(fixture(name));
    assert.deepStrictEqual(seats.map((s) => [s.hero, s.stack, s.hasCards, s.bet]), [[true, 99, true, null], [false, 97, true, 2]]);
    const [, opp] = seats;
    assert.ok(opp.x > 0.8 && opp.y > 0.55 && opp.y < 0.7, `opponent sits right of the table: ${opp.x}, ${opp.y}`);
    assert.ok(opp.plate.x1 - opp.plate.x0 > 150 && opp.plate.y1 - opp.plate.y0 > 80, 'plate box is a real crop');
  });
}

test('the pot pile (a chip label far from every seat) is not anybody\'s bet', () => {
  const labels = K.chipLabels(fixture(TABLES[0]));
  assert.strictEqual(labels.length, 2);
  assert.strictEqual(seatsOf(fixture(TABLES[0])).filter((s) => s.bet !== null).length, 1);
});

test('no card backs above the plate reads as a player who has folded', () => {
  const img = fixture(TABLES[0]);
  const [, opp] = seatsOf(img);
  const {plate} = opp;
  // Paint plain felt (taken from an empty part of the table) over the card backs, leave the plate alone.
  const w = plate.x1 - plate.x0 + 40;
  const folded = V.copyBlock(img, 300, 1500, w, plate.y0 - 40 - (plate.y0 - 260), plate.x0 - 20, plate.y0 - 260);
  const [, after] = seatsOf(folded);
  assert.strictEqual(after.stack, 97, 'plate still read');
  assert.strictEqual(after.hasCards, false);
});

test('chip labels read in typefaces the templates were not built from, and nothing else is a label', () => {
  const img = fixture('chip-labels.png');
  const values = K.chipLabels(img).map((l) => l.value).sort((a, b) => a - b);
  assert.deepStrictEqual(values, [2, 2, 6.5, 6.5, 10, 10, 100, 100]);
  assert.deepStrictEqual(K.chipLabels({width: 300, height: 600, data: new Uint8ClampedArray(300 * 600 * 4).fill(30)}), []);
});

for (const [label, make] of [
  ['dimmed to 85%', (img) => V.dim(img, 0.85)],
  ['downscaled to 60%', (img) => V.downscale(img, 0.6)],
  ['downscaled to 45%', (img) => V.downscale(img, 0.45)],
]) {
  test(`${label}: seats and bets are right or missing, never wrong`, () => {
    const img = make(fixture(TABLES[0]));
    for (const s of K.readSeats(img, scan(img))) {
      assert.ok([97, 99].includes(s.stack), `stack ${s.stack}`);
      if (s.bet !== null) assert.strictEqual(s.bet, 2);
    }
  });
}

test('with the hole cards unread the lowest seat is still the hero, not an opponent', () => {
  const seats = K.readSeats(fixture(TABLES[1]), {hole: []});
  assert.deepStrictEqual(seats.map((s) => [s.hero, s.stack]), [[true, 99], [false, 97]]);
});

test('an opponent in the upper table is not mistaken for the hero when the hero\'s own seat is unread', () => {
  const seats = K.readSeats(fixture('table-board-only.png'), {hole: []});
  assert.ok(seats.length >= 1 && seats.every((s) => !s.hero), JSON.stringify(seats.map((s) => [s.hero, s.y])));
});

test('mirror frame (914px, blurrier glyphs): both "2BB" chip labels are read', () => {
  const labels = K.chipLabels(fixture('mirror-pokerstars-5c2s-Qc7c4sKd.png'));
  assert.deepStrictEqual(labels.map((l) => l.value), [2, 2]);
  const seats = seatsOf(fixture('mirror-pokerstars-5c2s-Qc7c4sKd.png'));
  assert.deepStrictEqual(seats.map((s) => [s.hero, s.bet]), [[true, null], [false, 2]]);
});
