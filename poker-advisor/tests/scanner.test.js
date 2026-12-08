const test = require('node:test');
const assert = require('node:assert');
const path = require('path');
const {decodePng} = require('./png.js');
const V = require('./variants.js');
const {scan, readCard} = require('../src/scanner.js');

// Jervis's screenshots: file name -> [hole, board].
const FIXTURES = {
  'table-qd6c-3c5sAs3s.png': [['Qd', '6c'], ['3c', '5s', 'As', '3s']],
  'table-5c2s-Qc7c4sKd.png': [['5c', '2s'], ['Qc', '7c', '4s', 'Kd']],
};
const load = (name) => decodePng(path.join(__dirname, 'fixtures', name));
const TABLE = load('table-qd6c-3c5sAs3s.png');
const names = (cards) => cards.map((c) => `${c.rank}${c.suit}`);

/** Every card is either read correctly or left unknown: a wrong card is never returned. */
function assertNeverWrong(img, [HOLE, BOARD], label) {
  const {hole, board} = scan(img);
  for (const [cards, expected] of [[hole, HOLE], [board, BOARD]]) {
    if (!cards.length) continue;
    assert.strictEqual(cards.length, expected.length, `${label}: card count`);
    cards.forEach((c, i) => {
      if (c.rank) assert.strictEqual(c.rank, expected[i][0], `${label}: rank of card ${i}`);
      if (c.suit) assert.strictEqual(c.suit, expected[i][1], `${label}: suit of card ${i}`);
    });
  }
  return {hole, board};
}

for (const [file, [HOLE, BOARD]] of Object.entries(FIXTURES)) {
  const img = load(file);

  test(`${file}: reads hole and board cards`, () => {
    const {hole, board} = scan(img);
    assert.deepStrictEqual(names(hole), HOLE);
    assert.deepStrictEqual(names(board), BOARD);
  });

  test(`${file}: two-colour deck, suits come from the pip shape`, () => {
    const {hole, board} = scan(V.twoColour(img));
    assert.deepStrictEqual(names(hole), HOLE);
    assert.deepStrictEqual(names(board), BOARD);
  });

  for (const [label, variant] of [
    ['navy spades', () => V.navySpades(img)],
    ['dimmed to 85%', () => V.dim(img, 0.85)],
    ['dimmed to 72%', () => V.dim(img, 0.72)],
    ['downscaled to 60%', () => V.downscale(img, 0.6)],
    ['downscaled to 45%', () => V.downscale(img, 0.45)],
    ['downscaled to 33%', () => V.downscale(img, 0.33)],
  ]) {
    test(`${file}: ${label}, reads the right card or nothing`, () => {
      assertNeverWrong(variant(), [HOLE, BOARD], `${file} ${label}`);
    });
  }
}

test('two cards read as the same card are both flagged and left unknown', () => {
  const [first, , , last] = scan(TABLE).board.map((c) => c.box);
  const img = V.copyBlock(TABLE, first.x, first.y, first.w, Math.round(first.w * 1.4), last.x, last.y);
  const {board} = scan(img);
  assert.deepStrictEqual(board.map((c) => Boolean(c.duplicate)), [true, false, false, true]);
  assert.strictEqual(board[0].rank, null);
  assert.strictEqual(board[3].suit, null);
  assert.deepStrictEqual(names(board.slice(1, 3)), ['5s', 'As']);
});

test('a card region with no corner glyph reads as unknown instead of guessing', () => {
  const img = {width: 60, height: 90, data: new Uint8ClampedArray(60 * 90 * 4).fill(245)};
  assert.deepStrictEqual(readCard(img, {x: 5, y: 5, w: 50}), {box: {x: 5, y: 5, w: 50}, rank: null, suit: null});
});
