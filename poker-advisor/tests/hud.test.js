const test = require('node:test');
const assert = require('node:assert');
const path = require('path');
const {decodePng} = require('./png.js');
const Hud = require('../src/hud.js');
const Scanner = require('../src/scanner.js');
const Seats = require('../src/seats.js');
const {buildSpot} = require('../tools/mirror-advisor/lib/advice.js');

const load = (name) => decodePng(path.join(__dirname, 'fixtures', name));
const text = (badge) => badge.map((c) => `${c.rank}${c.suit}`).join(' ');

test('the top-left hand badge reads the hero cards on every real fixture', () => {
  const expected = {
    'mirror-clubgg-KsTc-2d5h5c-flop.png': 'Ks Tc', 'clubgg-Ah9h-preflop.png': 'Ah 9h', 'clubgg-QsTd-preflop.png': 'Qs Td',
    'table-qd6c-3c5sAs3s.png': 'Qd 6c', 'table-5c2s-Qc7c4sKd.png': '5c 2s', 'mirror-pokerstars-5c2s-Qc7c4sKd.png': '5c 2s',
  };
  for (const [file, cards] of Object.entries(expected)) assert.strictEqual(text(Hud.readHandBadge(load(file))), cards, file);
});

test('no badge on an image without a green pill', () => {
  const img = {width: 900, height: 1800, data: new Uint8ClampedArray(900 * 1800 * 4).fill(40)};
  assert.strictEqual(Hud.readHandBadge(img), null);
});

test('a time bar under the hero marks the hero\'s turn; opponents show none on those frames', () => {
  for (const file of ['clubgg-Ah9h-preflop.png', 'clubgg-QsTd-preflop.png', 'table-qd6c-3c5sAs3s.png', 'table-5c2s-Qc7c4sKd.png', 'mirror-pokerstars-5c2s-Qc7c4sKd.png']) {
    const img = load(file), seats = Seats.readSeats(img, Scanner.scan(img)), bars = Hud.readTimeBars(img, seats);
    seats.forEach((s, i) => assert.strictEqual(bars[i], s.hero, `${file} seat ${i}`));
  }
});

test('with no readable stacks the bar under the hero cards still counts, and is absent when it is not the hero\'s turn', () => {
  const img = load('clubgg-Ah9h-preflop.png');
  assert.strictEqual(Hud.readHeroBarByCards(img, Scanner.scan(img).hole), true);
  const flop = load('mirror-clubgg-KsTc-2d5h5c-flop.png');
  assert.strictEqual(Hud.readHeroBarByCards(flop, Scanner.scan(flop).hole), false, 'the bar on that frame is under the opponent');
});

test('mergeHole fills an unread part from the badge, drops a disagreement, and rescues a missing hand', () => {
  const badge = [{rank: 'K', suit: 's'}, {rank: 'T', suit: 'c'}];
  const fill = Hud.mergeHole([{rank: null, suit: 's'}, {rank: 'T', suit: 'c'}], badge);
  assert.deepStrictEqual(fill.hole.map((c) => `${c.rank}${c.suit}`), ['Ks', 'Tc']);
  const clash = Hud.mergeHole([{rank: 'Q', suit: 's'}, {rank: 'T', suit: 'c'}], badge);
  assert.deepStrictEqual([clash.hole[0].rank, clash.hole[0].suit, clash.hole[1].rank], [null, null, 'T']);
  assert.match(clash.notes.join(), /disagree/);
  assert.strictEqual(Hud.mergeHole([], badge).hole.length, 2);
  assert.strictEqual(Hud.mergeHole([], [{rank: 'K', suit: null}, badge[1]]).hole.length, 0, 'a half-read badge never invents cards');
  const onBoard = Hud.mergeHole([{rank: null, suit: null}, {rank: 'T', suit: 'c'}], badge, [{rank: 'K', suit: 's'}]);
  assert.strictEqual(onBoard.hole[0].rank, null, 'a badge card that is already on the board is not trusted');
  assert.strictEqual(Hud.mergeHole(badge, null).hole, badge);
});

const read = (rank, suit) => ({rank, suit});
const flop = [read('2', 'd'), read('5', 'h'), read('5', 'c')];

test('on the hero\'s turn a missing pot or bet never gives a blank overlay, and says what was assumed', () => {
  const amounts = {pot: null, toCall: null, hero: {value: 100, unit: 'BB'}, others: []};
  const seats = [{hero: true, hasCards: true, bet: 0, stack: 100, unit: 'BB'}, {hero: false, hasCards: true, bet: 0, stack: 100, unit: 'BB'}];
  const scan = {hole: [read('K', 's'), read('T', 'c')], board: flop};
  assert.strictEqual(buildSpot(scan, amounts, seats, {}).status, 'partial');
  const spot = buildSpot(scan, amounts, seats, {heroTurn: true});
  assert.strictEqual(spot.status, 'ready');
  assert.ok(spot.assumptions.some((a) => /^pot .*not read/.test(a)) && spot.assumptions.some((a) => /bet to call/.test(a)));
});

test('"not read" messages name what is missing and never print question marks', () => {
  const amounts = {pot: null, toCall: null, hero: null, others: []};
  const half = buildSpot({hole: [read('K', null), read(null, null)], board: []}, amounts, [], {heroTurn: true});
  assert.strictEqual(half.status, 'waiting');
  assert.doesNotMatch(half.reason + half.shown.hole, /\?/);
  assert.match(half.reason, /your card 1/);
  assert.match(half.reason, /your turn/);
  const board = buildSpot({hole: [read('K', 's'), read('T', 'c')], board: [read('2', 'd'), read('5', null), read('5', 'c')]}, amounts, [], {});
  assert.match(board.reason, /board card 2/);
  assert.doesNotMatch(board.reason, /\?/);
});

test('chips-mode amounts say to switch to BB instead of "could not read"', () => {
  const amounts = {pot: {value: 4, unit: 'chips'}, toCall: null, hero: null, others: []};
  const spot = buildSpot({hole: [read('K', 's'), read('T', 'c')], board: flop}, amounts, [], {});
  assert.match(spot.reason, /switch the table to show big blinds/);
});

test('a half-read turn or river is never fed to the advice: it is advised on the cards that are read', () => {
  const amounts = {pot: {value: 6, unit: 'BB'}, toCall: {value: 2, unit: 'BB'}, hero: {value: 100, unit: 'BB'}, others: []};
  const seats = [{hero: true, hasCards: true, bet: 0, stack: 100, unit: 'BB'}, {hero: false, hasCards: true, bet: 2, stack: 100, unit: 'BB'}];
  const scan = {hole: [read('K', 's'), read('T', 'c')], board: [...flop, read('9', null)]};
  const spot = buildSpot(scan, amounts, seats, {heroTurn: true});
  assert.strictEqual(spot.status, 'ready');
  assert.strictEqual(spot.inp.board.length, 3);
  assert.ok(spot.assumptions.some((a) => /first 3 cards/.test(a)));
  assert.strictEqual(buildSpot(scan, amounts, seats, {}).status, 'waiting', 'off-turn a half-read board still waits');
});

test('chips-mode tables and an unreadable bet to call never get invented advice, but keep YOUR TURN', () => {
  const chipsAmounts = {pot: {value: 4, unit: 'chips'}, toCall: {value: 2, unit: 'chips'}, hero: null, others: []};
  const scan = {hole: [read('K', 's'), read('T', 'c')], board: flop};
  const chips = buildSpot(scan, chipsAmounts, [], {heroTurn: true});
  assert.strictEqual(chips.status, 'partial');
  assert.match(chips.reason, /switch the table to show big blinds/);
  assert.strictEqual(chips.heroTurn, true);
  const hidden = buildSpot(scan, {pot: {value: 6, unit: 'BB'}, toCall: null, hero: null, others: []}, [], {heroTurn: true});
  assert.strictEqual(hidden.status, 'partial');
  assert.match(hidden.reason, /bet to call.*your turn/i);
});

test('the YOUR TURN flag is part of the debounce: it turns on and off even when nothing else changes', () => {
  const {Analyzer} = require('../tools/mirror-advisor/lib/analyzer.js');
  const a = new Analyzer({iterations: 200});
  const cards = {hole: [read('A', 'h'), read('K', 'd')], board: []};
  const amounts = {pot: null, toCall: {value: 0.5, unit: 'BB'}, hero: {value: 100, unit: 'BB'}, others: []};
  const frame = (heroTurn) => ({cards, amounts, seats: [], actions: null, heroTurn});
  const turns = [true, true, false, false, true, true].map((t) => { const s = a.advance(frame(t)); return s && s.heroTurn; });
  assert.deepStrictEqual(turns, [null, true, null, false, null, true]);
});

test('mergeHole pairs crosswise when the badge lists the cards in the other order', () => {
  const badge = [{rank: 'T', suit: 'c'}, {rank: 'K', suit: 's'}];
  const fill = Hud.mergeHole([{rank: null, suit: 's'}, {rank: 'T', suit: 'c'}], badge);
  assert.deepStrictEqual(fill.hole.map((c) => `${c.rank}${c.suit}`), ['Ks', 'Tc']);
});

test('hero all-in (0 BB behind) gets "waiting for showdown", not fresh advice', () => {
  const scan = {hole: [read('A', 'c'), read('8', 's')], board: []};
  const amounts = {pot: {value: 10.3, unit: 'BB'}, toCall: null, hero: {value: 0, unit: 'BB'}, others: []};
  const spot = buildSpot(scan, amounts, [{hero: true, hasCards: true, bet: 8.1, stack: 0, unit: 'BB'}], {heroTurn: false});
  assert.strictEqual(spot.status, 'waiting');
  assert.match(spot.reason, /all-in.*showdown/);
});

test('preflop, a pot the chips in front do not explain is not advised as unopened; limped and ante pots still are', () => {
  const scan = {hole: [read('A', 'c'), read('8', 's')], board: []};
  const seat = (bet, hero = false) => ({hero, hasCards: true, bet, stack: 30, unit: 'BB'});
  const amounts = (pot) => ({pot: {value: pot, unit: 'BB'}, toCall: null, hero: {value: 30, unit: 'BB'}, others: []});
  const big = buildSpot(scan, amounts(10.3), [seat(0, true), seat(0)], {});
  assert.strictEqual(big.status, 'partial');
  assert.match(big.reason, /pot is 10\.3 BB but only 0 BB of chips/);
  assert.strictEqual(buildSpot(scan, amounts(10.3), [seat(0, true), seat(0)], {handSet: true}).status, 'ready', 'a hand-set seat lifts the guard');
  assert.strictEqual(buildSpot(scan, amounts(2.4), [seat(0, true), seat(0)], {}).status, 'ready');
  const limpers = [seat(0.5, true), seat(1), seat(1), seat(1), seat(1)];
  assert.strictEqual(buildSpot(scan, amounts(5.5), limpers, {}).status, 'ready', 'three limpers: the chips explain the pot');
  const antes = Array.from({length: 8}, (_, i) => seat(i === 1 ? 0.5 : i === 2 ? 1 : 0, i === 0));
  assert.strictEqual(buildSpot(scan, amounts(3.5), antes, {}).status, 'ready', '8 seats with 0.25 BB antes (blinds chips read) are within the guard margin');
});

test('a win-streak badge ("31") painted over the first hole card\'s pip or corner is recovered from the top-left badge', () => {
  const cases = {'clubgg-QsTd-preflop.png': 'Qs Td', 'clubgg-Ah9h-preflop.png': 'Ah 9h', 'table-qd6c-3c5sAs3s.png': 'Qd 6c'};
  for (const [file, expected] of Object.entries(cases)) {
    for (const [from, to] of [[0.8, 1.15], [0.55, 0.95], [0.35, 0.75]]) {
      const img = load(file), w = img.width, {box} = Scanner.scan(img).hole[file === 'table-qd6c-3c5sAs3s.png' ? 1 : 0];
      for (let y = Math.round(box.y + from * box.w); y < Math.round(box.y + to * box.w); y++) {
        for (let x = Math.round(box.x - 0.2 * box.w); x < Math.round(box.x + 0.5 * box.w); x++) { const i = (y * w + x) * 4; img.data[i] = 235; img.data[i + 1] = 120; img.data[i + 2] = 20; }
      }
      const scan = Scanner.scan(img);
      const {hole} = Hud.mergeHole(scan.hole, Hud.readHandBadge(img), scan.board.filter((c) => c.rank && c.suit));
      assert.strictEqual(hole.map((c) => `${c.rank}${c.suit}`).join(' '), expected, `${file} cover ${from}-${to}`);
    }
  }
});

test('a hole-card suit hidden by the avatar badge is filled in from the dim top-left badge', () => {
  const img = require('../src/png.js').decodePngBuffer(require('fs').readFileSync(require('path').join(__dirname, 'fixtures', 'mirror-clubgg-JhJc-covered-pip.png')));
  const Hud = require('../src/hud.js');
  const {hole} = Hud.mergeHole(require('../src/scanner.js').scan(img).hole, Hud.readHandBadge(img), []);
  require('assert').deepStrictEqual(hole.map((c) => c.rank + c.suit), ['Jh', 'Jc']);
});
