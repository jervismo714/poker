const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');
const T = require('../src/trained.js');
const {sample, merge} = require('../tools/ev-prior.js');

const botFile = path.join(__dirname, '..', 'dist', 'blueprint.mwb.gz');

test('every recorded row has one count per legal action and sums to the decisions made', () => {
  const {nodes, decisions} = sample({botFile, hands: 6, seed: 7, epsilon: 0.5, iterations: 60});
  let counted = 0;
  for (const [group, buckets] of Object.entries(nodes)) {
    const [seat, history] = group.split(':');
    const cfgGame = T.replay(require('../tools/mirror-advisor/lib/bot.js').loadBot(botFile).blueprint.header.cfg, history);
    assert.equal(cfgGame.toMove, Number(seat));
    for (const row of Object.values(buckets)) {
      assert.equal(row.length, cfgGame.legalActions().length);
      counted += row.reduce((a, b) => a + b, 0);
    }
  }
  assert.equal(counted, decisions);
});

test('merge adds counts and keeps new infosets', () => {
  const into = {'0:': {5: [1, 0]}};
  merge(into, {'0:': {5: [2, 3], 6: [1, 1]}, '1:s': {0: [4, 0, 0]}});
  assert.deepEqual(into, {'0:': {5: [3, 3], 6: [1, 1]}, '1:s': {0: [4, 0, 0]}});
});
