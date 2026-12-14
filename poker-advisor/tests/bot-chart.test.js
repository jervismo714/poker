const test = require('node:test');
const assert = require('node:assert');
const {parseChart, handClass, heroSpot, botFor} = require('../tools/session-review/bot-chart.js');

const chart = parseChart(JSON.stringify({v: 1, players: 6, label: '6人-R1-v1', order: [3, 4, 5, 0, 1, 2], spots: {
  'first|5': {actions: ['f', 'c', 's', 'l'], names: ['fold', 'call 1bb', 'raise to 3bb', 'raise to 4.75bb'],
    hands: {AKo: {p: [0, 0, 1, 0], src: 'learned'}, '72o': {p: [1, 0, 0, 0], src: 'base'}}},
  'open|5|s|2': {actions: ['f', 'c', 's', 'l'], names: ['fold', 'call 3bb', 'raise to 6.75bb', 'raise to 14.25bb'],
    hands: {T9s: {p: [0, 0.7, 0.3, 0], src: 'learned'}}},
}}));

// A 5-handed table in preflop order: order 0 is first to act (CO-like), then BTN, SB, BB.
function table(heroOrder) {
  const posts = [0, 0, 0, 0.5, 1];
  return [0, 1, 2, 3, 4].map((order) => ({k: order === heroOrder ? 'hero' : `${order},1`, order, post: posts[order]}));
}
const hand = (card, folded = null) => ({opp: [1, 2, 3, 4], hole: {card}, folded, unit: 'BB'});

test('hand classes', () => {
  assert.deepStrictEqual(['AsKd', 'KdAs', 'Th9h', '7c7d', '2c7d'].map(handClass), ['AKo', 'AKo', 'T9s', '77', '72o']);
  assert.strictEqual(parseChart('{"v":2}'), null);
});

test('first in maps by the players left behind, and a fold against a raise in the chart differs', () => {
  // 5-handed: order 1 has 3 players behind, the 6-max cutoff (seat 5)
  const seats = table(1);
  const fold = [[{p: seats[0], fold: true}], [{p: seats[1], fold: true}]];
  const raise = [[{p: seats[0], fold: true}], [{p: seats[1], to: 3}]];
  assert.deepStrictEqual(botFor(chart, hand('AhKd'), seats, fold),
    {spot: 'first in from CO', did: 'fold', advice: 'raise to 3bb', learned: true, differs: true});
  assert.strictEqual(botFor(chart, hand('AhKd'), seats, raise).differs, false);
  assert.strictEqual(botFor(chart, hand('7h2d'), seats, fold).differs, false);
  // the hero's fold never seen: a later player's action shows the turn passed
  assert.strictEqual(botFor(chart, hand('AhKd', 0), seats, [[{p: seats[0], fold: true}], [{p: seats[2], to: 3}]]).did, 'fold');
});

test('facing one open, a mixed answer counts both choices; limps and re-raises are left out', () => {
  const seats = table(4); // the big blind
  const open = [[{p: seats[0], fold: true}], [{p: seats[1], to: 2.5}], [{p: seats[2], fold: true}, {p: seats[3], fold: true}], [{p: seats[4], to: 2.5}]];
  const r = botFor(chart, hand('Th9h'), seats, open);
  assert.deepStrictEqual([r.spot, r.did, r.advice, r.differs], ['BB facing a 2.5bb open from CO', 'call', 'call 3bb 70%, raise to 6.75bb 30%', false]);
  const limp = [[{p: seats[0], to: 1}], [{p: seats[4], fold: true}]];
  assert.strictEqual(heroSpot(seats, limp, false), null);
  const reraise = [[{p: seats[1], to: 3}], [{p: seats[2], to: 9}], [{p: seats[4], fold: true}]];
  assert.strictEqual(heroSpot(seats, reraise, false), null);
  assert.strictEqual(botFor(chart, {...hand('Th9h'), unit: 'chips'}, seats, open), null); // amounts not in big blinds
  assert.strictEqual(botFor(chart, hand('Th9h'), [...seats, {k: 'x', order: 5, post: 0}, {k: 'y', order: 6, post: 0}, {k: 'z', order: 7, post: 0}], open), null); // 8 players
});
