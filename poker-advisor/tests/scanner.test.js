const test = require('node:test');
const assert = require('node:assert');
const path = require('path');
const {decodePng} = require('./png.js');
const V = require('./variants.js');
const {scan, readCard} = require('../src/scanner.js');

// Jervis's screenshots (ClubGG, iPhone, portrait): file name -> [hole, board]. Every real screenshot
// that ever scanned wrong belongs here; see SCANNER.md for what the set should cover.
const FIXTURES = {
  'table-qd6c-3c5sAs3s.png': [['Qd', '6c'], ['3c', '5s', 'As', '3s']],
  'table-5c2s-Qc7c4sKd.png': [['5c', '2s'], ['Qc', '7c', '4s', 'Kd']],
  'clubgg-QsTd-preflop.png': [['Qs', 'Td'], []],
  'clubgg-Ah9h-preflop.png': [['Ah', '9h'], []],
  // Real mirror frame: flop whose big centre pips split each card's white run in two on the middle rows.
  'mirror-clubgg-KsTc-2d5h5c-flop.png': [['Ks', 'Tc'], ['2d', '5h', '5c']],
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

for (const [file, scale, expected] of [
  ['mirror-pokerstars-5c2s-Qc7c4sKd.png', 0.75, ['Qc', '7c', '4s', 'Kd']],
  ['mirror-clubgg-KsTc-2d5h5c-flop.png', 0.45, ['2d', '5h', '5c']],
  ['table-board-only.png', 0.9, ['3c', '5s', 'As', '3s']],
]) {
  test(`${file} at ${scale * 100}%: reads the board when the whitest row is below the centre pips`, () => {
    const {board} = scan(V.downscale(load(file), scale));
    assert.deepStrictEqual(names(board), expected);
  });
}

test('synthetic tables in typefaces outside the template set, some downscaled: never wrong, mostly read', () => {
  const dir = path.join(__dirname, 'fixtures', 'synthetic');
  const cases = require(path.join(dir, 'expected.json'));
  let total = 0, read = 0;
  for (const {file, scale, hole, board} of cases) {
    assert.ok(typeof scale === 'number', `${file}: expected.json entry has no scale`);
    const img = decodePng(path.join(dir, file));
    const got = assertNeverWrong(img, [hole, board], file);
    assert.strictEqual(got.hole.length + got.board.length, hole.length + board.length, `${file}: cards found`);
    if (scale !== 1) continue; // downscaled cases only guard against wrong reads
    for (const c of [...got.hole, ...got.board]) { total++; if (c.rank && c.suit) read++; }
  }
  const expected = cases.filter((c) => c.scale === 1).reduce((n, c) => n + c.hole.length + c.board.length, 0);
  assert.strictEqual(total, expected, 'every full-size card found');
  assert.ok(read / total >= 0.9, `read ${read} of ${total} full-size cards`);
});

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

test('shaky flag marks weak reads only: ClubGG slanted 10 is shaky, clean reads are not', () => {
  const {hole} = scan(load('clubgg-QsTd-preflop.png'));
  assert.strictEqual(hole[0].shaky, false);
  assert.strictEqual(hole[1].shaky, true);
  const {board} = scan(TABLE);
  assert.ok(board.every((c) => !c.shaky));
});

test('ClubGG in Chinese: tilted "10" hole card and the 讓牌 (check) button', () => {
  const img = require('../src/png.js').decodePngBuffer(require('fs').readFileSync(require('path').join(__dirname, 'fixtures', 'mirror-clubgg-zh-JsTs-check.png')));
  const {hole} = require('../src/scanner.js').scan(img);
  require('assert').deepStrictEqual(hole.map((c) => c.rank + c.suit), ['Js', 'Ts']);
  require('assert').strictEqual(require('../src/amounts.js').read(img, {hole}).toCall.value, 0);
});
