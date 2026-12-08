const test = require('node:test');
const assert = require('node:assert');
const path = require('path');
const {decodePng} = require('./png.js');
const {scan, readCard} = require('../src/scanner.js');

const fixture = (name) => decodePng(path.join(__dirname, 'fixtures', name));
const names = (cards) => cards.map((c) => `${c.rank}${c.suit}`);

test('reads hole and board cards from a four-colour mobile table', () => {
  const {hole, board} = scan(fixture('table-qd6c-3c5sAs3s.png'));
  assert.deepStrictEqual(names(hole), ['Qd', '6c']);
  assert.deepStrictEqual(names(board), ['3c', '5s', 'As', '3s']);
});

test('a card region with no corner glyph reads as unknown instead of guessing', () => {
  const img = {width: 60, height: 90, data: new Uint8ClampedArray(60 * 90 * 4).fill(245)};
  assert.deepStrictEqual(readCard(img, {x: 5, y: 5, w: 50, h: 80}), {box: {x: 5, y: 5, w: 50, h: 80}, rank: null, suit: null});
});
