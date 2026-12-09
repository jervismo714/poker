const test = require('node:test');
const assert = require('node:assert');
const path = require('path');
const {decodePng} = require('./png.js');
const {ActionTracker} = require('../src/actions.js');
const {Analyzer} = require('../tools/mirror-advisor/lib/analyzer.js');

const seat = (x, o = {}) => ({x, y: 0.5, hero: false, hasCards: true, backsUnclear: false, bet: null, stack: 100, unit: 'BB', ...o});
const hero = (o = {}) => seat(0.2, {y: 0.85, hero: true, ...o});
const frame = (seats, labels = []) => Object.assign(seats, {labels, size: {width: 1000, height: 2000}});
const summary = (out) => out.actions.map((a) => a && `${a.action}${a.amount ? ' ' + a.amount : ''} ${a.certainty}`);

test('two seats arriving at the top bet together are both callers; a seat with no backs is a guessed fold', () => {
  const t = new ActionTracker();
  const out = t.observe({boardCount: 3, seats: frame([hero(), seat(0.4, {bet: 6}), seat(0.6, {bet: 6}), seat(0.8, {hasCards: false})])});
  assert.deepStrictEqual(summary(out), [null, 'call 6 read', 'call 6 read', 'fold guess']);
});

test('who raised is remembered: the first seat to reach the top bet is the bettor even when another matches it', () => {
  const t = new ActionTracker();
  t.observe({boardCount: 3, seats: frame([hero(), seat(0.4, {bet: 4}), seat(0.6)])});
  const out = t.observe({boardCount: 3, seats: frame([hero(), seat(0.4, {bet: 4}), seat(0.6, {bet: 4})])});
  assert.deepStrictEqual(summary(out), [null, 'raise 4 read', 'call 4 read']);
});

test('a raise over a bet makes the raiser the bettor and the first bettor a caller', () => {
  const t = new ActionTracker();
  t.observe({boardCount: 3, seats: frame([hero(), seat(0.4, {bet: 3}), seat(0.6)])});
  const out = t.observe({boardCount: 3, seats: frame([hero(), seat(0.4, {bet: 3}), seat(0.6, {bet: 9})])});
  assert.deepStrictEqual(summary(out).slice(1), ['call 3 read', 'raise 9 read']);
});

test('a fold seen after the player held cards is firm and stays folded when the backs flicker back', () => {
  const t = new ActionTracker();
  t.observe({boardCount: 0, seats: frame([hero(), seat(0.4), seat(0.6)])});
  assert.strictEqual(summary(t.observe({boardCount: 0, seats: frame([hero(), seat(0.4), seat(0.6, {hasCards: false})])}))[2], 'fold read');
  const again = t.observe({boardCount: 0, seats: frame([hero(), seat(0.4), seat(0.6, {hasCards: false, backsUnclear: true})])});
  assert.strictEqual(summary(again)[2], 'fold read');
});

test('a new street clears last street\'s bets, a shorter board starts a new hand', () => {
  const t = new ActionTracker();
  t.observe({boardCount: 3, seats: frame([hero(), seat(0.4, {bet: 5})])});
  assert.deepStrictEqual(summary(t.observe({boardCount: 4, seats: frame([hero(), seat(0.4)])})), [null, 'in read']);
  t.observe({boardCount: 4, seats: frame([hero(), seat(0.4, {hasCards: false})])});
  const next = t.observe({boardCount: 0, seats: frame([hero(), seat(0.4)])});
  assert.deepStrictEqual(summary(next), [null, 'in read'], 'the old fold is forgotten');
});

test('preflop a one big blind chip is a blind, not a raise', () => {
  const out = new ActionTracker().observe({boardCount: 0, seats: frame([hero(), seat(0.4, {bet: 1}), seat(0.6, {bet: 3})])});
  assert.deepStrictEqual(summary(out), [null, 'in read', 'raise 3 read']);
});

test('a seat whose stack vanished next to a big chip label is all-in; without chips and bets it checked; with a bet in front it is unknown', () => {
  const t = new ActionTracker();
  t.observe({boardCount: 3, seats: frame([hero(), seat(0.4, {stack: 60}), seat(0.8)])});
  const after = () => frame([hero(), seat(0.8)], [{value: 60, x: 400, y: 1000}]);
  assert.strictEqual(t.observe({boardCount: 3, seats: after()}).seats.length, 2, 'one missing frame is not yet a lost seat');
  const lost = t.observe({boardCount: 3, seats: after()});
  assert.deepStrictEqual(summary(lost), [null, 'in read', 'allin 60 guess']);
  const t2 = new ActionTracker();
  t2.observe({boardCount: 3, seats: frame([hero(), seat(0.4, {stack: 60}), seat(0.8)])});
  t2.observe({boardCount: 3, seats: frame([hero(), seat(0.8)])});
  const checked = t2.observe({boardCount: 3, seats: frame([hero(), seat(0.8)])});
  assert.deepStrictEqual(summary(checked).slice(2), ['in guess']);
  assert.strictEqual(checked.actions[2].checked, true, 'nothing bet this street and no chips: a check');
  const t3 = new ActionTracker();
  t3.observe({boardCount: 3, seats: frame([hero(), seat(0.4, {stack: 60}), seat(0.8, {bet: 5})])});
  t3.observe({boardCount: 3, seats: frame([hero(), seat(0.8, {bet: 5})])});
  const open = t3.observe({boardCount: 3, seats: frame([hero(), seat(0.8, {bet: 5})])});
  assert.deepStrictEqual(summary(open).slice(2), ['in unknown'], 'someone bet: a vanished seat cannot be told');
});

test('no seat is called lost when the frame has no hero (a bad frame)', () => {
  const t = new ActionTracker();
  t.observe({boardCount: 3, seats: frame([hero(), seat(0.4)])});
  t.observe({boardCount: 3, seats: frame([seat(0.8)])});
  assert.strictEqual(t.observe({boardCount: 3, seats: frame([seat(0.8)])}).seats.length, 1);
});

test('Analyzer on a real mirror frame reports the opponent\'s bet and lets an unreadable seat be set by hand', () => {
  const img = decodePng(path.join(__dirname, 'fixtures', 'mirror-pokerstars-5c2s-Qc7c4sKd.png'));
  const analyzer = new Analyzer({iterations: 300});
  analyzer.analyze(img);
  const state = analyzer.analyze(img);
  assert.strictEqual(state.status, 'ready');
  assert.deepStrictEqual(state.opponents, [{n: 1, action: 'raise', amount: 2, certainty: 'read', checked: false}]);
  assert.throws(() => analyzer.setOpponent(1, 'dance'), /action must be/);
  const set = analyzer.setOpponent(1, 'fold');
  assert.strictEqual(set.opponents[0].action, 'fold');
  assert.strictEqual(set.opponents[0].certainty, 'read');
});

test('a hand that ended preflop with no fold is a new hand when the hero\'s cards change', () => {
  const t = new ActionTracker();
  t.observe({boardCount: 0, handKey: 'AhKd', seats: frame([hero(), seat(0.4, {bet: 3}), seat(0.6)])});
  const hand2 = () => t.observe({boardCount: 0, handKey: '7c2d', seats: frame([hero(), seat(0.4, {bet: 1}), seat(0.6, {bet: 3})])});
  hand2(); // one frame with other cards could be a misread
  const next = hand2();
  assert.deepStrictEqual(summary(next), [null, 'in read', 'raise 3 read']);
  const same = t.observe({boardCount: 0, handKey: null, seats: frame([hero(), seat(0.4, {bet: 1}), seat(0.6, {bet: 3})])});
  assert.strictEqual(summary(same)[2], 'raise 3 read', 'a hole card misread (null key) is not a new hand');
});

test('a hand-set seat stays on the same player when the seat list shifts', () => {
  const analyzer = new Analyzer({iterations: 200});
  const cards = {hole: [{rank: 'A', suit: 'h'}, {rank: 'K', suit: 'd'}], board: []};
  const amounts = {pot: null, toCall: {value: 0.5, unit: 'BB'}, hero: {value: 100, unit: 'BB'}, others: []};
  const read = (seats) => ({cards, amounts, seats, actions: seats.map((s) => (s.hero ? null : {action: 'in', amount: 0, certainty: 'unknown'}))});
  analyzer.advance(read([hero(), seat(0.4), seat(0.8)]));
  analyzer.setOpponent(2, 'fold'); // the seat at x=0.8
  const state = analyzer.advance(read([hero(), seat(0.8), seat(0.4)])) || analyzer.advance(read([hero(), seat(0.8), seat(0.4)]));
  assert.deepStrictEqual(state.opponents.map((o) => o.action), ['fold', 'in']);
});
