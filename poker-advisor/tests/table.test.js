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
