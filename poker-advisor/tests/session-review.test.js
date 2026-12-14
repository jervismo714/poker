const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const {decodePng} = require('./png.js');
const {prepareFrame} = require('../tools/mirror-advisor/lib/frame.js');
const {Analyzer} = require('../tools/mirror-advisor/lib/analyzer.js');
const {HandRecorder, attachRecorder} = require('../tools/mirror-advisor/lib/recorder.js');
const {reviewSession, heroAction, netOf, parseLog, groupRows, cumulative} = require('../tools/session-review/review.js');
const {htmlReport, textSummary, tableHtml, filterRows} = require('../tools/session-review/render.js');

const c = (s) => (s === '?' ? {rank: null, suit: null} : s.length === 1 ? {rank: s, suit: null} : {rank: s[0], suit: s[1]});
const cards = (s) => (s ? s.split(' ').map(c) : []);

/** A stand-in for the analyzer after one frame: what it read and what it last advised. */
function fakeFrame({hand, hole = 'As Kd', board = '', stack = 100, pot = 1.5, heroBet = 0, oppBets = [0, 0], folded = false, state = {}}) {
  const seats = [{hero: true, bet: heroBet, x: 0.5, y: 0.85, hasCards: true}, ...oppBets.map((b, i) => ({hero: false, bet: b, x: 0.2 + 0.6 * i, y: 0.4, hasCards: true, plate: {}}))];
  return {
    tracker: {hands: hand},
    read: {cards: {hole: cards(hole), board: cards(board)}, amounts: {hero: {value: stack, unit: 'BB'}, pot: {value: pot, unit: 'BB'}}, seats, actions: seats.map((s) => (s.hero ? null : {action: 'in'})), folded},
    state,
  };
}

function record(frames, opts = {}) {
  const lines = [];
  let t = 1000;
  const rec = new HandRecorder({write: (l) => lines.push(l), now: () => (t += 1000), ...opts});
  for (const f of frames) rec.frame(f, {});
  rec.flush();
  return lines;
}

test('recorder writes one line per hand and fills a board card from the frames that read it', () => {
  const lines = record([
    fakeFrame({hand: 1, stack: 99, heroBet: 1, pot: 1.5, state: {status: 'ready', street: 'preflop', heroTurn: true, action: 'RAISE', headline: 'Raise to 3', position: {name: 'BB', fromButton: true}, ev: []}}),
    fakeFrame({hand: 1, stack: 97, heroBet: 3, oppBets: [2.5, 0]}),
    fakeFrame({hand: 1, stack: 97, board: '2d ? 5c', pot: 7}),            // flop card 2 not read on this frame
    fakeFrame({hand: 1, stack: 97, board: '2d 9h 5c', pot: 7}),           // ...but read on this one
    fakeFrame({hand: 2, hole: 'Qs Qc', stack: 104}),
  ]);
  assert.strictEqual(lines.length, 2);
  const h = JSON.parse(lines[0]);
  assert.strictEqual(h.hole.card, 'AsKd');
  assert.deepStrictEqual(h.board.map((b) => b.card), ['2d', '9h', '5c']);
  assert.strictEqual(h.board[1].of, 1);
  assert.strictEqual(h.startStack, 100);       // 99 behind + 1 posted
  assert.strictEqual(h.streets[0].raised, true);
  assert.strictEqual(h.streets[0].advice.action, 'RAISE');
  assert.deepStrictEqual(h.position, {name: 'BB', fromButton: true});
  assert.strictEqual(JSON.parse(lines[1]).startStack, 104);
});

test('a board slot that never read stays empty, and the review marks the hand incomplete', () => {
  const lines = record([
    fakeFrame({hand: 1, stack: 100}),
    fakeFrame({hand: 1, stack: 100, board: '? 7h Jc'}),
    fakeFrame({hand: 2, stack: 100}),
  ]);
  const review = reviewSession(lines.join('\n'));
  const r = review.hands[0];
  assert.deepStrictEqual(r.board, [null, '7h', 'Jc']);
  assert.strictEqual(r.incomplete, true);
  assert.deepStrictEqual(r.missing, [1]);
  assert.strictEqual(review.summary.incomplete, 1);
  assert.match(htmlReport(review, 'x.jsonl'), /card 1 not read/);
});

test('recorder never writes a hand with no cards read, and never throws into the advice loop', () => {
  assert.deepStrictEqual(record([{tracker: {hands: 1}, read: null, state: {}}]), []);
  const rec = new HandRecorder({write: () => { throw new Error('disk full'); }});
  assert.doesNotThrow(() => { rec.frame(fakeFrame({hand: 1}), {}); rec.frame({tracker: {hands: 2}, read: {}}, {}); rec.flush(); });
});

test('showdown cards are confirmed twice per seat and stored without names', () => {
  let calls = 0;
  const lines = record([
    fakeFrame({hand: 1, board: '2d 9h 5c Ts 3s', oppBets: [0, 0]}),
    {...fakeFrame({hand: 1, board: '2d 9h 5c Ts 3s'}), read: {...fakeFrame({hand: 1, board: '2d 9h 5c Ts 3s'}).read, seats: [{hero: true, bet: 0}, {hero: false, hasCards: false, x: 0.2, y: 0.4, plate: {}, name: {image: 'x'}}]}},
    {...fakeFrame({hand: 1, board: '2d 9h 5c Ts 3s'}), read: {...fakeFrame({hand: 1, board: '2d 9h 5c Ts 3s'}).read, seats: [{hero: true, bet: 0}, {hero: false, hasCards: false, x: 0.2, y: 0.4, plate: {}}]}},
  ].map(f => {
    f.profiler = {find: () => ({id: 's1', sig: 'test'})};
    f.read.seats[1].name = {sig: 'test'};
    return f;
  }), {readReveal: (img, s) => { if (s.hasCards) return null; calls++; return "QhQd"; }});
  const h = JSON.parse(lines[0]);
  assert.deepStrictEqual(h.shown, [{seat: 1, cards: 'QhQd', k: '5,10', pid: null, confirmed: true}]);
  assert.strictEqual(calls, 2);
  assert.ok(!/"name"|image/.test(lines[0]));
});

/** A hand record as the recorder writes it, with defaults; `inv` is what the hero put in preflop. Ids count up like the tracker's. */
let seq = 0;
const hand = ({inv = 0, ...o} = {}) => ({
  v: 1, hand: ++seq, t0: 0, t1: 1000, frames: 10, hole: {card: 'AsKd', n: 5, of: 5}, board: [], boardSeen: 0, street: 0, unit: 'BB',
  startStack: 100, lastStack: 100, pot: 10, players: 6, position: {name: 'CO', fromButton: true}, folded: null, allIn: null,
  streets: [0, 1, 2, 3].map((i) => ({bet: i ? 0 : inv, raised: false, faced: 0, advice: null})), shown: [], ...o,
});

test('net result is the next hand\'s starting stack minus this one\'s, and refuses impossible jumps', () => {
  const hs = [hand({startStack: 100, t1: 1000, inv: 8}), hand({startStack: 92, t0: 2000, pot: 3}), hand({startStack: 300, t0: 3000})];
  assert.strictEqual(netOf(hs, 0).net, -8);
  assert.strictEqual(netOf(hs, 1).net, null);                // +208 with a 3 BB pot: a rebuy
  assert.match(netOf(hs, 1).why, /rebuy/);
  const last = netOf([hand({startStack: 100, lastStack: 106, pot: 12})], 0);
  assert.strictEqual(last.net, 6);
  assert.strictEqual(last.estimated, true);
  const gap = netOf([hand({t1: 0}), hand({t0: 10 * 60 * 1000, startStack: 50})], 0);
  assert.strictEqual(gap.estimated, true);                   // a long pause: not trusted across it
});

test('hero actions come from the chips in front, and differences from the advice are flagged', () => {
  const streets = [
    {bet: 3, raised: true, faced: 0, advice: {action: 'FOLD', headline: 'Fold'}},
    {bet: 0, raised: false, faced: 5, advice: {action: 'CALL', headline: 'Call 5'}},
    {bet: 0, raised: false, faced: 0, advice: null},
    {bet: 0, raised: false, faced: 0, advice: null},
  ];
  const h = hand({streets, street: 1, folded: 1, board: [{card: '2d'}, {card: '9h'}, {card: '5c'}], boardSeen: 3, startStack: 100, lastStack: 97});
  assert.strictEqual(heroAction(h, 0), 'RAISE');
  assert.strictEqual(heroAction(h, 1), 'FOLD');
  const review = reviewSession([h, hand({t0: 2000, startStack: 97, lastStack: 97})].map((x) => JSON.stringify(x)).join('\n'));
  const r = review.hands[0];
  assert.deepStrictEqual(r.streets.map((s) => [s.street, s.did, s.advised, s.differs]), [['preflop', 'RAISE', 'FOLD', true], ['flop', 'FOLD', 'CALL', true]]);
  assert.strictEqual(r.vpip, true);
  assert.strictEqual(r.pfr, true);
  assert.strictEqual(review.summary.differs.length, 1);
  assert.strictEqual(review.summary.net, -3);
});

test('a call whose chips went straight to the pot is read from the hero staying in, or from the stack on the last street', () => {
  const st = (bet, faced, action, headline) => ({bet, raised: false, faced, advice: action ? {action, headline} : null});
  const board = '9d 5h Qc 4c 7d'.split(' ').map((card) => ({card}));
  // Big blind: calls 6.6 preflop, checks the flop, calls 7.5 on the turn and 38.1 on the river; no call ever seen in front.
  const h = hand({position: {name: 'BB', fromButton: true}, street: 3, board, boardSeen: 5, startStack: 74.3, lastStack: 22, pot: 114.5,
    streets: [st(1, 6.6, 'CALL', 'Call 1'), st(0, 0, 'CHECK', 'Check'), st(0, 7.5, 'CALL', 'Call 8'), st(0, 38.1, 'FOLD', 'Fold')]});
  assert.deepStrictEqual([0, 1, 2, 3].map((s) => heroAction(h, s)), ['CALL', 'CHECK', 'CALL', 'CALL']);
  const r = reviewSession([h, hand({t0: 2000, startStack: 22})].map((x) => JSON.stringify(x)).join('\n')).hands[0];
  assert.deepStrictEqual(r.streets.map((s) => [s.did, s.inferred, s.differs]),
    [['CALL', true, false], ['CHECK', false, false], ['CALL', true, false], ['CALL', true, true]]);
  assert.strictEqual(r.net, -52.3);
  assert.match(textSummary(reviewSession(JSON.stringify(h)), 'x'), /call read from the chips that went in/);
  // On the last street a stack that did not drop by the bet is no call.
  assert.strictEqual(heroAction({...h, lastStack: 60.1}, 3), null);
  // A fold later in the hand: the earlier bets faced were called, so a fold loses them too.
  const folded = hand({position: {name: 'BB', fromButton: true}, street: 1, folded: 1, startStack: 96.5, lastStack: 92, startUncertain: true,
    streets: [st(1, 4.5), st(0, 29, 'CALL', 'Call 29'), st(0, 0), st(0, 0)]});
  const f = reviewSession(JSON.stringify(folded)).hands[0];
  assert.deepStrictEqual([f.net, f.method, f.streets.map((s) => s.did)], [-4.5, 'action-based', ['CALL', 'FOLD']]);
});

test('nothing is shown after a fold or an all-in, and a bet raised then called is compared as the call', () => {
  const st = (o = {}) => ({bet: 0, raised: false, faced: 0, advice: null, ...o});
  const allIn = hand({street: 3, boardSeen: 5, allIn: 0, startStack: 36, lastStack: 0, endStack: 0,
    streets: [st({bet: 36, raised: true, faced: 14.8, advice: {action: 'RAISE', headline: 'Raise to 3', best: 'Raise to 3bb'}}), st(), st(), st()]});
  const a = reviewSession(JSON.stringify(allIn)).hands[0];
  assert.deepStrictEqual(a.streets.map((s) => [s.street, s.did, s.stale, s.differs]), [['preflop', 'ALL-IN', true, false]]);
  assert.match(textSummary(reviewSession(JSON.stringify(allIn)), 'x'), /advice that was not updated/);
  const folded = hand({street: 2, boardSeen: 4, folded: 1, streets: [st({bet: 3, raised: true}), st({faced: 5}), st(), st()]});
  assert.strictEqual(heroAction(folded, 2), null);
  const reraised = hand({street: 2, boardSeen: 4, startStack: 99.6, lastStack: 46.3,
    streets: [st({bet: 3, raised: true}), st({bet: 10.2, faced: 10.2}), st({bet: 11.3, raised: true, faced: 39.9, advice: {action: 'CALL', headline: 'Call 29'}}), st()]});
  const r = reviewSession(JSON.stringify(reraised)).hands[0];
  assert.deepStrictEqual(r.streets.at(-1).did, 'BET, CALL');
  assert.strictEqual(r.differs, false);
});

test('a big blind that only checks is not counted as VPIP; a check is told from a call', () => {
  const streets = [{bet: 1, raised: false, faced: 0, advice: null}, {bet: 0, raised: false, faced: 0, advice: null}, {bet: 0, raised: false, faced: 0, advice: null}, {bet: 0, raised: false, faced: 0, advice: null}];
  const h = hand({position: {name: 'BB', fromButton: true}, streets, street: 2, boardSeen: 4});
  assert.strictEqual(reviewSession(JSON.stringify(h)).hands[0].vpip, false);
  assert.strictEqual(heroAction(h, 0), 'CHECK');
  assert.strictEqual(heroAction(h, 1), 'CHECK');
});

test('session summary: bb/100, positions, showdown losses with the cards that won', () => {
  const hs = [
    hand({inv: 30, startStack: 100, t0: 0, t1: 10, shown: [{seat: 2, cards: 'QhQd'}], street: 3, boardSeen: 5, board: ['2d', '9h', '5c', 'Ts', '3s'].map((x) => ({card: x})), pot: 60}),
    hand({startStack: 70, t0: 20, t1: 30, position: {name: 'BTN', fromButton: true}, pot: 20}),
    hand({startStack: 80, t0: 40, t1: 50}),
  ];
  const review = reviewSession(hs.map((x) => JSON.stringify(x)).join('\n') + '\nnot json\n');
  const s = review.summary;
  assert.strictEqual(review.skipped, 1);
  assert.strictEqual(s.net, -20);                            // -30, then +10
  assert.strictEqual(s.counted, 2);                          // the last hand's +20 exceeds its 10 BB pot: not counted
  assert.strictEqual(s.bb100, -1000);
  assert.strictEqual(s.showdownLosses.length, 1);
  assert.strictEqual(s.showdownLosses[0].shown[0].cards, 'QhQd');
  assert.strictEqual(s.byPosition.BTN.hands, 1);
  assert.match(textSummary(review, 'x.jsonl'), /Lost at showdown: #1 As Kd vs Qh Qd/);
  assert.match(htmlReport(review, 'x.jsonl'), /lost to/);
});

test('report escapes anything odd in the log', () => {
  const h = hand({position: {name: '<script>', fromButton: false}});
  const html = htmlReport(reviewSession(JSON.stringify(h)), '<b>');
  assert.strictEqual(html.split('<script>').length, 4); // the page's own scripts only (theme init, theme button, report)
  assert.match(html, /&lt;script&gt;/);
  assert.deepStrictEqual(parseLog('{"v":2}\n').hands, []);
});

test('attached to a real analyzer, the recorder logs a hand read from a mirrored ClubGG frame and leaves its advice alone', () => {
  const img = prepareFrame(decodePng(path.join(__dirname, 'fixtures', 'mirror-clubgg-KsTc-2d5h5c-flop.png')), {trimTop: 0});
  const plain = new Analyzer({iterations: 200});
  plain.analyze(img);
  const expected = plain.analyze(img) || plain.state;
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'review-'));
  const analyzer = new Analyzer({iterations: 200});
  const {file, recorder} = attachRecorder(analyzer, {dir});
  analyzer.analyze(img);
  const got = analyzer.analyze(img) || analyzer.state;
  assert.deepStrictEqual({...got, at: 0, live: null, ev: null, sizes: null}, {...expected, at: 0, live: null, ev: null, sizes: null});
  recorder.flush();
  const h = JSON.parse(fs.readFileSync(file, 'utf8').trim());
  assert.strictEqual(h.hole.card, 'KsTc');
  assert.deepStrictEqual(h.board.map((b) => b && b.card), ['2d', '5h', '5c']);
  fs.rmSync(dir, {recursive: true, force: true});
});

// ---- profit: how it is found, grouped and shown ------------------------------------------------------------------

/** One hero hand that ends by folding, then `after` frames of the next hand; returns the review of the first hand. */
function foldedHand({stack, bet, put = bet, after = [97, 97, 97], settings}) {
  const f = (o) => ({...fakeFrame(o), settings});
  const next = after.map((st) => f({hand: 2, stack: st, heroBet: 0}));
  const lines = record([f({hand: 1, stack, heroBet: bet}), f({hand: 1, stack: stack - (put - bet), heroBet: put, folded: true}), ...next]);
  return {line: JSON.parse(lines[0]), review: reviewSession(lines.join('\n')).hands[0]};
}

test('blind adjustment: a blind the client already took off the stack is added back, and the result equals the chips put in', () => {
  const cases = [
    ['non-blind', {stack: 100, bet: 0, put: 3, after: [97, 97, 97]}, 100, 0, -3],
    ['SB', {stack: 99.5, bet: 0.5, after: [99.5, 99.5, 99.5]}, 100, 0.5, -0.5],
    ['BB', {stack: 99, bet: 1, after: [99, 99, 99]}, 100, 1, -1],
    ['straddle', {stack: 98, bet: 2, after: [98, 98, 98]}, 100, 2, -2],
  ];
  for (const [name, args, start, added, net] of cases) {
    const {line, review} = foldedHand(args);
    assert.strictEqual(line.startStack, start, name);
    assert.strictEqual(line.startAdded, added, name);
    assert.strictEqual(review.net, net, name);
    assert.strictEqual(review.method, 'exact', name);          // same figure as minus the chips put in
    assert.strictEqual(netOf([{...line, endStack: null, lastStack: null}], 0).net, net, name + ' action-based');
  }
});

test('endStack is written only once the stack reads the same on 3 frames in a row after the deal', () => {
  assert.strictEqual(foldedHand({stack: 99, bet: 1, after: [99, 90, 99, 99, 99]}).line.endStack, 99);   // a flicker restarts the count
  assert.strictEqual(foldedHand({stack: 99, bet: 1, after: [99, 99]}).line.endStack, null);              // payout never settled in view
  assert.strictEqual(foldedHand({stack: 99, bet: 1, after: []}).line.endStack, null);                    // last hand of the session
  const {line} = foldedHand({stack: 99, bet: 1, settings: {bb: 20}});
  assert.strictEqual(line.bb, 20);
  assert.strictEqual(foldedHand({stack: 99, bet: 1}).line.bb, null);
});

test('a delayed payout closes one hand and opens the next at the same balance', () => {
  const lines = record([
    fakeFrame({hand: 1, stack: 100}), fakeFrame({hand: 1, stack: 92, heroBet: 8, pot: 20}),
    ...[92, 104, 104, 104].map(stack => fakeFrame({hand: 2, stack, pot: 20})),
    fakeFrame({hand: 2, stack: 96, heroBet: 8, pot: 20}),
    ...[96, 96, 96, 96, 96, 96].map(stack => fakeFrame({hand: 3, stack})),
  ]);
  const [a, b, c] = lines.map(x => JSON.parse(x));
  assert.deepStrictEqual([a.startStack, a.endStack, b.startStack, b.endStack, c.startStack], [100, 104, 104, 96, 96]);
  const review = reviewSession(lines.join('\n'));
  assert.deepStrictEqual(review.hands.slice(0, 2).map(r => [r.method, r.net]), [['exact', 4], ['exact', -8]]);
  assert.deepStrictEqual([review.summary.net, review.summary.counted], [-4, 2]);
  assert.match(textSummary(review, 'x'), /Net: -4 BB/);
  assert.strictEqual(netOf([a, {...b, startStack: 92}], 1).method, 'needs-check'); // older inconsistent log
});

test('only consecutive valid preflop balances in the previous unit settle a deal', () => {
  const first = fakeFrame({hand: 1, stack: 100});
  const next = (o = {}) => fakeFrame({hand: 2, stack: 100, ...o});
  const chips = next();
  chips.read.amounts.hero.unit = 'chips';
  for (const gap of [next({stack: null}), next({stack: NaN}), {...next(), read: null}, chips]) {
    const frames = [first, next(), next(), gap, ...Array(5).fill(next())];
    const lines = record(frames);
    assert.strictEqual(JSON.parse(lines[0]).endStack, null);
    assert.deepStrictEqual(reviewSession(lines.join('\n')).hands.map(r => [r.method, r.net]),
      [['needs-check', null], ['needs-check', null]]);
    const recovered = JSON.parse(record([...frames, next(), next()])[0]);
    assert.strictEqual(recovered.endStack, gap.read ? 100 : null);
    if (!gap.read) assert.strictEqual(recovered.endUncertain, true);
  }
  for (const frames of [Array(12).fill(next({stack: null})), Array(12).fill(chips), Array(3).fill(next({board: '2d 3h 4c'}))]) {
    const lines = record([first, ...frames, next(), next(), next()]);
    assert.strictEqual(JSON.parse(lines[0]).endStack, null);
  }
});

const opening = (hand) => fakeFrame({hand, stack: 90, heroBet: 10, pot: 30});

function assertInterrupted(lines) {
  const [before, after] = lines.map(JSON.parse);
  assert.strictEqual(before.endChecked, undefined);
  assert.deepStrictEqual([before.startStack, before.endStack, before.endUncertain, after.startUncertain], [100, null, true, true]);
  const review = reviewSession(lines.join('\n'));
  // The two parts may be one deal (same cards seconds apart) joined into one hand: either way nothing is settled.
  assert.ok(review.hands.length >= 1 && review.hands.every(h => h.method === 'needs-check' && h.net === null));
  assert.deepStrictEqual([review.summary.counted, review.summary.net], [0, null]);
}

test('a skipped tracker ID cannot attribute a later +6 payout to the earlier hand', () => {
  const lines = record([opening(1), ...Array(3).fill(fakeFrame({hand: 3, stack: 106}))]);
  assertInterrupted(lines);
  const old = [hand({hand: 1, inv: 10, pot: 30, endStack: 106}), hand({hand: 3, startStack: 106})];
  assert.strictEqual(netOf(old, 0).method, 'needs-check');
  assert.strictEqual(netOf(old, 0).net, null);
});

test('a verified payout counts once when the next hand has unread hole cards and is omitted', () => {
  const lines = record([opening(1),
    ...Array(3).fill(fakeFrame({hand: 2, hole: '? ?', stack: 106})),
    fakeFrame({hand: 3, stack: 98})]);
  const logged = lines.map(JSON.parse);
  assert.deepStrictEqual(logged.map(h => h.hand), [1, 3]);
  const review = reviewSession(lines.join('\n'));
  assert.deepStrictEqual([review.hands[0].method, review.hands[0].net], ['exact', 6]);
  assert.deepStrictEqual([review.summary.counted, review.summary.net], [1, 6]);
  assert.strictEqual(logged[0].endChecked, true);
  assert.strictEqual(logged[1].endChecked, undefined);
});

test('a blank frame followed by the same cards and bet cannot settle a zero payout', () => {
  assertInterrupted(record([opening(1), {tracker: {hands: 2}, read: null}, ...Array(3).fill(opening(2))]));
});

for (const reset of ['pause', 'configure', 'blank', 'none']) {
  test('attached recorder handles ' + reset + ' at the payout boundary', (t) => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'review-'));
    t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
    const analyzer = new Analyzer({bb: 20});
    const {recorder, file} = attachRecorder(analyzer, {dir});
    const feed = frame => { analyzer.read = frame.read; recorder.frame(analyzer, {}); };
    feed(opening(1));
    if (reset === 'pause') analyzer.pause('capture unavailable');
    if (reset === 'configure') analyzer.configure({bb: 25});
    if (reset === 'blank') analyzer.analyze({width: 10, height: 10, data: new Uint8ClampedArray(400)});
    if (reset === 'none') analyzer.tracker.reset(); // normal new deal
    for (let i = 0; i < 3; i++) feed(reset === 'blank' ? opening(2) : fakeFrame({hand: 2, stack: 106}));
    recorder.flush();
    const lines = fs.readFileSync(file, 'utf8').trim().split('\n');
    if (reset !== 'none') return assertInterrupted(lines);
    const review = reviewSession(lines.join('\n'));
    assert.deepStrictEqual([review.hands[0].method, review.summary.net, review.summary.counted], ['exact', 6, 1]);
  });
}

test('a blind and a raise change the stack behind but preserve the opening balance', () => {
  const lines = record([fakeFrame({hand: 1, stack: 100}),
    ...[0, 0, 0, 0, 0, 0, 1, 8].map(heroBet => fakeFrame({hand: 2, stack: 100 - heroBet, heroBet})),
    ...Array(6).fill(92).map(stack => fakeFrame({hand: 3, stack}))]);
  const [a, b] = lines.map(x => JSON.parse(x));
  assert.deepStrictEqual([a.endStack, b.startStack, b.streets[0].bet, b.endStack], [100, 100, 8, 92]);
  assert.deepStrictEqual(reviewSession(lines.join('\n')).hands.slice(0, 2).map(r => r.net), [0, -8]);
});

test('a profitable fold needs checking even inside tolerance or above the pot', () => {
  const a = hand({folded: 0, inv: 0.5});
  for (const endStack of [100.25, 115]) {
    for (const r of [netOf([{...a, endStack}], 0), netOf([a, {...a, hand: a.hand + 1, startStack: endStack}], 0)]) {
      assert.deepStrictEqual([r.net, r.method, r.check], [null, 'needs-check', true]);
    }
  }
  assert.strictEqual(netOf([{...a, endStack: 99}], 0).net, -1);
  assert.strictEqual(netOf([hand({inv: 8, endStack: 91})], 0).net, -9);
});

test('profit methods: exact, stack-delta, action-based, estimated, and needs-check when the figures disagree', () => {
  const a = hand({inv: 8, startStack: 100, pot: 20}), b = hand({startStack: 92, pot: 20});
  assert.deepStrictEqual([netOf([{...a, endStack: 92}], 0).net, netOf([{...a, endStack: 92}], 0).method], [-8, 'exact']);
  assert.strictEqual(netOf([a, b], 0).method, 'stack-delta');
  const fold = {...a, folded: 0, lastStack: 92};
  assert.deepStrictEqual([netOf([fold], 0).net, netOf([fold], 0).method], [-8, 'action-based']);
  assert.strictEqual(netOf([hand({inv: 8, lastStack: 112, pot: 30})], 0).method, 'estimated');
  const won = netOf([{...a, endStack: 112}], 0);                // won the 20 pot after putting in 8: +12 fits
  assert.deepStrictEqual([won.net, won.method], [12, 'exact']);
  const odd = netOf([{...a, endStack: 85}], 0);                 // lost 15 after putting in 8: a misread or unseen chips
  assert.deepStrictEqual([odd.net, odd.method, odd.check], [null, 'needs-check', true]);
  const foldOdd = netOf([{...a, folded: 0, endStack: 100}], 0); // folded yet the stack did not move
  assert.strictEqual(foldOdd.method, 'needs-check');
  assert.match(netOf([hand({inv: 8}), hand({startStack: 300})], 0).why, /rebuy/);   // top-up detection kept
});

test('a hand dropped from the log does not move its profit onto the neighbour', () => {
  const h1 = hand({inv: 8, startStack: 100}), h2 = hand({startStack: 92}), h3 = hand({startStack: 92}), h4 = hand({startStack: 90});
  const r = netOf([h1, h3], 0);                                 // h2 (not logged) sat between them
  assert.notStrictEqual(r.method, 'stack-delta');
  assert.strictEqual(netOf([h1, h2], 0).method, 'stack-delta');
  assert.ok(h4 && h3.hand === h2.hand + 1);
});

/** Reviewed-row stand-in for grouping. */
const row = (o) => ({n: 1, t0: new Date(2026, 0, 5, 12).getTime(), position: 'BTN', net: 0, estimated: false, unit: 'BB', bb: null, vpip: false, pfr: false,
  threeBet: null, walk: false, session: 'aaaa', players: 6, check: false, ...o});

test('grouping by position: hands, hands won, profit in BB and chips, bb/100, totals equal the sum of rows', () => {
  const rows = [row({position: 'BTN', net: 10, vpip: true, pfr: true, bb: 20}), row({position: 'BTN', net: -4, vpip: true, bb: 20}), row({position: 'HJ', net: 6, bb: 20}),
    row({position: 'UTG+1', net: -2, bb: 20}), row({position: null, net: null, vpip: null, pfr: null}), row({position: 'BB', net: 0, walk: true, vpip: null, pfr: null, bb: 20})];
  const {groups, total} = groupRows(rows, 'position');
  assert.deepStrictEqual(groups.map((g) => g.key), ['BTN', 'CO', 'MP', 'EP', 'SB', 'BB', 'unknown']);
  const btn = groups[0];
  assert.deepStrictEqual([btn.hands, btn.won, btn.counted, btn.profitBB, btn.profitChips, btn.bb100, btn.vpipPct, btn.pfrPct], [2, 1, 2, 6, 120, 300, 100, 50]);
  assert.strictEqual(groups[1].hands, 0);                          // CO is listed even without hands
  assert.strictEqual(groups[2].profitBB, 6);                       // HJ counts as MP
  assert.strictEqual(groups[3].profitBB, -2);                      // UTG+1 counts as EP
  assert.strictEqual(groups.find((g) => g.key === 'unknown').profitBB, null);   // nothing counted: unknown, not 0
  assert.strictEqual(total.profitBB, groups.reduce((a, g) => a + (g.profitBB || 0), 0));
  assert.strictEqual(total.hands, 6);
});

test('chips logs without the BB size show unknown, never 0, in BB and bb/100', () => {
  const {total} = groupRows([row({unit: 'chips', net: 500}), row({unit: 'chips', net: -100})], 'position');
  assert.deepStrictEqual([total.profitChips, total.profitBB, total.bb100], [400, null, null]);
  const html = htmlReport(reviewSession(JSON.stringify(hand({inv: 5, unit: 'chips', startStack: 1000, lastStack: 995, folded: 0}))), 'x');
  assert.match(html, /unknown/);
  assert.doesNotMatch(html.replace(/<(script|style)[\s\S]*?<\/\1>/g, ''), /NaN|undefined/);
});

test('estimated results stay out unless asked for, and are flagged', () => {
  const rows = [row({net: 5}), row({net: 8, estimated: true})];
  const off = groupRows(rows, 'position').total, on = groupRows(rows, 'position', {estimated: true}).total;
  assert.deepStrictEqual([off.profitBB, off.estimated, off.estimatedUsed], [5, 1, false]);
  assert.deepStrictEqual([on.profitBB, on.estimated, on.estimatedUsed], [13, 1, true]);
  assert.match(tableHtml(groupRows(rows, 'position', {estimated: true}), 'position', false, 'Position'), /<span class="muted" title="1 result\(s\) estimated/);
  assert.doesNotMatch(tableHtml(groupRows(rows, 'position'), 'position', false, 'Position'), /\+5<span/);
  assert.strictEqual(cumulative(rows).length, 1);
  assert.strictEqual(cumulative(rows, {estimated: true}).at(-1).cum, 13);
});

test('summary, CLI and Hands distinguish exclusions from a counted break-even result', () => {
  const estimate = hand({lastStack: 94, shown: [{seat: 1, cards: 'QsQh'}]});
  const review = reviewSession([hand({startStack: null}), hand({folded: 0, endStack: 100.25}), estimate].map(h => JSON.stringify(h)).join('\n'));
  const s = review.summary;
  assert.deepStrictEqual([s.net, s.byPosition.CO.net, s.counted, s.estimated, s.needsCheck], [null, null, 0, 1, 1]);
  assert.deepStrictEqual([s.biggestLosses, s.showdownLosses], [[], []]);
  assert.strictEqual(groupRows(review.hands, 'position').total.net, null);
  const cli = textSummary(review, 'x'), html = htmlReport(review, 'x');
  for (const output of [cli, html]) assert.match(output, /1 estimated, 1 need checking, 1 unavailable/);
  assert.match(cli, /Net: unavailable/);
  assert.match(html, /No counted results to rank/);
  assert.match(html, /-6 BB<\/span><span class="muted">\* estimated/);
  assert.doesNotMatch(html, /<h2>Biggest losses/);
  const zero = reviewSession(JSON.stringify(hand({endStack: 100})));
  assert.strictEqual(zero.summary.net, 0);
  assert.match(textSummary(zero, 'x'), /Net: 0 BB/);
});

test('mixed results have units per hand and no combined net or ranking', () => {
  const review = reviewSession([hand({endStack: 104}), hand({unit: 'chips', inv: 8, endStack: 92})].map(h => JSON.stringify(h)).join('\n'));
  const s = review.summary;
  assert.deepStrictEqual([s.unit, s.net, s.bb100, s.byPosition.CO.net, s.biggestWins, s.biggestLosses], ['mixed', null, null, null, [], []]);
  assert.strictEqual(groupRows(review.hands, 'position').total.net, null);
  assert.deepStrictEqual(cumulative(review.hands), []);
  const html = htmlReport(review, 'x'), cli = textSummary(review, 'x');
  assert.match(cli, /Net: unavailable \(mixed units\)/);
  for (const output of [cli, html]) {
    assert.match(output, /not ranked across units/);
    assert.doesNotMatch(output, /Biggest losses|Biggest wins|Net mixed/);
  }
  const table = html.split('id="hands-table"')[1].split('</table>')[0];
  assert.match(table, /\+4 BB/);
  assert.match(table, /-8 chips/);
});

test('grouping by session and by date; needs-check hands are counted, not summed', () => {
  const d = (day) => new Date(2026, 0, day, 12).getTime();
  const rows = [row({session: 'b', t0: d(6), net: 1}), row({session: 'a', t0: d(5), net: 2}), row({session: 'a', t0: d(5), net: null, check: true})];
  assert.deepStrictEqual(groupRows(rows, 'session').groups.map((g) => [g.key, g.hands, g.profitBB]), [['a', 2, 2], ['b', 1, 1]]);
  assert.deepStrictEqual(groupRows(rows, 'date').groups.map((g) => g.key), ['2026-01-05', '2026-01-06']);
  assert.strictEqual(groupRows(rows, 'position').total.needsCheck, 1);
});

test('cumulative series covers the hands with a result and ends at the net', () => {
  const rows = [row({net: 3}), row({net: null}), row({net: -1}), row({net: 4})];
  const pts = cumulative(rows);
  assert.deepStrictEqual(pts.map((p) => p.cum), [3, 2, 6]);
  assert.strictEqual(groupRows(rows, 'position').total.profitBB, 6);
});

test('the report page has the rail, filters and segmented controls, no brand, no NaN', () => {
  const hs = [hand({inv: 8, startStack: 100, t1: 10}), hand({startStack: 92, t0: 20, t1: 30, position: {name: 'BB', fromButton: true}}), hand({startStack: 95, t0: 40, t1: 50})];
  const html = htmlReport(reviewSession(hs.map((x) => JSON.stringify(x)).join('\n')), 'x.jsonl');
  for (const needle of ['class="rail"', 'id="fpanel"', 'data-by="position"', 'data-by="session"', 'data-by="date"', 'data-adv="1"', 'Cumulative profit', 'Hands won', 'bb/100', 'VPIP']) assert.ok(html.includes(needle), needle);
  assert.doesNotMatch(html.replace(/<(script|style)[\s\S]*?<\/\1>/g, ''), /pokertracker|holdem manager|NaN|undefined/i);
});

// ---- opponents view ------------------------------------------------------------------------------------------------

const {aggregateOpp, sortOpp, oppTableHtml, oppDetailHtml} = require('../tools/session-review/render.js');
const ORow = (o) => ({id: 'p1', uid: 'u', t0: 1000, players: 6, bb: null, pos: 'BTN', line: 'open', cls: null, shown: null, fixed: false,
  v: [[1, 1, 0], [0, 1, 0], [0, 0, 0], [0, 0, 0], [0, 0, 0]], ...o});

test('opponent rows aggregate per player; percentages need 20 opportunities; unknown is never 0', () => {
  const rows = [...Array.from({length: 20}, (_, i) => ORow({id: 'a', t0: i, v: [[i < 5 ? 1 : 0, 1, 0], [0, 1, 0], [0, 0, 1], [0, 0, 0], [0, 0, 0]]})),
    ORow({id: 'b', line: 'walk'}), ORow({id: 'b', cls: 'AKs', shown: 'AsKs', fixed: true})];
  const [a, b] = aggregateOpp(rows);
  assert.deepStrictEqual([a.hands, a.stats.vpip.n, a.stats.vpip.opp, a.stats.vpip.pct, a.sample], [20, 5, 20, 25, 'medium']);
  assert.strictEqual(a.stats.threeBet.pct, null);                  // no opportunity: unknown
  assert.strictEqual(a.stats.threeBet.unknown, 20);
  assert.deepStrictEqual([b.hands, b.walks, b.showdowns, b.fixed, b.stats.vpip.pct, b.sample], [2, 1, 1, 1, null, 'small']);
  const html = oppTableHtml([a, b], {key: 'hands', dir: -1}, {b: {manual: true, verify: 'due · 15 completed hands'}});
  assert.match(html, /25%/);
  assert.match(html, /5\/20/);                                      // numerator/denominator under the figure
  assert.match(html, /unknown/);
  assert.match(html, /1 fixed · snapshot/);
  assert.match(html, /title="due · 15 completed hands"/);
  assert.doesNotMatch(html, /NaN|undefined/);
});

test('opponent sorting: by stat or text, both ways, unknown always last, ties stable by id', () => {
  const mk = (id, n, opp) => aggregateOpp([ORow({id, v: [[n, opp, 0], [0, 0, 0], [0, 0, 0], [0, 0, 0], [0, 0, 0]]})])[0];
  const list = [mk('c', 1, 4), mk('a', 3, 4), mk('u', 0, 0), mk('b', 1, 4)];
  assert.deepStrictEqual(sortOpp(list, 'vpip', -1).map((g) => g.id), ['a', 'b', 'c', 'u']);
  assert.deepStrictEqual(sortOpp(list, 'vpip', 1).map((g) => g.id), ['b', 'c', 'a', 'u']);
  assert.deepStrictEqual(sortOpp(list, 'id', 1).map((g) => g.id), ['a', 'b', 'c', 'u']);
  assert.deepStrictEqual(sortOpp(list, 'id', -1).map((g) => g.id), ['u', 'c', 'b', 'a']);
  assert.deepStrictEqual(list.map((g) => g.id), ['c', 'a', 'u', 'b']);   // input untouched
  assert.match(oppTableHtml(sortOpp(list, 'vpip', 1), {key: 'vpip', dir: 1}, {}), /aria-sort="ascending"/);
});

test('opponent filters reuse table size and date; detail groups shown hands by type and lists lines', () => {
  const d = (day) => new Date(2026, 0, day, 12).getTime();
  const rows = [ORow({id: 'a', t0: d(5), players: 6, cls: 'AKs', shown: 'AsKs'}), ORow({id: 'a', t0: d(6), players: 6, cls: 'AKs', shown: 'AhKh', line: '3bet', pos: 'CO'}),
    ORow({id: 'a', t0: d(7), players: 9}), ORow({id: 'a', t0: d(5), players: 6, cls: '77', shown: '7c7d'})];
  assert.strictEqual(aggregateOpp(filterRows(rows, {size: 6}))[0].hands, 3);
  assert.strictEqual(aggregateOpp(filterRows(rows, {from: '2026-01-06'}))[0].hands, 2);
  const g = aggregateOpp(filterRows(rows, {size: 6}))[0];
  const html = oppDetailHtml(g, {});
  assert.match(html, /<b>AKs<\/b> ×2[^]*As Ks[^]*Ah Kh/);
  assert.match(html, /<b>77<\/b> ×1/);
  assert.match(html, /CO · 3bet/);
  assert.match(html, /Fold to 3-bet<\/th><td><span class="muted">unknown \(not recorded\)/);
  assert.match(html, /data-close/);
  assert.doesNotMatch(oppDetailHtml(aggregateOpp([ORow({id: '<img onerror=x>'})])[0], {}), /<img/);
});

test('the report has the four rail views, an opponents table with sortable headers and the manual controls per player', () => {
  const h = hand({inv: 8, startStack: 100, opp: [], uid: 'u1', t0: 5});
  const review = reviewSession(JSON.stringify(h));
  review.opponents = [{id: 'p1', hands: 1, walks: 0, lines: new Map(), stats: {}, since: 0}];
  review.opponentRows = [ORowFull()];
  review.scope = 'session'; review.every = 15; review.target = '/tmp/x.jsonl';
  const html = htmlReport(review, 'x');
  for (const v of ['overview', 'positions', 'opponents', 'hands']) assert.ok(html.includes(`data-view="${v}"`), v);
  assert.match(html, /data-sort="vpip"/);
  assert.match(html, /<template id="opp-tpl-0">[^]*Edit or clear session snapshot/);
  assert.match(html, /<section class="card detail" id="opp-detail"/);
  assert.match(htmlReport(reviewSession(JSON.stringify(hand())), 'x'), /Opponent actions not recorded in this log/);
});
function ORowFull() { return {id: 'p1', uid: 'u1', t0: 5, players: 6, pos: 'BTN', line: 'open', cls: null, shown: null, revision: 0, stats: {vpip: {n: 1, opp: 1, unknown: 0}, pfr: {n: 0, opp: 1, unknown: 0}, threeBet: {n: 0, opp: 0, unknown: 0}, cbet: {n: 0, opp: 0, unknown: 0}, af: {n: 0, opp: 0, unknown: 0}}}; }

test('opponent sorting: Unattributed and unknown last both ways; Showdowns sorts on distinct values', () => {
  const sd = (id, n) => aggregateOpp(Array.from({length: n || 1}, (_, i) => ORow({id, cls: i < n ? 'AKs' : null, shown: 'AsKs'})))[0];
  const list = [sd('', 3), sd('b', 2), sd('c', 5), sd('a', 1)];
  assert.deepStrictEqual(sortOpp(list, 'id', 1).map((g) => g.id), ['a', 'b', 'c', '']);
  assert.deepStrictEqual(sortOpp(list, 'id', -1).map((g) => g.id), ['c', 'b', 'a', '']);
  assert.deepStrictEqual(list.map((g) => g.showdowns), [3, 2, 5, 1]);
  assert.deepStrictEqual(sortOpp(list, 'showdowns', -1).map((g) => g.showdowns), [5, 3, 2, 1]);
  assert.deepStrictEqual(sortOpp(list, 'showdowns', 1).map((g) => g.showdowns), [1, 2, 3, 5]);
  const html = oppTableHtml(sortOpp(list, 'showdowns', 1), {key: 'showdowns', dir: 1}, {});
  assert.deepStrictEqual([...html.matchAll(/data-opp="([^"]*)"/g)].map((m) => m[1]), ['a', 'b', '', 'c']);   // 1, 2, 3, 5 showdowns
  assert.match(html, /aria-sort="ascending"[^>]*><button[^>]*data-sort="showdowns"/);
  for (const k of ['id', 'hands', 'vpip', 'pfr', 'threeBet', 'cbet', 'showdowns', 'sample']) assert.match(html, new RegExp('data-sort="' + k + '"'));
  assert.doesNotMatch(html, /data-sort="(manual|verify|fold)/i);   // status markers and an unrecorded stat: not sortable by design
});

// ---- review follow-ups: units in the plot, filter panel, Unattributed, dropped hands ---------------------------------

const {chartSvg} = require('../tools/session-review/render.js');

test('a cumulative plot is drawn for one unit and replaced by a message when BB and chip results mix', () => {
  const pts = [{n: 1, cum: 2}, {n: 2, cum: -1}];
  assert.match(chartSvg(pts, 'BB'), /<svg class="chart"[^>]*Cumulative profit in BB/);
  assert.match(chartSvg(pts, 'chips'), /<svg class="chart"[^>]*Cumulative profit in chips/);
  const mixed = chartSvg(pts, 'mixed');
  assert.doesNotMatch(mixed, /<svg/);
  assert.match(mixed, /different units/);
  const log = (unit, o) => JSON.stringify(hand({inv: 8, startStack: 100, endStack: 92, unit, ...o}));
  const page = (...lines) => htmlReport(reviewSession(lines.join('\n')), 'x').split('id="chart"')[1].split('</section>')[0];
  const one = page(log('BB'), log('BB'));
  assert.match(one, /<svg class="chart"/);
  assert.match(one, /Values as a table/);
  const mix = page(log('BB'), log('chips'));
  assert.doesNotMatch(mix, /<svg/);
  assert.match(mix, /different units/);
  assert.doesNotMatch(mix, /Values as a table/);
});

test('filter panel: Clear keeps the disabled fields, filter buttons are 44px, Unattributed gets no manual controls', () => {
  const html = htmlReport(Object.assign(reviewSession(JSON.stringify(hand({inv: 8}))), {
    opponents: [{id: null, hands: 1, walks: 0, lines: new Map(), stats: {}, since: 0}, {id: 'p1', hands: 1, walks: 0, lines: new Map(), stats: {}, since: 0}],
    opponentRows: [{...ORowFull(), id: null}, ORowFull()], scope: 'session', every: 15, target: '/tmp/x.jsonl'}), 'x');
  assert.match(html, /<select disabled aria-label="Player">/);
  assert.match(html, /if \(x\.disabled\) return;/);
  assert.match(html, /\.filters button\{[^}]*min-height:44px/);
  assert.doesNotMatch(html, /<template id="opp-tpl-0">/);          // Unattributed
  assert.match(html, /<template id="opp-tpl-1">[^]*Edit or clear session snapshot/);
  assert.deepStrictEqual(JSON.parse(html.match(/id="ometa">([^<]*)</)[1]), {p1: {tpl: 1, manual: false, verify: null}});
  assert.doesNotMatch(html, /No manual controls/);
});

test('a hand dropped from the log: the previous result is estimated from its last stack, the surviving pair still chains', () => {
  const h1 = hand({inv: 8, startStack: 100, lastStack: 92, t1: 1000}), h2 = hand({startStack: 92, t0: 2000, t1: 3000}), h3 = hand({startStack: 95, lastStack: 100, t0: 4000, t1: 5000});
  [h1.hand, h2.hand, h3.hand] = [10, 12, 13];                       // the log lacks hand 11
  const first = netOf([h1, h2], 0);
  assert.deepStrictEqual([first.net, first.method, first.estimated], [-8, 'estimated', true]);
  assert.match(first.why, /next hand missing from the log/);
  const second = netOf([h1, h2, h3], 1);
  assert.deepStrictEqual([second.method, second.net], ['stack-delta', 3]);
  const review = reviewSession([h1, h2, h3].map((x) => JSON.stringify(x)).join('\n')).hands;
  assert.deepStrictEqual(review.map((r) => [r.method, r.net]), [['estimated', -8], ['stack-delta', 3], ['estimated', 5]]);
  assert.notStrictEqual(review[0].method, 'stack-delta');
});

test('the rendered observed row carries this player\'s own counts, hands and sample badge', () => {
  const review = Object.assign(reviewSession(JSON.stringify(hand({inv: 8}))), {
    opponents: [{id: 'p1', hands: 1, walks: 0, lines: new Map(), stats: {}, since: 0}], opponentRows: [ORowFull()], scope: 'session', every: 15, target: '/tmp/x.jsonl'});
  const row = htmlReport(review, 'x').match(/<tr class="orow"[^>]*data-opp="p1"[\s\S]*?<\/tr>/)[0];
  const cells = [...row.matchAll(/<(?:td|th)\b[^>]*>([\s\S]*?)<\/(?:td|th)>/g)].map((m) => m[1].replace(/<div/g, ' <div').replace(/<[^>]*>/g, '').trim());
  assert.deepStrictEqual(cells.slice(0, 5), ['p1', '1', '1/1 1/1', '0/1 0/1', 'unknown']);        // id, hands, VPIP, PFR (figure + n/d line), 3-bet
  assert.match(row, /class="badge small"/);
});

test('a fold is minus the chips put in even when the stack reads are unusable; reached is where the hero stopped', () => {
  const faced = [0, 1, 2, 3].map(i => ({bet: i ? 0 : 3, raised: false, faced: i ? 0 : 9, advice: null}));
  const folded = hand({folded: 0, streets: faced, street: 3, boardSeen: 5, board: ['2d', '9h', '5c', 'Ts', '3s'].map(card => ({card})), startUncertain: true, endUncertain: true});
  const r = reviewSession(JSON.stringify(folded)).hands[0];
  assert.deepStrictEqual([r.net, r.method, r.reached], [-3, 'action-based', 'preflop']);
  const streets = [0, 1, 2, 3].map(i => ({bet: 0, raised: false, faced: i ? 0 : 3, advice: null}));
  const blind = hand({folded: 0, streets, position: {name: 'BB', fromButton: true}, endUncertain: true});
  const b = reviewSession(JSON.stringify(blind)).hands[0];
  assert.deepStrictEqual([b.net, b.estimated], [-1, true], 'a blind folded before its chips were seen is flagged: antes and straddles unknown');
  const unknown = hand({folded: 0, streets, position: null, endUncertain: true});
  assert.strictEqual(reviewSession(JSON.stringify(unknown)).hands[0].net, null, 'no chips seen and no position: not guessed');
});

test('a fold with chips in front on a later street was not a fold, and a legacy ghost row is dropped', () => {
  const played = hand({folded: 0, endUncertain: true, streets: [0, 1, 2, 3].map(i => ({bet: i === 2 ? 1.2 : 1, raised: false, faced: 0, advice: null}))});
  const ghost = hand({startStack: null, hole: {card: played.hole.card, n: 1, of: 1}});
  const out = reviewSession([played, ghost].map(h => JSON.stringify(h)).join('\n'));
  assert.strictEqual(out.hands.length, 1);
  assert.strictEqual(out.hands[0].folded, null);
});

test('a fold that faced nothing and put nothing in, with unusable stacks, is not booked as a loss', () => {
  const checked = hand({folded: 0, street: 3, endUncertain: true, position: {name: 'BB', fromButton: true}}); // checked down, then won
  const r = reviewSession(JSON.stringify(checked)).hands[0];
  assert.deepStrictEqual([r.net, r.method, r.check], [null, 'needs-check', true]);
});

test('a deal the recorder split in two is joined into one hand, and a new deal with other cards is not', () => {
  const b = (s) => s.split(' ').map((card) => ({card}));
  const first = hand({hole: {card: 'Jc5c', n: 10, of: 10}, t0: 0, t1: 5000, street: 0, startStack: 179.6, lastStack: 177.1, inv: 2.5,
    position: {name: 'BB', fromButton: true}});
  const rest = hand({hole: {card: 'Jc5c', n: 23, of: 23}, t0: 7000, t1: 18000, street: 2, board: b('2d 8s 3s Tc'), boardSeen: 4,
    startStack: null, lastStack: 177.1, fromDeal: false, folded: 2, position: null,
    streets: [0, 1, 2, 3].map((i) => ({bet: 0, raised: false, faced: i === 2 ? 3 : 0, advice: null}))});
  const next = hand({hole: {card: '9h9d', n: 5, of: 5}, t0: 20000, t1: 30000, startStack: 177.1});
  const {hands} = parseLog([first, rest, next].map((h) => JSON.stringify(h)).join('\n'));
  assert.strictEqual(hands.length, 2);
  assert.deepStrictEqual([hands[0].street, hands[0].folded, hands[0].board.filter(Boolean).length, hands[0].joined], [2, 2, 4, 1]);
  const out = reviewSession([first, rest, next].map((h) => JSON.stringify(h)).join('\n'));
  assert.strictEqual(out.joined, 1);
  assert.strictEqual(out.hands[0].net, -2.5);
  assert.strictEqual(out.hands[0].position, 'BB');
  assert.match(textSummary(out), /1 part\(s\) of hands the recorder split in two were joined/);
  // the same cards much later, or a board read differently, stay separate hands
  const later = {...rest, uid: 'x1', t0: 5000 + 91 * 1000, t1: 5000 + 100 * 1000};
  const otherBoard = {...rest, uid: 'x2', board: b('As Ks Qs')};
  assert.strictEqual(parseLog([first, later].map((h) => JSON.stringify(h)).join('\n')).hands.length, 2);
  assert.strictEqual(parseLog([{...first, board: b('2d 8c 3s'), street: 1}, otherBoard].map((h) => JSON.stringify(h)).join('\n')).hands.length, 2);
});

test('a win is kept when card-less tracker resets sit between the hand and the settled stack', () => {
  const lines = record([
    fakeFrame({hand: 1, stack: 100}), fakeFrame({hand: 1, stack: 92, heroBet: 8, pot: 20}),
    ...[92, 92].map(stack => fakeFrame({hand: 2, stack, hole: ''})), // award animation: board cleared, stack not yet paid
    fakeFrame({hand: 3, stack: 92, hole: ''}),
    ...[104, 104, 104, 104].map(stack => fakeFrame({hand: 4, stack})),
  ]);
  const a = JSON.parse(lines[0]);
  assert.deepStrictEqual([a.endStack, a.endChecked, a.endUncertain], [104, true, undefined]);
  const review = reviewSession(lines.join('\n'));
  assert.deepStrictEqual([review.hands[0].method, review.hands[0].net], ['exact', 4]);
  assert.strictEqual(review.summary.won, 1);
});

/** Hand 1 puts `bet` in against a `pot` (stack 100 -> 100 - bet), then `after` frames follow as later tracker hands. */
function payout({bet = 8, pot = 20, after}) {
  const lines = record([fakeFrame({hand: 1, stack: 100}), fakeFrame({hand: 1, stack: 100 - bet, heroBet: bet, pot}), ...after]);
  return {a: JSON.parse(lines[0]), review: reviewSession(lines.join('\n'))};
}
const reads = (hand, stacks, o = {}) => stacks.map(stack => fakeFrame({hand, stack, ...o}));

test('the pre-award stack held for 4 frames is not booked; the payout after it is', () => {
  const {a, review} = payout({after: [...reads(2, [92, 92, 92, 92]), ...reads(2, [104, 104, 104])]});
  assert.deepStrictEqual([a.endStack, review.hands[0].net], [104, 4]);
  assert.strictEqual(review.summary.won, 1);
});

test('a loss, a split pot and an all-in showdown win settle to the right net', () => {
  assert.strictEqual(payout({after: reads(2, Array(6).fill(92))}).review.hands[0].net, -8);
  assert.strictEqual(payout({after: reads(2, [102, 102, 102])}).review.hands[0].net, 2); // split: half of the 20 pot
  const lines = record([fakeFrame({hand: 1, stack: 100}), fakeFrame({hand: 1, stack: 0, heroBet: 100, pot: 200}), ...reads(2, [200, 200, 200])]);
  const won = reviewSession(lines.join('\n')).hands[0];
  assert.deepStrictEqual([won.method, won.net], ['exact', 100]);
});

test('a fold stays minus the chips put in', () => {
  const lines = record([fakeFrame({hand: 1, stack: 100}), fakeFrame({hand: 1, stack: 99, heroBet: 1, folded: true}), ...reads(2, [99, 99, 99])]);
  assert.strictEqual(reviewSession(lines.join('\n')).hands[0].net, -1);
});

test('a card-less reset where the hero put chips in is a real deal and is not swallowed', () => {
  const {a} = payout({after: [...reads(2, [99, 99], {hole: '', heroBet: 1}), ...reads(3, [104, 104, 104])]});
  assert.deepStrictEqual([a.endStack, a.endUncertain], [null, true]); // hand A is not settled against hand C's stack
});

test('a payout that arrives after the third card-less reset still settles the hand', () => {
  const {a, review} = payout({after: [...reads(2, [92, 92], {hole: ''}), ...reads(3, [92, 92], {hole: ''}), ...reads(4, [92, 92], {hole: ''}), ...reads(5, [92, 104, 104, 104])]});
  assert.deepStrictEqual([a.endStack, review.hands[0].net], [104, 4]);
});
