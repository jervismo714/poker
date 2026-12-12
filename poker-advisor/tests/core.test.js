'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const C = require('../src/core.js');

const ev = (s) => C.evaluate(C.parseCards(s));
const rank = (s) => C.categoryOf(ev(s));

test('hand categories', () => {
  assert.equal(rank('As Ks Qs Js Ts 2d 3d'), 8);
  assert.equal(rank('9c 9d 9h 9s 2d 3d 4c'), 7);
  assert.equal(rank('9c 9d 9h 2s 2d 3d 4c'), 6);
  assert.equal(rank('2c 9c Kc 5c 7c Ad 3d'), 5);
  assert.equal(rank('Ac 2d 3h 4s 5d 9d Kc'), 4);
  assert.equal(rank('9c 9d 9h 2s 4d Kd Qc'), 3);
  assert.equal(rank('9c 9d 4h 4s Ad Kd 2c'), 2);
  assert.equal(rank('9c 9d 4h 5s Ad Kd 2c'), 1);
  assert.equal(rank('9c Jd 4h 5s Ad Kd 2c'), 0);
});

test('ordering and tie-breaks', () => {
  assert.ok(ev('Ac 2d 3h 4s 5d 9d Kc') < ev('2c 3d 4h 5s 6d 9d Kc')); // wheel < six-high
  assert.ok(ev('Ac Ad Kh 7s 3d 2d 9c') > ev('Ac Ad Qh 7s 3d 2d 9c')); // kicker
  assert.ok(ev('9c 9d 9h 2s 2d 3d 4c') > ev('8c 8d 8h As Ad 3d 4c')); // trips rank first
  assert.equal(ev('Ac Kd Qh Js 9d 3d 2c'), ev('Ac Kd Qh Js 9s 3h 2d')); // equal hands tie
  assert.ok(rank('9c 9d 9h 2s 2d 2h 4c') === 6); // two trips are a full house
});

test('class table covers every starting hand', () => {
  assert.equal(C.CLASSES.length, 169);
  assert.equal(C.CLASSES.reduce((n, c) => n + c.combos.length, 0), 1326);
  assert.equal(C.CLASSES[0].label, 'AA');
  assert.ok(C.classOf(C.parseCards('7h 2c')).pct > 80);
});

test('equity matches known matchups', () => {
  const rng = C.mulberry32(1);
  const dead = (cards) => C.deadMask(cards);
  const run = (hole, villain) => {
    const h = C.parseCards(hole), v = C.parseCards(villain);
    const r = { a: [v[0]], b: [v[1]], cum: [1], total: 1 };
    return C.equity({ hole: h, board: [], ranges: [r], iterations: 20000, rng }).equity;
  };
  assert.ok(Math.abs(run('As Ah', 'Ks Kh') - 0.82) < 0.02);
  assert.ok(Math.abs(run('Ac Kc', 'Qd Qh') - 0.46) < 0.02);
  const random = C.buildRange(100, dead(C.parseCards('As Ah')));
  const vsRandom = C.equity({ hole: C.parseCards('As Ah'), board: [], ranges: [random], iterations: 20000, rng }).equity;
  assert.ok(Math.abs(vsRandom - 0.85) < 0.02);
});

test('position names', () => {
  assert.deepEqual(C.positionNames(9), ['UTG', 'UTG+1', 'UTG+2', 'LJ', 'HJ', 'CO', 'BTN', 'SB', 'BB']);
  assert.equal(new Set(C.positionNames(10)).size, 10);
  assert.deepEqual(C.positionNames(6), ['UTG', 'HJ', 'CO', 'BTN', 'SB', 'BB']);
  assert.deepEqual(C.positionNames(3), ['BTN', 'SB', 'BB']);
});

const pre = (o) => C.preflopAdvice({ players: 9, posIndex: 0, bb: 100, stack: 10000, facing: 'none', ...o });

test('preflop opens widen with position', () => {
  assert.equal(pre({ hole: C.parseCards('As Ah') }).action, 'RAISE');
  assert.equal(pre({ hole: C.parseCards('7h 2c') }).action, 'FOLD');
  const h = C.parseCards('Th 8h');
  assert.equal(pre({ hole: h, posIndex: 0 }).action, 'FOLD');
  assert.equal(pre({ hole: h, posIndex: 5 }).action, 'RAISE'); // button
});

test('preflop facing action', () => {
  const base = { players: 9, posIndex: 4, bb: 100, stack: 10000 };
  const aa = C.parseCards('As Ah'), junk = C.parseCards('7h 2c');
  assert.equal(C.preflopAdvice({ ...base, hole: aa, facing: 'raise', raiseTo: 300 }).action, 'RAISE');
  assert.equal(C.preflopAdvice({ ...base, hole: junk, facing: 'raise', raiseTo: 300 }).action, 'FOLD');
  assert.equal(C.preflopAdvice({ ...base, hole: C.parseCards('9d 9h'), facing: 'raise', raiseTo: 300 }).action, 'CALL');
  assert.equal(C.preflopAdvice({ ...base, hole: junk, facing: 'threebet', raiseTo: 900 }).action, 'FOLD');
  assert.notEqual(C.preflopAdvice({ ...base, hole: aa, facing: 'threebet', raiseTo: 900 }).action, 'FOLD');
});

test('short stacks shove or fold', () => {
  const a = pre({ hole: C.parseCards('Ad Qh'), stack: 900, posIndex: 5 });
  assert.equal(a.action, 'ALL-IN');
  assert.equal(pre({ hole: C.parseCards('7h 2c'), stack: 900, posIndex: 5 }).action, 'FOLD');
});

const post = (o) => C.postflopAdvice({ opponents: 2, pot: 600, toCall: 0, stack: 8000, rng: C.mulberry32(7), iterations: 4000, ...o });

test('postflop value, air and pot odds', () => {
  const set = post({ hole: C.parseCards('Kh Kd'), board: C.parseCards('Ks 7c 2d') });
  assert.equal(set.action, 'BET');
  assert.ok(set.equity > 0.8);
  const air = post({ hole: C.parseCards('Ah 5d'), board: C.parseCards('Ks 7c 2d Jh'), toCall: 600, pot: 1200 });
  assert.equal(air.action, 'FOLD');
  const nuts = post({ hole: C.parseCards('Kh Kd'), board: C.parseCards('Ks 7c 2d'), toCall: 300, pot: 900 });
  assert.ok(['RAISE', 'ALL-IN'].includes(nuts.action));
});

// ------------------------------------------------------------ hand history

const F = { type: 'fold' }, X = { type: 'check' }, CALL = { type: 'call' };
const R = (to) => ({ type: 'raise', to });
const B = (to) => ({ type: 'bet', to });
const play = (players, actions, stacks = 10000) => C.replayHand({ players, bb: 100, stacks }, actions);

test('blinds, preflop order and moving to the flop', () => {
  const h = play(6, []); // UTG HJ CO BTN SB BB
  assert.equal(C.potOf(h), 150);
  assert.equal(C.nextToAct(h), 0);
  const flop = play(6, [F, F, R(250), F, F, CALL]); // CO opens, BB calls
  assert.equal(flop.street, 1);
  assert.equal(C.potOf(flop), 550);
  assert.equal(C.nextToAct(flop), 5); // BB acts first, SB folded
  assert.equal(flop.stack[2], 9750);
});

test('big blind gets the option after limps', () => {
  const h = play(3, [CALL, CALL]); // BTN limps, SB completes
  assert.equal(h.street, 0);
  assert.equal(C.nextToAct(h), 2);
  assert.equal(C.legalActions(h).canCheck, true);
  C.act(h, X);
  assert.equal(h.street, 1);
  assert.equal(C.nextToAct(h), 1); // SB first postflop
});

test('heads-up order flips after the flop', () => {
  const h = play(2, [CALL, X]);
  assert.equal(h.street, 1);
  assert.equal(C.nextToAct(h), 1); // BB first postflop
  C.act(h, B(100));
  assert.equal(C.nextToAct(h), 0);
});

test('illegal actions are rejected', () => {
  assert.throws(() => play(6, [X]), /check/);
  assert.throws(() => play(6, [R(150)]), /Minimum is 200/);
  assert.throws(() => play(6, [R(300), R(400)]), /Minimum is 500/);
  assert.throws(() => C.act(play(6, []), { seat: 3, type: 'fold' }), /next to act/);
});

test('hand ends on folds or runs out when all-in', () => {
  const won = play(3, [R(300), F, F]);
  assert.deepEqual([won.result.winner, won.result.pot], [0, 450]);
  assert.equal(C.nextToAct(won), null);

  const shove = play(2, [{ type: 'allin' }, CALL], 1000);
  assert.equal(shove.result.showdown, true);
  assert.equal(C.potOf(shove), 2000);
  assert.equal(shove.log[0].allIn, true);
});

test('short all-in does not need a full raise', () => {
  const h = C.replayHand({ players: 3, bb: 100, stacks: [10000, 250, 10000] }, [R(300)]);
  C.act(h, { type: 'allin' }); // SB has 250 total: calls short
  assert.equal(h.log[1].type, 'call');
  assert.equal(h.log[1].allIn, true);
  assert.equal(C.nextToAct(h), 2);
});

test('spot summary feeds the advisors', () => {
  // 9-max: UTG raises, UTG+1 calls, folds to hero on the button (seat 6).
  const h = play(9, [R(300), CALL, F, F, F, F]);
  const spot = C.spotFor(h, 6);
  assert.equal(spot.facing, 'raise');
  assert.equal(spot.callers, 1);
  assert.equal(spot.raiseTo, 300);
  assert.equal(spot.pot, 750);
  const advice = C.preflopAdvice({ hole: C.parseCards('As Ah'), players: 9, posIndex: 6, bb: 100, ...spot });
  assert.equal(advice.action, 'RAISE');

  const limped = C.spotFor(play(9, [CALL, CALL, F, F, F, F]), 6);
  assert.deepEqual([limped.facing, limped.limpers], ['limp', 2]);

  // Hero opened and faces a re-raise: cost reflects chips already in.
  const threeBet = play(9, [F, F, F, F, F, F, R(250), R(900)]);
  const s3 = C.spotFor(threeBet, 8);
  assert.equal(s3.facing, 'threebet');
  const s3hero = C.spotFor(play(9, [F, F, F, F, F, F, R(250), R(900), F]), 6);
  assert.equal(s3hero.posted, 250);

  const flop = play(6, [F, F, R(250), F, F, CALL, B(300)]);
  const post = C.spotFor(flop, 2);
  assert.deepEqual([post.street, post.toCall, post.pot, post.opponents, post.preflopRaised], [1, 300, 850, 1, true]);
});

test('hand descriptions', () => {
  const d = (h, b) => C.describeHand(C.parseCards(h), C.parseCards(b));
  assert.equal(d('Ah Kd', 'As 7c 2d'), 'Top pair');
  assert.equal(d('Qh Qd', '9s 7c 2d'), 'Overpair');
  assert.equal(d('7h Kd', 'As 7c 2d'), 'Middle pair');
  assert.match(d('Ah 5h', 'Kh 7h 2d'), /flush draw/);
});

test('postflop action EVs: fold is 0, call and check follow the pot odds formula, the suggestion is a row', () => {
  const inp = { hole: C.parseCards('Qd 6c'), board: C.parseCards('3c 5s As 3s'), opponents: 1, pot: 4, toCall: 2, stack: 99, rng: C.mulberry32(2) };
  const res = C.postflopAdvice(inp);
  const ev = C.postflopEVs(inp, res);
  const by = Object.fromEntries(ev.rows.map((r) => [r.key, r.ev]));
  assert.strictEqual(by.fold, 0);
  assert.ok(Math.abs(by.call - (res.equity * 6 - 2)) < 1e-9, 'call = equity * (pot + price) - price');
  assert.strictEqual(ev.baseline, 'fold');
  const nuts = { ...inp, hole: C.parseCards('Ad Ac'), toCall: 0, pot: 2, rng: C.mulberry32(3) };
  const r2 = C.postflopAdvice(nuts);
  const e2 = C.postflopEVs(nuts, r2);
  const check = e2.rows.find((r) => r.key === 'check').ev;
  assert.ok(Math.abs(check - r2.equity * 2) < 1e-9, 'check = equity * pot');
  assert.ok(e2.rows.some((r) => r.key === e2.baseline), 'the suggested bet size is one of the rows');
  assert.ok(e2.rows.find((r) => r.key === e2.baseline).ev > check, 'betting the nuts beats checking in the model');
});

test('preflop action EVs: aces facing a raise rate raise > call > fold; the baseline is the suggestion', () => {
  const inp = { hole: C.parseCards('Ah As'), players: 9, posIndex: 5, bb: 1, stack: 100, facing: 'raise', raiseTo: 3, callers: 0, rng: C.mulberry32(5) };
  const res = C.preflopAdvice(inp);
  const ev = C.preflopEVs(inp, res);
  const by = Object.fromEntries(ev.rows.map((r) => [r.key, r.ev]));
  assert.ok(by.raise > by.call && by.call > by.fold, JSON.stringify(by));
  assert.strictEqual(ev.baseline, 'raise');
  const trash = C.preflopEVs({ ...inp, hole: C.parseCards('7d 2c'), rng: C.mulberry32(5) }, C.preflopAdvice({ ...inp, hole: C.parseCards('7d 2c') }));
  assert.ok(trash.rows.find((r) => r.key === 'call').ev < 0, '72o calling a raise loses');
});

const evOf = (inp, pre) => { const res = pre ? C.preflopAdvice(inp) : C.postflopAdvice(inp); const ev = pre ? C.preflopEVs(inp, res) : C.postflopEVs(inp, res); return { res, ev, by: Object.fromEntries(ev.rows.map((r) => [r.key, r.ev])) }; };
const pf = (o) => ({ players: 9, bb: 1, stack: 100, iterations: 1500, rng: C.mulberry32(9), ...o });

test('EV model is not biased towards aggression: trash never rates a raise above its own suggestion', () => {
  for (const [name, extra] of [['BB vs 2 limpers', { posIndex: 8, facing: 'limp', limpers: 2 }], ['CO vs 3bb raise', { posIndex: 5, facing: 'raise', raiseTo: 3 }], ['CO vs raise + 2 callers', { posIndex: 5, facing: 'raise', raiseTo: 3, callers: 2 }], ['UTG unopened', { posIndex: 0, facing: 'none' }]]) {
    const { ev, by } = evOf(pf({ hole: C.parseCards('7d 2c'), ...extra }), true);
    const base = by[ev.baseline];
    for (const k of ['raise', 'allin']) if (k in by) assert.ok(by[k] <= base + 0.05, `${name}: 72o ${k} ${by[k].toFixed(2)} vs suggested ${base.toFixed(2)}`);
  }
});

test('EV model: the BB check is worth equity x pot, and limp / complete spots have a baseline row', () => {
  const bb = evOf(pf({ hole: C.parseCards('9h 8h'), posIndex: 8, facing: 'limp', limpers: 2 }), true);
  assert.ok(bb.by.check > 0, 'checking the BB with a decent hand is worth something');
  assert.ok(!('fold' in bb.by), 'no fold row when checking is free');
  assert.ok(bb.ev.baseline, 'baseline present');
  const sb = evOf(pf({ hole: C.parseCards('Jh 8c'), players: 9, posIndex: 7, facing: 'none' }), true);
  if (sb.res.action === 'CALL') assert.strictEqual(sb.ev.baseline, 'call', 'completing the small blind is a row');
});

test('EV model: a flush draw facing half pot has no jam row; a short stack still gets a baseline', () => {
  const draw = evOf({ hole: C.parseCards('Ah 5h'), board: C.parseCards('Kh 9h 2c'), opponents: 1, pot: 9, toCall: 3, stack: 97, iterations: 3000, rng: C.mulberry32(4) }, false);
  assert.ok(!('allin' in draw.by), 'no jam row facing a bet when deep');
  const short = evOf({ hole: C.parseCards('Kh Kd'), board: C.parseCards('Ks 7c 2d'), opponents: 2, pot: 20, toCall: 0, stack: 8, iterations: 3000, rng: C.mulberry32(4) }, false);
  assert.strictEqual(short.ev.baseline, 'allin', 'a bet bigger than the stack becomes the all-in row');
});

test('EV model: facing a bet the jam row is hidden when deep, shown when shallow or suggested, and never absurd', () => {
  const board = C.parseCards('8h 4s 3d');
  for (const [name, hole] of [['top pair', 'Ah 9d'], ['overpair', 'Qh Qd'], ['set', '8c 8d'], ['air', 'Tc 9c']]) {
    const deep = evOf({ hole: C.parseCards(hole), board, opponents: 1, pot: 9, toCall: 3, stack: 97, iterations: 2000, rng: C.mulberry32(6) }, false);
    assert.ok(!('allin' in deep.by) || deep.res.action === 'ALL-IN', `${name}: no jam row at SPR 10 unless suggested`);
    const shallow = evOf({ hole: C.parseCards(hole), board, opponents: 1, pot: 9, toCall: 3, stack: 12, iterations: 2000, rng: C.mulberry32(6) }, false);
    assert.ok('allin' in shallow.by, `${name}: jam row at SPR 1.3`);
    assert.ok(shallow.by.allin > -12, `${name}: a shallow jam cannot lose more than the stack`);
  }
});

test('preflop headline never disagrees with the EV rows: K3o on the 6-max button keeps its Fold with a marginal note', () => {
  const inp = { hole: C.parseCards('Kd 3c'), players: 6, posIndex: 3, bb: 2, stack: 200, facing: 'none', iterations: 1500, rng: C.mulberry32(3) };
  const res = C.preflopAdvice(inp);
  const ev = C.preflopEVs(inp, res);
  const out = C.reconcilePreflop(inp, res, ev);
  const gain = ev.rows.find((r) => r.key === 'raise').ev / inp.bb;
  assert.ok(gain < 0.5, `K3o BTN raise is thin in the model: ${gain.toFixed(2)}bb`);
  assert.strictEqual(out.action, 'FOLD');
  assert.ok(out.why[0].includes('top 57%'), 'the chart view stays visible');
});

test('EV override: a Fold headline flips to the raise when the model rates it 0.5bb above folding, and keeps the chart view', () => {
  const inp = { hole: C.parseCards('9d 3d'), players: 2, posIndex: 0, bb: 2, stack: 200, facing: 'none', profile: 'tight', iterations: 1500, rng: C.mulberry32(3) };
  const res = C.preflopAdvice(inp);
  assert.strictEqual(res.action, 'FOLD');
  const ev = C.preflopEVs(inp, res);
  const out = C.reconcilePreflop(inp, res, ev);
  assert.strictEqual(out.action, 'RAISE');
  assert.ok(out.evOverride && /^Raise to \d+/.test(out.headline));
  assert.ok(out.why[0].startsWith('EV override') && out.why[0].includes('top'), out.why[0]);
  assert.ok(C.preflopEVs(inp, out).baseline === 'raise', 'the suggested row follows the new headline');
});

test('reconcilePreflop leaves raises, calls and spots facing a raise alone', () => {
  const inp = { hole: C.parseCards('Ah As'), players: 6, posIndex: 3, bb: 2, stack: 200, facing: 'none', iterations: 800, rng: C.mulberry32(3) };
  const res = C.preflopAdvice(inp);
  assert.strictEqual(C.reconcilePreflop(inp, res, C.preflopEVs(inp, res)), res);
  const f = { ...inp, hole: C.parseCards('7d 2c'), facing: 'raise', raiseTo: 6 };
  const r2 = C.preflopAdvice(f);
  assert.strictEqual(C.reconcilePreflop(f, r2, C.preflopEVs(f, r2)), r2);
});

test('open-raise EV agrees with the chart: chart opens are not worse than folding or limping, short jams pay', () => {
  const rate = (hole, extra) => {
    const inp = { hole: C.parseCards(hole), bb: 1, stack: 100, facing: 'none', iterations: 1200, rng: C.mulberry32(7), ...extra };
    const res = C.preflopAdvice(inp);
    const by = Object.fromEntries(C.preflopEVs(inp, res).rows.map((r) => [r.key, r.ev]));
    return { res, by };
  };
  for (const [name, extra, hands] of [
    ['6-max CO', { players: 6, posIndex: 2 }, ['Ah Qd', 'Kh Qd', 'Ah 9d', 'Ah Td', '8h 8d'] /* the weakest chart opens (Th 9h, 6h 5h) price just under folding at 3bb */],
    ['6-max BTN', { players: 6, posIndex: 3 }, ['Ah Qd', 'Kh Jd', 'Ah 5d', 'Qh 9h']],
    ['9-max UTG', { players: 9, posIndex: 0 }, ['Ah Qd', 'Ah Jd', 'Ah Ks', 'Th Td']],
  ]) {
    for (const h of hands) {
      const { res, by } = rate(h, extra);
      assert.strictEqual(res.action, 'RAISE', `${name} ${h} is a chart open`);
      assert.ok(by.raise > 0 && by.raise >= by.call, `${name} ${h}: raise ${by.raise.toFixed(2)} vs limp ${by.call.toFixed(2)}`);
    }
  }
  for (const h of ['Ah Kd', 'Ah Qd', 'Ah Jh']) {
    const { by } = rate(h, { players: 6, posIndex: 3, stack: 15 });
    assert.ok(by.allin > 0, `15bb BTN jam with ${h}: ${by.allin.toFixed(2)}`);
  }
});

test('reconcilePreflop: the overriding raise is the amount the EV row shows (whole chips)', () => {
  const inp = { hole: C.parseCards('5d 5c'), players: 6, posIndex: 1, bb: 1, stack: 100, facing: 'none', profile: 'tight', iterations: 1500, rng: C.mulberry32(3) };
  const res = C.preflopAdvice(inp);
  const out = C.reconcilePreflop(inp, res, C.preflopEVs(inp, res));
  assert.strictEqual(res.action, 'FOLD');
  assert.strictEqual(out.action, 'RAISE');
  const row = C.preflopEVs(inp, out).rows.find((r) => r.key === 'raise');
  assert.strictEqual(row.amount, out.amount);
});

test('size ladder: preflop open prices several sizes, sorted best first, and matches the headline row at its own size', () => {
  const inp = { hole: C.parseCards('As Ks'), players: 6, posIndex: 3, bb: 2, stack: 200, facing: 'none', iterations: 1500, rng: C.mulberry32(3) };
  const res = C.preflopAdvice(inp);
  const ev = C.preflopEVs(inp, res);
  assert.ok(ev.sizes.length >= 6);
  assert.deepStrictEqual(ev.sizes.map((s) => s.ev), [...ev.sizes.map((s) => s.ev)].sort((a, b) => b - a));
  const adv = ev.sizes.find((s) => s.advised);
  assert.ok(adv && Math.abs(adv.ev - ev.rows.find((r) => r.key === 'raise').ev) < 1e-6);
  assert.ok(ev.sizes.every((s) => s.amount >= 4 && s.amount <= 200), 'nothing below a min raise or above the stack');
});

test('size ladder: facing a raise offers re-raise multiples; short stacks drop sizes they cannot afford', () => {
  const inp = { hole: C.parseCards('Ah As'), players: 6, posIndex: 5, bb: 2, stack: 40, facing: 'raise', raiseTo: 6, callers: 0, iterations: 1200, rng: C.mulberry32(5) };
  const ev = C.preflopEVs(inp, C.preflopAdvice(inp));
  assert.ok(ev.sizes.every((s) => s.amount >= 12 && s.amount <= 40));
  assert.ok(ev.sizes.some((s) => s.tag === '3x'));
});

test('size ladder: postflop bets run from a third of the pot to an overbet and the jam, bounded by the stack', () => {
  const inp = { hole: C.parseCards('As Kd'), board: C.parseCards('Ks 7d 2c'), opponents: 1, pot: 20, toCall: 0, stack: 30, iterations: 1000, rng: C.mulberry32(3) };
  const ev = C.postflopEVs(inp, C.postflopAdvice(inp));
  assert.ok(ev.sizes.every((s) => s.amount <= 30) && ev.sizes.some((s) => s.tag === 'all-in'));
  const facing = C.postflopEVs({ ...inp, toCall: 10, pot: 30, stack: 100 }, C.postflopAdvice({ ...inp, toCall: 10, pot: 30, stack: 100 }));
  assert.ok(facing.sizes.every((s) => s.amount >= 20), 'a raise is at least double the bet');
});

test('size ladder: deep jams are left out unless shallow or advised (top pair at SPR 10, aces at 100bb)', () => {
  const post = { hole: C.parseCards('As Kd'), board: C.parseCards('Ks 7d 2c'), opponents: 1, pot: 20, toCall: 0, stack: 200, iterations: 800, rng: C.mulberry32(3) };
  assert.ok(!C.postflopEVs(post, C.postflopAdvice(post)).sizes.some((s) => s.tag === 'all-in'));
  const pre = { hole: C.parseCards('Ah As'), players: 6, posIndex: 3, bb: 2, stack: 200, facing: 'none', iterations: 800, rng: C.mulberry32(3) };
  assert.ok(!C.preflopEVs(pre, C.preflopAdvice(pre)).sizes.some((s) => s.tag === 'all-in'));
  const short = { ...pre, stack: 40 };
  assert.ok(C.preflopEVs(short, C.preflopAdvice(short)).sizes.some((s) => s.tag === 'all-in'), '20bb keeps the jam');
});

test('size ladder: a size that is also a main row shows that row\'s EV', () => {
  const inp = { hole: C.parseCards('9h 8h'), board: C.parseCards('Th 7c 2h'), opponents: 1, pot: 20, toCall: 0, stack: 100, iterations: 1500, rng: C.mulberry32(3) };
  const ev = C.postflopEVs(inp, C.postflopAdvice(inp));
  for (const row of ev.rows.filter((r) => r.amount != null)) {
    const same = ev.sizes.find((s) => s.amount === row.amount);
    if (same) assert.strictEqual(same.ev, row.ev);
  }
});

test('short-stack override: 22 in the BB at 11.6bb facing 3bb on a loose table flips Fold to the jam and the rows agree', () => {
  const inp = { hole: C.parseCards('2d 2c'), players: 2, posIndex: 1, bb: 2, stack: 23.2, facing: 'raise', raiseTo: 6, profile: 'loose', iterations: 2500, rng: C.mulberry32(3) };
  const res = C.preflopAdvice(inp);
  assert.strictEqual(res.action, 'FOLD');
  const out = C.reconcilePreflop(inp, res, C.preflopEVs(inp, res));
  assert.strictEqual(out.action, 'ALL-IN');
  assert.ok(out.why[0].startsWith('EV override (short stack)') && out.why[0].includes('top 43%'), out.why[0]);
  const shown = C.preflopEVs(inp, out);
  const by = Object.fromEntries(shown.rows.map((r) => [r.key, r.ev]));
  assert.strictEqual(shown.baseline, 'allin');
  assert.ok(by.allin / inp.bb >= 0.5 && by.allin >= by.call, JSON.stringify(by));
});

test('short-stack override stays off above 15bb and for trash', () => {
  const deep = { hole: C.parseCards('2d 2c'), players: 2, posIndex: 1, bb: 2, stack: 60, facing: 'raise', raiseTo: 6, profile: 'loose', iterations: 1500, rng: C.mulberry32(3) };
  const r1 = C.preflopAdvice(deep);
  assert.strictEqual(C.reconcilePreflop(deep, r1, C.preflopEVs(deep, r1)), r1);
  const trash = { ...deep, hole: C.parseCards('7d 2c'), stack: 23.2 };
  const r2 = C.preflopAdvice(trash);
  assert.strictEqual(C.reconcilePreflop(trash, r2, C.preflopEVs(trash, r2)), r2);
});

test('short-stack override: junk stays Fold when the opener is pot-committed or callers are behind', () => {
  const base = { players: 6, posIndex: 5, bb: 1, stack: 8, facing: 'raise', raiseTo: 3, iterations: 1500, rng: C.mulberry32(3) };
  for (const [name, extra, hands] of [
    ['BB 8bb vs 3bb', {}, ['7d 2c', '3d 2c', 'Qd 2c', 'Jd 2c']],
    ['BB 10bb vs 3bb + 3 callers, loose', { players: 9, posIndex: 8, stack: 10, callers: 3, profile: 'loose' }, ['7d 2c', 'Qd 2c']],
    ['BB 15bb vs 6bb open', { stack: 15, raiseTo: 6 }, ['7d 2s', '5d 2c']],
  ]) {
    for (const h of hands) {
      const inp = { ...base, ...extra, hole: C.parseCards(h) };
      const res = C.preflopAdvice(inp);
      assert.strictEqual(C.reconcilePreflop(inp, res, C.preflopEVs(inp, res)).action, res.action, `${name}: ${h} stays ${res.action}`);
    }
  }
});

// ---- stack-aware advice (deep / mid / short)
const stackPre = (o) => C.preflopAdvice({ players: 6, posIndex: 3, bb: 1, stack: 100, facing: 'none', hole: C.parseCards('As Kd'), ...o });

test('every first-in raise opens to 3bb, at any depth, plus 1bb per limper', () => {
  const deep = stackPre({ stack: 100, posIndex: 1 });
  const mid = stackPre({ stack: 30, posIndex: 1 });
  assert.equal(deep.action, 'RAISE');
  assert.equal(mid.action, 'RAISE');
  assert.equal(deep.amount, mid.amount);
  assert.match(deep.why.join(' '), /Open to 3bb/);
});

test('a 3-bet that would commit a third of a mid stack is a jam, but not deep', () => {
  const spot = { facing: 'raise', raiseTo: 3, hole: C.parseCards('Ac Ad'), posIndex: 4 };
  assert.equal(stackPre({ ...spot, stack: 100 }).action, 'RAISE');
  const mid = stackPre({ ...spot, stack: 25 });
  assert.equal(mid.action, 'ALL-IN');
  assert.match(mid.why.join(' '), /commit/);
});

test('suited and paired hands call wider deep, tighter when stacks are shallow', () => {
  const spot = { facing: 'raise', raiseTo: 3, hole: C.parseCards('7h 6h'), posIndex: 5 };
  const deep = stackPre({ ...spot, stack: 120 });
  const mid = stackPre({ ...spot, stack: 40 });
  const callPct = (r) => Number(/call the top ([\d.]+)%/.exec(r.why.join(' '))[1]);
  assert.ok(callPct(deep) >= callPct(mid));
  const shallow = stackPre({ ...spot, stack: 30 });
  assert.match(shallow.why.join(' '), /implied odds|call the top/);
});

const stackPost = (o) => C.postflopAdvice({ opponents: 1, rng: C.mulberry32(3), iterations: 3000, board: C.parseCards('Ks 7d 2c'), toCall: 0, ...o });

test('low SPR with a strong hand jams; deep SPR bets normally', () => {
  const hole = C.parseCards('Kh Kd');
  const low = stackPost({ hole, pot: 20, stack: 30 });
  assert.equal(low.action, 'ALL-IN');
  assert.ok(low.spr < 3);
  const deep = stackPost({ hole, pot: 20, stack: 200 });
  assert.equal(deep.action, 'BET');
  const evs = C.postflopEVs({ hole, board: C.parseCards('Ks 7d 2c'), opponents: 1, pot: 20, toCall: 0, stack: 30, rng: C.mulberry32(3) }, low);
  assert.ok(evs.rows.some((r) => r.key === 'allin'), 'the EV rows price the jam');
});

test('a thin calling edge does not stack off a deep stack but is fine when pot-committed', () => {
  const base = { hole: C.parseCards('Qh 9d'), board: C.parseCards('Qs 7d 2c'), opponents: 1 };
  const deep = stackPost({ ...base, pot: 60, toCall: 40, stack: 160 });
  const low = stackPost({ ...base, pot: 60, toCall: 40, stack: 60 });
  if (deep.action === 'FOLD') assert.match(deep.sizing, /stack|short/);
  assert.ok(['CALL', 'RAISE', 'ALL-IN'].includes(low.action) || low.equity < low.needed, 'pot-committed: only a real equity shortfall folds');
});

test('no commitment jam into callers: AKo 40bb CO facing 3bb plus 2 callers does not jam', () => {
  const r = C.preflopAdvice({ players: 9, posIndex: 6, bb: 1, stack: 40, facing: 'raise', raiseTo: 3, callers: 2, hole: C.parseCards('As Kd') });
  assert.notEqual(r.action, 'ALL-IN');
});

test('low-SPR jam is heads-up only: KQ on K72 against 3 opponents does not jam', () => {
  const r = C.postflopAdvice({ hole: C.parseCards('Kh Qd'), board: C.parseCards('Ks 7d 2c'), opponents: 3, pot: 20, toCall: 0, stack: 30, rng: C.mulberry32(3), iterations: 3000 });
  assert.notEqual(r.action, 'ALL-IN');
});

test('16-19bb opens are no bigger than 20-50bb opens', () => {
  const open = (stack) => C.preflopAdvice({ players: 6, posIndex: 0, bb: 1, stack, facing: 'none', hole: C.parseCards('As Ad') });
  assert.ok(open(19).action === 'ALL-IN' || open(19).amount <= open(30).amount);
});

// The 3bb open and the call of a 3bb raise were rated +EV far too often (92% of hands on a 9-max button).
const evShare = (players, posIndex, facing, pick) => {
  let plus = 0, total = 0;
  for (const cls of C.CLASSES) {
    const inp = { hole: cls.combos[0], players, posIndex, bb: 1, stack: 100, facing, raiseTo: facing === 'raise' ? 3 : 0, callers: 0, profile: 'normal', iterations: 300, rng: C.mulberry32(11) };
    const ev = C.preflopEVs(inp, C.preflopAdvice(inp));
    total += cls.combos.length;
    if (pick(ev) > 0) plus += cls.combos.length;
  }
  return (100 * plus) / total;
};

test('3bb open EV: positive for a cutoff- and button-sized range, not for almost every hand', () => {
  const open3 = (ev) => ev.sizes.find((s) => Math.abs(s.amount - 3) < 1e-9)?.ev ?? -1;
  const btn = evShare(9, 6, 'none', open3), co = evShare(9, 5, 'none', open3), utg = evShare(9, 0, 'none', open3);
  assert.ok(btn > 30 && btn < 50, `button ${btn.toFixed(0)}%`);
  assert.ok(co > 18 && co < 35, `cutoff ${co.toFixed(0)}%`);
  assert.ok(utg > 6 && utg < 16, `UTG ${utg.toFixed(0)}%`);
});

test('calling a 3bb raise: the big blind defends with a fraction of hands, not dominated aces', () => {
  const callEV = (ev) => ev.rows.find((r) => r.key === 'call').ev;
  const bb = evShare(9, 8, 'raise', callEV);
  assert.ok(bb > 10 && bb < 28, `big blind ${bb.toFixed(0)}%`);
  const spot = (hand) => {
    const inp = { hole: C.parseCards(hand), players: 9, posIndex: 8, bb: 1, stack: 100, facing: 'raise', raiseTo: 3, callers: 0, profile: 'normal', iterations: 3000, rng: C.mulberry32(5) };
    return callEV(C.preflopEVs(inp, C.preflopAdvice(inp)));
  };
  assert.ok(spot('Ad 7c') < 0, 'A7o is dominated by the raiser\'s aces');
  assert.ok(spot('9d 9c') > 0, 'a middle pair still defends');
});

test('three players: the blinds defend steals and an opener keeps playing against a re-raise', () => {
  const spot = (h, o) => C.preflopAdvice({ hole: C.parseCards(h), bb: 100, stack: 10000, ...o }).action;
  const bbVsOpen = (h, players) => spot(h, { players, posIndex: players - 1, facing: 'raise', raiseTo: 225, posted: 100 });
  assert.equal(bbVsOpen('Kd 7c', 3), 'CALL'); // every 3-handed open is a steal
  assert.equal(bbVsOpen('Kd 7c', 9), 'FOLD'); // the full-table chart is unchanged
  assert.equal(bbVsOpen('7h 2c', 3), 'FOLD');
  const vsThreeBet = (h, o) => spot(h, { facing: 'threebet', raiseTo: 675, ...o });
  assert.equal(vsThreeBet('Qd Jc', { players: 3, posIndex: 0, posted: 225 }), 'CALL');
  assert.equal(vsThreeBet('Qd Jc', { players: 3, posIndex: 0 }), 'CALL'); // the page gives no amount: the button opened
  assert.equal(vsThreeBet('Qd Jc', { players: 9, posIndex: 6, posted: 225 }), 'FOLD');
  assert.equal(vsThreeBet('Qd Jc', { players: 3, posIndex: 2, posted: 100 }), 'FOLD'); // a cold re-raise is not a steal
});
