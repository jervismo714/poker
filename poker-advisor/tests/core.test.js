'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const C = require('../src/core.js');

const ev = (s) => C.evaluate(C.parseCards(s));
const rank = (s) => C.categoryOf(ev(s));

test('hand categories', () => {
  assert.equal(rank('As Ks Qs Js Ts 2d 3d'), 8);
  assert.equal(rank('9c 9d 9h 9s 2d 3d 4c'), 7);
  assert.equal(rank('9c 9d 9h 2s 2d 3d 4c'), 6);
  assert.equal(rank('2c 9c Kc 5c 7c Ad 3d'), 5);
  assert.equal(rank('Ac 2d 3h 4s 5d 9d Kc'), 4);
  assert.equal(rank('9c 9d 9h 2s 4d Kd Qc'), 3);
  assert.equal(rank('9c 9d 4h 4s Ad Kd 2c'), 2);
  assert.equal(rank('9c 9d 4h 5s Ad Kd 2c'), 1);
  assert.equal(rank('9c Jd 4h 5s Ad Kd 2c'), 0);
});

test('ordering and tie-breaks', () => {
  assert.ok(ev('Ac 2d 3h 4s 5d 9d Kc') < ev('2c 3d 4h 5s 6d 9d Kc')); // wheel < six-high
  assert.ok(ev('Ac Ad Kh 7s 3d 2d 9c') > ev('Ac Ad Qh 7s 3d 2d 9c')); // kicker
  assert.ok(ev('9c 9d 9h 2s 2d 3d 4c') > ev('8c 8d 8h As Ad 3d 4c')); // trips rank first
  assert.equal(ev('Ac Kd Qh Js 9d 3d 2c'), ev('Ac Kd Qh Js 9s 3h 2d')); // equal hands tie
  assert.ok(rank('9c 9d 9h 2s 2d 2h 4c') === 6); // two trips are a full house
});

test('class table covers every starting hand', () => {
  assert.equal(C.CLASSES.length, 169);
  assert.equal(C.CLASSES.reduce((n, c) => n + c.combos.length, 0), 1326);
  assert.equal(C.CLASSES[0].label, 'AA');
  assert.ok(C.classOf(C.parseCards('7h 2c')).pct > 80);
});

test('equity matches known matchups', () => {
  const rng = C.mulberry32(1);
  const dead = (cards) => C.deadMask(cards);
  const run = (hole, villain) => {
    const h = C.parseCards(hole), v = C.parseCards(villain);
    const r = { a: [v[0]], b: [v[1]], cum: [1], total: 1 };
    return C.equity({ hole: h, board: [], ranges: [r], iterations: 20000, rng }).equity;
  };
  assert.ok(Math.abs(run('As Ah', 'Ks Kh') - 0.82) < 0.02);
  assert.ok(Math.abs(run('Ac Kc', 'Qd Qh') - 0.46) < 0.02);
  const random = C.buildRange(100, dead(C.parseCards('As Ah')));
  const vsRandom = C.equity({ hole: C.parseCards('As Ah'), board: [], ranges: [random], iterations: 20000, rng }).equity;
  assert.ok(Math.abs(vsRandom - 0.85) < 0.02);
});

test('position names', () => {
  assert.deepEqual(C.positionNames(9), ['UTG', 'UTG+1', 'UTG+2', 'LJ', 'HJ', 'CO', 'BTN', 'SB', 'BB']);
  assert.equal(new Set(C.positionNames(10)).size, 10);
  assert.deepEqual(C.positionNames(6), ['UTG', 'HJ', 'CO', 'BTN', 'SB', 'BB']);
  assert.deepEqual(C.positionNames(3), ['BTN', 'SB', 'BB']);
});

const pre = (o) => C.preflopAdvice({ players: 9, posIndex: 0, bb: 100, stack: 10000, facing: 'none', ...o });

test('preflop opens widen with position', () => {
  assert.equal(pre({ hole: C.parseCards('As Ah') }).action, 'RAISE');
  assert.equal(pre({ hole: C.parseCards('7h 2c') }).action, 'FOLD');
  const h = C.parseCards('Th 8h');
  assert.equal(pre({ hole: h, posIndex: 0 }).action, 'FOLD');
  assert.equal(pre({ hole: h, posIndex: 5 }).action, 'RAISE'); // button
});

test('preflop facing action', () => {
  const base = { players: 9, posIndex: 4, bb: 100, stack: 10000 };
  const aa = C.parseCards('As Ah'), junk = C.parseCards('7h 2c');
  assert.equal(C.preflopAdvice({ ...base, hole: aa, facing: 'raise', raiseTo: 300 }).action, 'RAISE');
  assert.equal(C.preflopAdvice({ ...base, hole: junk, facing: 'raise', raiseTo: 300 }).action, 'FOLD');
  assert.equal(C.preflopAdvice({ ...base, hole: C.parseCards('9d 9h'), facing: 'raise', raiseTo: 300 }).action, 'CALL');
  assert.equal(C.preflopAdvice({ ...base, hole: junk, facing: 'threebet', raiseTo: 900 }).action, 'FOLD');
  assert.notEqual(C.preflopAdvice({ ...base, hole: aa, facing: 'threebet', raiseTo: 900 }).action, 'FOLD');
});

test('short stacks shove or fold', () => {
  const a = pre({ hole: C.parseCards('Ad Qh'), stack: 900, posIndex: 5 });
  assert.equal(a.action, 'ALL-IN');
  assert.equal(pre({ hole: C.parseCards('7h 2c'), stack: 900, posIndex: 5 }).action, 'FOLD');
});

const post = (o) => C.postflopAdvice({ opponents: 2, pot: 600, toCall: 0, stack: 8000, rng: C.mulberry32(7), iterations: 4000, ...o });

test('postflop value, air and pot odds', () => {
  const set = post({ hole: C.parseCards('Kh Kd'), board: C.parseCards('Ks 7c 2d') });
  assert.equal(set.action, 'BET');
  assert.ok(set.equity > 0.8);
  const air = post({ hole: C.parseCards('Ah 5d'), board: C.parseCards('Ks 7c 2d Jh'), toCall: 600, pot: 1200 });
  assert.equal(air.action, 'FOLD');
  const nuts = post({ hole: C.parseCards('Kh Kd'), board: C.parseCards('Ks 7c 2d'), toCall: 300, pot: 900 });
  assert.ok(['RAISE', 'ALL-IN'].includes(nuts.action));
});

test('hand descriptions', () => {
  const d = (h, b) => C.describeHand(C.parseCards(h), C.parseCards(b));
  assert.equal(d('Ah Kd', 'As 7c 2d'), 'Top pair');
  assert.equal(d('Qh Qd', '9s 7c 2d'), 'Overpair');
  assert.equal(d('7h Kd', 'As 7c 2d'), 'Middle pair');
  assert.match(d('Ah 5h', 'Kh 7h 2d'), /flush draw/);
});
