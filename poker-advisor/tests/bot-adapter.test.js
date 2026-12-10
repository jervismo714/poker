const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');
const core = require('../src/core.js');
const T = require('../src/trained.js');
const A = require('../src/bot-adapter.js');
const {buildSpot, advise, summarize} = require('../tools/mirror-advisor/lib/advice.js');

const blueprint = T.parseBlueprint(zlib.gunzipSync(fs.readFileSync(path.join(__dirname, 'fixtures', 'trained-small.mwb.gz'))));
const abstraction = T.makeAbstraction(blueprint.header, core.evaluate);
const cfg = blueprint.header.cfg;
const bot = {blueprint, abstraction};
const hand = (s) => s.split(' ').map(core.parseCard);

const opp = (pos, action, amount = 0, certainty = 'read') => ({pos, action, amount, certainty});
const table = (posIndex, opps, extra = {}) => ({players: 3, posIndex, fromButton: true, heroBet: [0, 0.5, 1][posIndex], stacks: [100, 100, 100], opps, ...extra});
const line = (posIndex, opps, extra) => A.preflopLine(cfg, table(posIndex, opps, extra));

test('hero on the button acts first: empty line', () => {
  const r = line(0, [opp(1, 'in'), opp(2, 'in')]);
  assert.equal(r.ok, true);
  assert.equal(r.line, '');
});

test('small blind and big blind lines from what the table shows', () => {
  assert.equal(line(1, [opp(0, 'fold'), opp(2, 'in')]).line, 'f');
  assert.equal(line(1, [opp(0, 'in'), opp(2, 'in')]).line, 'c'); // a limp: 1bb chips read as blinds
  assert.equal(line(2, [opp(0, 'fold'), opp(1, 'in')]).line, 'fc');
  assert.equal(line(2, [opp(0, 'in'), opp(1, 'in')]).line, 'cc');
  assert.equal(line(2, [opp(0, 'fold'), opp(1, 'raise', 2.5)]).line, 'fs');
  assert.equal(line(2, [opp(0, 'raise', 2.5), opp(1, 'fold')]).line, 'sf');
  assert.equal(line(2, [opp(0, 'raise', 4.5), opp(1, 'call', 4.5)]).line, 'lc');
});

test('limp then small-blind raise reaches the big blind before the button acts again', () => {
  assert.equal(line(2, [opp(0, 'in'), opp(1, 'raise', 2.5)]).line, 'cs');
});

test('an observed raise maps to the nearest bot size and says so', () => {
  const r = line(2, [opp(0, 'raise', 2.5), opp(1, 'fold')]);
  assert.deepEqual(r.mapped, [{pos: 0, observed: 2.5, label: 's', to: 2.25}]);
});

test('a raise far from every bot size is off-tree', () => {
  const r = line(2, [opp(0, 'raise', 9), opp(1, 'fold')]);
  assert.equal(r.ok, false);
  assert.match(r.reason, /not close to the bot's sizes/);
});

test('lines the table cannot pin down are refused, never guessed', () => {
  const cases = {
    'a guessed fold': line(1, [opp(0, 'fold', 0, 'guess'), opp(2, 'in')]),
    'raise then re-raise (3-bet, button unread)': line(2, [opp(0, 'call', 2.5), opp(1, 'raise', 9)]),
    'everyone folded': line(2, [opp(0, 'fold'), opp(1, 'fold')]),
    'hero already put chips in': line(0, [opp(1, 'in'), opp(2, 'in')], {heroBet: 2.5}),
    'a seat behind already acted': line(0, [opp(1, 'fold'), opp(2, 'in')]),
    'someone raised but the next seat did not call': line(2, [opp(0, 'raise', 2.5), opp(1, 'in')]),
    'two players only': A.preflopLine(cfg, table(1, [opp(0, 'fold')], {players: 2})),
  };
  for (const [name, r] of Object.entries(cases)) assert.equal(r.ok, false, name);
});

test('stack gate: only about 100bb stacks are in the bot\'s game', () => {
  assert.equal(A.stackReason([100, 90, 120]), null);
  assert.match(A.stackReason([100, 40, 100]), /40bb/);
  assert.match(A.stackReason([100, 300, 100]), /300bb/);
  assert.match(A.stackReason([100, NaN]), /not read/);
});

/** First hand (of all 169 shapes) the sparse fixture blueprint has a row for, at hero's seat 0 with an empty line. */
function covered() {
  for (let a = 0; a < 52; a++) for (let b = a + 1; b < 52; b++) {
    const r = A.adviseLine({blueprint, abstraction, line: '', seat: 0, hole: [a, b], board: [], stacks: [100, 100, 100]});
    if (r.inDomain) return {hole: [a, b], r};
  }
  return null;
}

test('in-domain answer: options sum to 1, pick is the most likely, amounts are in big blinds', () => {
  const found = covered();
  assert.ok(found, 'the fixture has some covered hand');
  const {r} = found;
  assert.ok(Math.abs(r.options.reduce((a, o) => a + o.prob, 0) - 1) < 1e-9);
  assert.equal(r.pick.prob, Math.max(...r.options.map((o) => o.prob)));
  for (const o of r.options.filter((x) => x.label !== 'f' && x.label !== 'c')) assert.ok(o.to > 0 && o.to < 100);
  assert.match(r.headline, new RegExp(r.pick.name));
});

test('off-domain stacks are refused with the reason', () => {
  const {hole} = covered();
  const r = A.adviseLine({blueprint, abstraction, line: '', seat: 0, hole, board: [], stacks: [30, 100, 100]});
  assert.equal(r.inDomain, false);
  assert.match(r.reason, /30bb/);
});

test('mirror: the table is only trusted preflop, with the button read and the bot loaded', () => {
  const {hole} = covered();
  const ok = A.adviseTable({...bot, hole, board: [], table: table(0, [opp(1, 'in'), opp(2, 'in')])});
  assert.equal(ok.inDomain, true);
  assert.match(A.adviseTable({...bot, hole, board: hand('2c 7d 9h'), table: table(0, [opp(1, 'in'), opp(2, 'in')])}).reason, /only asked preflop/);
  assert.match(A.adviseTable({...bot, hole, board: [], table: table(0, [opp(1, 'in'), opp(2, 'in')], {fromButton: false})}).reason, /dealer button/);
  assert.match(A.adviseTable({blueprint: null, abstraction: null, hole, board: [], table: null}).reason, /not loaded/);
});

test('asAdvice keeps the rules result\'s fields and swaps in the bot\'s pick', () => {
  const {hole, r} = covered();
  const rules = core.preflopAdvice({hole, profile: 'normal', players: 3, posIndex: 0, bb: 1, stack: 100, facing: 'none'});
  const res = A.asAdvice(r, rules);
  assert.equal(res.source, 'bot');
  assert.equal(res.headline, r.headline);
  assert.equal(res.handClass, rules.handClass);
  assert.match(res.why[0], /^Trained bot/);
  const evs = core.preflopEVs({hole, profile: 'normal', players: 3, posIndex: 0, bb: 1, stack: 100, facing: 'none', iterations: 300}, res);
  assert.ok(evs.rows.length >= 2);
});

// ---- the mirror's advice: bot primary when in-domain, rules + EV otherwise

const seat = (x, y, extra) => ({x, y, stack: 100, hasCards: true, bet: 0, ...extra});
const mirrorSeats = () => [seat(0.5, 0.85, {hero: true}), seat(0.15, 0.4, {}), seat(0.85, 0.4, {dealer: true})];
const scanOf = (hole) => ({hole: hole.map((c) => ({rank: c[0], suit: c[1]})), board: []});
const amounts = {pot: null, toCall: null, hero: {value: 100, unit: 'BB'}, others: []};
const acts = (a, b) => [null, {action: a, amount: 0, certainty: 'read'}, {action: b, amount: 0, certainty: 'read'}];

test('mirror spot carries the bot table only when the button was read', () => {
  const size = {width: 1000, height: 1800};
  const withBtn = buildSpot(scanOf(['A', 's', 'K', 's'].reduce((a, _, i, s) => (i % 2 ? a : [...a, s[i] + s[i + 1]]), [])), amounts, mirrorSeats(), {}, acts('in', 'in'), size);
  assert.equal(withBtn.status, 'ready');
  assert.ok(withBtn.bot, 'bot table present');
  assert.equal(withBtn.bot.players, 3);
  const noBtn = mirrorSeats(); delete noBtn[2].dealer;
  assert.equal(buildSpot(scanOf(['As', 'Ks']), amounts, noBtn, {}, acts('in', 'in'), size).bot, null);
});

test('mirror advise: bot unavailable => rules + EV, flagged in the summary', () => {
  const spot = buildSpot(scanOf(['As', 'Ks']), amounts, mirrorSeats(), {}, acts('in', 'in'), {width: 1000, height: 1800});
  const s = summarize(spot, advise(spot, {iterations: 300, bot: null}));
  assert.equal(s.source, 'rules');
  assert.equal(s.bot.inDomain, false);
  assert.match(s.bot.reason, /not loaded/);
  assert.ok(s.ev.length >= 2, 'EV rows stay');
});

test('mirror advise: postflop stays on the rules and says why', () => {
  const spot = buildSpot({hole: scanOf(['As', 'Ks']).hole, board: ['2c', '7d', '9h'].map((c) => ({rank: c[0], suit: c[1]}))},
    {pot: {value: 6, unit: 'BB'}, toCall: {value: 0, unit: 'BB'}, hero: {value: 97, unit: 'BB'}, others: []}, mirrorSeats(), {}, acts('in', 'in'), {width: 1000, height: 1800});
  const s = summarize(spot, advise(spot, {iterations: 300, bot}));
  assert.equal(s.source, 'rules');
  assert.match(s.bot.reason, /before the flop/);
});
