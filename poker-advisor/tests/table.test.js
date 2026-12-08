const test = require('node:test');
const assert = require('node:assert');
const T = require('../src/table.js');

const seat = (over) => ({hero: false, hasCards: true, bet: null, ...over});
const hero = (bet = null) => seat({hero: true, bet});

test('defaults: no card backs is a fold, cards and no chips is still in', () => {
  const acts = T.defaultActions([hero(), seat({hasCards: false}), seat({})]);
  assert.deepStrictEqual(acts, [null, {action: 'fold', amount: 0}, {action: 'in', amount: 0}]);
});

test('defaults: the single largest bet is a raise, matching or smaller bets are calls', () => {
  assert.deepStrictEqual(T.defaultActions([hero(), seat({bet: 2})]), [null, {action: 'raise', amount: 2}], 'heads-up bet into hero');
  const acts = T.defaultActions([hero(), seat({bet: 6}), seat({bet: 6}), seat({bet: 2})]);
  assert.deepStrictEqual(acts.slice(1).map((a) => a.action), ['call', 'call', 'call'], 'two at the top: nobody single-handedly raised');
  const raised = T.defaultActions([hero(), seat({bet: 6}), seat({bet: 2})]);
  assert.deepStrictEqual(raised.slice(1).map((a) => a.action), ['raise', 'call']);
});

test('postflop inputs: opponents still in, and the bet to call is the largest bet minus the hero\'s', () => {
  const seats = [hero(2), seat({}), seat({}), seat({})];
  const actions = [null, {action: 'fold', amount: 0}, {action: 'raise', amount: 8}, {action: 'call', amount: 8}];
  assert.deepStrictEqual(T.deriveInputs(seats, actions, {postflop: true, heroBet: 2}), {opps: 2, toCall: 6});
  assert.deepStrictEqual(T.deriveInputs(seats, [null, {action: 'in', amount: 0}, {action: 'in', amount: 0}, {action: 'fold', amount: 0}], {postflop: true}), {opps: 2, toCall: 0});
});

test('preflop inputs: limpers, a raise with callers, a re-raise', () => {
  const seats = [hero(), seat({}), seat({}), seat({})];
  const act = (...a) => [null, ...a.map(([action, amount = 0]) => ({action, amount}))];
  assert.deepStrictEqual(T.deriveInputs(seats, act(['fold'], ['fold'], ['fold']), {postflop: false}), null, 'everyone folded');
  assert.deepStrictEqual(T.deriveInputs(seats, act(['call', 1], ['call', 1], ['fold']), {postflop: false}), {opps: 2, facing: 'limp', limpers: 2});
  assert.deepStrictEqual(T.deriveInputs(seats, act(['raise', 3], ['call', 3], ['fold']), {postflop: false}), {opps: 2, facing: 'raise', raiseTo: 3, callers: 1});
  assert.deepStrictEqual(T.deriveInputs(seats, act(['raise', 3], ['raise', 9], ['fold']), {postflop: false}), {opps: 2, facing: 'threebet', raiseTo: 9, callers: 0});
  assert.deepStrictEqual(T.deriveInputs(seats, act(['in'], ['in'], ['in']), {postflop: false}), {opps: 3, facing: 'none', limpers: 0});
});

test('preflop, a chip of one big blind or less is a blind, not a raise', () => {
  const acts = T.defaultActions([hero(), seat({bet: 1}), seat({bet: 0.5})], {postflop: false});
  assert.deepStrictEqual(acts.slice(1).map((a) => a.action), ['in', 'in']);
  assert.strictEqual(T.defaultActions([hero(), seat({bet: 1})], {postflop: true})[1].action, 'raise', 'a 1 BB bet after the flop is a bet');
  assert.strictEqual(T.defaultActions([hero(), seat({bet: 3}), seat({bet: 1})], {postflop: false})[1].action, 'raise');
});

test('a fold is never guessed with chips in front or when the card backs are unclear', () => {
  const acts = T.defaultActions([hero(), seat({hasCards: false, bet: 2}), seat({hasCards: false, backsUnclear: true}), seat({hasCards: false})]);
  assert.deepStrictEqual(acts.slice(1).map((a) => a.action), ['raise', 'in', 'fold']);
});

test('bet sizes: preflop opens, 3x and pot raise; postflop fractions and all-in; capped and legal', () => {
  const val = (list) => list.map((s) => [s.label, s.value]);
  assert.deepStrictEqual(val(T.betSizes({postflop: false, pot: 1.5, bet: 1, stack: 100})), [['2 BB', 2], ['2.5 BB', 2.5], ['3 BB', 3], ['4 BB', 4], ['pot', 3.5]], 'a pot-sized open is 3.5 BB');
  assert.deepStrictEqual(val(T.betSizes({postflop: false, pot: 4.5, bet: 3, stack: 100})), [['3x', 9], ['pot', 10.5]], 'over a 3 BB open only legal raises remain');
  assert.deepStrictEqual(val(T.betSizes({postflop: true, pot: 10, bet: 0, stack: 100})), [['⅓ pot', 3.5], ['½ pot', 5], ['⅔ pot', 6.5], ['pot', 10], ['all-in', 100]]);
  assert.deepStrictEqual(val(T.betSizes({postflop: true, pot: 150, bet: 50, stack: 1000})).slice(-3), [['⅔ pot', 183.5], ['pot', 250], ['all-in', 1000]], 'facing a 50 bet into 100: pot raise is 250');
  assert.deepStrictEqual(val(T.betSizes({postflop: true, pot: 10, bet: 0, stack: 6})).map((s) => s[1]), [3.5, 5, 6], 'sizes above the stack are dropped, all-in is the stack');
  assert.ok(T.betSizes({postflop: true, pot: 10, stack: null}).every((s) => s.label !== 'all-in'), 'no all-in without a known stack');
  assert.ok(T.betSizes({postflop: true, pot: 4, bet: 2, stack: 100}).every((s) => s.label === 'all-in' || s.value >= 4), 'below a min raise is dropped');
});

test('sizing context: a seat never raises over its own screenshot bet', () => {
  const seats = [{hero: true, bet: null}, {bet: 2}];
  assert.deepStrictEqual(T.sizingContext({postflop: true, seats, index: 1, pot: 4, potIncl: true}), {bet: 0, pot: 2});
  assert.deepStrictEqual(T.sizingContext({postflop: true, seats, index: 1, pot: 2, potIncl: false}), {bet: 0, pot: 2});
  assert.deepStrictEqual(T.sizingContext({postflop: false, seats, index: 1, pot: 99, potIncl: true}), {bet: 1, pot: 1.5}, 'preflop ignores the pot box');
  const three = [{hero: true, bet: 3}, {bet: 0}, {bet: 1}];
  assert.deepStrictEqual(T.sizingContext({postflop: false, seats: three, index: 1, pot: 0, potIncl: true}), {bet: 3, pot: 4.5});
});
