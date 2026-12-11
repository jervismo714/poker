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

test('a jam or huge raise, or a raise after the hero already limped, is not mapped to a small size', () => {
  for (const extra of [{raiseTo: 100}, {raiseTo: 20}, {raiseTo: 2.5, heroBet: 1}]) {
    const v = botView(bot, preflop({posIndex: 1, facing: 'raise', callers: 0, ...extra}));
    assert.equal(v.status, 'info', JSON.stringify(extra));
  }
});

test('no bot loaded gives no panel', () => assert.equal(botView(null, preflop({posIndex: 0, facing: 'none'})), null));

test('hybrid: at a 9-handed table, folded to the button or the small blind gets the same pick as the 3-handed game', () => {
  for (const [posIndex, name] of [[6, 'BTN'], [7, 'SB']]) {
    const nine = botView(bot, preflop({players: 9, posIndex, facing: 'none'}));
    const three = botView(bot, preflop({players: 3, posIndex: posIndex - 6, facing: 'none'}));
    assert.equal(nine.status, 'pick');
    assert.equal(nine.seat, name);
    assert.equal(nine.strippedFolds, true);
    assert.deepEqual(nine.options, three.options);
  }
});

test('hybrid: earlier seats, the big blind, or an entry the page cannot place go to the rules', () => {
  for (const spot of [{posIndex: 5, facing: 'none'}, {posIndex: 8, facing: 'none'}, {posIndex: 6, facing: 'raise', raiseTo: 2.5, callers: 0}, {posIndex: 7, facing: 'limp', limpers: 1}, {posIndex: 7, facing: 'raise', raiseTo: 2.5, callers: 0}]) {
    assert.equal(botView(bot, preflop({players: 9, ...spot})).status, 'info', JSON.stringify(spot));
  }
});
