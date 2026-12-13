const test = require('node:test');
const assert = require('node:assert');
const {rangeView, gridOf} = require('../tools/mirror-advisor/lib/range-view.js');
const C = require('../src/core.js');

test('range view says "default assumption" when nothing was counted or read, and never invents a basis', () => {
  const v = rangeView({n: 1, stats: null, badge: null, label: 'Player 1'}, 'normal');
  assert.strictEqual(v.source, 'default');
  assert.strictEqual(v.pct, C.PROFILES.normal.postflopRaised);
  assert.match(v.basis, /^default assumption \(normal table\)/);
  const few = rangeView({n: 2, stats: {reliable: false, hands: 7}, badge: null, label: 'Player 2'}, 'tight');
  assert.match(few.basis, /default assumption \(tight table\); 7 of 20 hands counted/);
});

test('range view uses the table badge, then counted stats, and labels wide / average / tight', () => {
  const badge = rangeView({n: 1, stats: null, badge: 45, label: 'P'}, 'normal');
  assert.strictEqual(badge.source, 'badge');
  assert.strictEqual(badge.label, 'wide');
  const counted = rangeView({n: 1, stats: {reliable: true, hands: 60, vpip: 12, pfr: 9, raw: {vpip: 7, pfr: 5, threeBet: 1, threeBetOpp: 8, aggr: 10, calls: 10}}, badge: null, label: 'P'}, 'normal');
  assert.strictEqual(counted.source, 'counted');
  assert.match(counted.basis, /counted: 60 hands, VPIP 12%, PFR 9%/);
  assert.ok(counted.pct < C.PROFILES.normal.postflopRaised + 1);
});

test('range grid has 169 cells, pairs on the diagonal, and grows with the percentage', () => {
  const tight = gridOf(5), wide = gridOf(50);
  assert.strictEqual(tight.length, 169);
  assert.strictEqual(tight[0], '1'); // AA
  assert.strictEqual(tight[168], '0'); // 22 is not in the top 5%
  assert.ok([...wide].filter((c) => c === '1').length > [...tight].filter((c) => c === '1').length);
});
