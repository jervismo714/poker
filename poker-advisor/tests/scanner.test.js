const test = require('node:test');
const assert = require('node:assert');
const path = require('path');
const {decodePng} = require('./png.js');
const V = require('./variants.js');
const {scan, readCard} = require('../src/scanner.js');

const TABLE = decodePng(path.join(__dirname, 'fixtures', 'table-qd6c-3c5sAs3s.png'));
const HOLE = ['Qd', '6c'];
const BOARD = ['3c', '5s', 'As', '3s'];
const names = (cards) => cards.map((c) => `${c.rank}${c.suit}`);

/** Every card is either read correctly or left unknown: a wrong card is never returned. */
function assertNeverWrong(img, label) {
  const {hole, board} = scan(img);
  const pairs = [[hole, HOLE], [board, BOARD]];
  for (const [cards, expected] of pairs) {
    if (!cards.length) continue;
    assert.strictEqual(cards.length, expected.length, `${label}: card count`);
    cards.forEach((c, i) => {
      if (c.rank) assert.strictEqual(c.rank, expected[i][0], `${label}: rank of card ${i}`);
      if (c.suit) assert.strictEqual(c.suit, expected[i][1], `${label}: suit of card ${i}`);
    });
  }
  return {hole, board};
}

test('reads hole and board cards from a four-colour mobile table', () => {
  const {hole, board} = scan(TABLE);
  assert.deepStrictEqual(names(hole), HOLE);
  assert.deepStrictEqual(names(board), BOARD);
});

test('two-colour deck: suits come from the pip shape', () => {
  const {hole, board} = scan(V.twoColour(TABLE));
  assert.deepStrictEqual(names(hole), HOLE);
  assert.deepStrictEqual(names(board), BOARD);
});

test('navy spades are not read as diamonds', () => {
  const {board} = assertNeverWrong(V.navySpades(TABLE), 'navy');
  assert.ok(board.some((c) => c.suit === 's'), 'spades still readable');
});

for (const [label, img] of [
  ['dimmed to 85%', () => V.dim(TABLE, 0.85)],
  ['dimmed to 72%', () => V.dim(TABLE, 0.72)],
  ['downscaled to 60%', () => V.downscale(TABLE, 0.6)],
  ['downscaled to 45%', () => V.downscale(TABLE, 0.45)],
  ['downscaled to 33%', () => V.downscale(TABLE, 0.33)],
]) {
  test(`${label}: reads the right card or nothing`, () => { assertNeverWrong(img(), label); });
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
