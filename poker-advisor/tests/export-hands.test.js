const test = require('node:test');
const assert = require('node:assert');
const {guessOrders, actualOf} = require('../tools/session-review/export-hands.js');

// Seats as review.js builds them: bets per street as [to, frame], gone as [street, frame].
const seat = (k, bets, gone = null) => ({k, bets: [bets, [], [], []], gone});

test('seats the review could not place get an order from the blinds and who acted first', () => {
  const seats = [seat('hero', [[2.5, 9]]), seat('1,1', [[0.5, 1]], [0, 12]), seat('2,2', [[1, 1]], [0, 13]), seat('3,3', [], [0, 4])];
  const h = {position: null};
  // 4 players: order 0 CO, 1 BTN, 2 SB, 3 BB; the folder at frame 4 acted before the hero at frame 9
  assert.deepStrictEqual(guessOrders(h, seats), [1, 2, 3, 0]);
  // the hero's position read off the button wins over the order of acting
  assert.deepStrictEqual(guessOrders({position: {name: 'CO', fromButton: true}}, seats), [0, 2, 3, 1]);
  assert.strictEqual(guessOrders(h, [seat('hero', []), seat('1,1', [])]), null);
});

test('the result: exact or a fold from the review, else the next stack, a bust and rebuy counting the stack', () => {
  const h = {startStack: 40, lastStack: 0, allIn: 1, session: 's', t1: 1000, folded: null, pot: 90};
  const next = {startStack: 100, session: 's', t0: 2000};
  assert.deepStrictEqual(actualOf(h, {net: 2, method: 'exact'}, next), {net: 2, how: 'exact'});
  assert.deepStrictEqual(actualOf(h, {net: null, method: null}, next), {net: -40, how: 'next-stack'});
  assert.deepStrictEqual(actualOf({...h, allIn: null, lastStack: 30}, {net: null, method: null}, {...next, startStack: 55}), {net: 15, how: 'next-stack'});
  assert.deepStrictEqual(actualOf(h, {net: 5, method: 'needs-check'}, {...next, t0: 10 * 60 * 1000}), {net: null, how: null});
});
