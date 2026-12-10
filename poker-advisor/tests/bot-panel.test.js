const test = require('node:test');
const assert = require('node:assert/strict');
const {loadBot} = require('../tools/mirror-advisor/lib/bot.js');
const {botView} = require('../tools/mirror-advisor/lib/bot-panel.js');

const bot = loadBot();
const hole = [12 * 4 + 3, 11 * 4 + 1]; // As Kd
const preflop = (inp) => ({kind: 'preflop', inp: {hole, players: 3, bb: 1, stack: 100, ...inp}});

test('first to act on the button gets a mix that sums to 1 with exactly one highlighted pick', () => {
  const v = botView(bot, preflop({posIndex: 0, facing: 'none'}));
  assert.equal(v.status, 'pick');
  assert.ok(Math.abs(v.options.reduce((a, o) => a + o.prob, 0) - 1) < 0.01);
  assert.equal(v.options.filter((o) => o.pick).length, 1);
  assert.ok(v.iterations > 0);
});

test('small blind facing a 2.5 BB raise maps to a bot raise size and still answers', () => {
  assert.equal(botView(bot, preflop({posIndex: 1, facing: 'raise', raiseTo: 2.5, callers: 0})).status, 'pick');
});

test('says why instead of guessing: postflop, big blind, wrong table size, wrong depth', () => {
  for (const spot of [{kind: 'postflop', inp: {}}, preflop({posIndex: 2, facing: 'none'}), preflop({posIndex: 0, facing: 'none', players: 6}), preflop({posIndex: 0, facing: 'none', stack: 30})]) {
    const v = botView(bot, spot);
    assert.equal(v.status, 'info');
    assert.ok(v.message.length > 10);
  }
});

test('no bot loaded gives no panel', () => assert.equal(botView(null, preflop({posIndex: 0, facing: 'none'})), null));
