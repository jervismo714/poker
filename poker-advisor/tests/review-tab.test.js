const test = require('node:test');
const assert = require('node:assert');
const http = require('http');
const C = require('../src/core.js');
const {OpponentProfiler} = require('../tools/mirror-advisor/lib/profiler.js');
const {startServer} = require('../tools/mirror-advisor/lib/server.js');

test('button opens a narrower range than the old 45%', () => assert.strictEqual(C.OPEN_PCT[2], 40));

test('a typed VPIP/PFR overrides the counted one, is trusted at once, and can be cleared', () => {
  const p = new OpponentProfiler();
  p.setOverride(0.5, 0.5, {vpip: 30, pfr: null});
  assert.deepStrictEqual(p.statsAt([{x: 0.2, y: 0.2}]), [null], 'an unedited, unseen seat gains no profile');
  let [st] = p.statsAt([{x: 0.5, y: 0.5}]);
  assert.deepStrictEqual([st.vpip, st.pfr, st.edited, st.reliable], [30, null, true, true]);
  p.setOverride(0.5, 0.5, {pfr: 20}); // touching PFR leaves the VPIP edit alone
  [st] = p.statsAt([{x: 0.5, y: 0.5}]);
  assert.deepStrictEqual([st.vpip, st.pfr], [30, 20]);
  p.setOverride(0.5, 0.5, {vpip: null, pfr: null});
  [st] = p.statsAt([{x: 0.5, y: 0.5}]);
  assert.deepStrictEqual([st.edited, st.reliable], [false, false]);
  assert.deepStrictEqual([st.vpip, st.pfr, st.hands, st.raw.vpip, st.raw.pfr], [null, null, 0, 0, 0], 'clearing the edit restores the unedited profile');
  p.setOverride(0.6, 0.6, {vpip: 40}); // the untouched PFR stays counted, not frozen
  assert.strictEqual(p.seats.find((s) => s.override).override.pfr, null);
  assert.throws(() => p.setOverride(0.5, 0.5, {vpip: 140}));
});

test('GET /review summarises the session log', async () => {
  const port = 40000 + Math.floor(Math.random() * 20000);
  const hand = {v: 1, uid: 'a1', hand: 1, t0: 1000, t1: 2000, hole: {card: 'AsKd'}, board: [], boardSeen: 0, street: 0, streets: [{observed: true, bet: 3, raised: false, faced: 0, advice: null}],
    unit: 'BB', startStack: 100, lastStack: 97, pot: 3, players: 2, shown: [], opp: [], position: null, complete: true};
  const next = {...hand, uid: 'a2', hand: 2, streets: [{...hand.streets[0], bet: 0}], t0: 3000, t1: 4000, startStack: 97, lastStack: 97};
  const text = [hand, next].map((h) => JSON.stringify(h)).join('\n');
  const {server} = await startServer({state: null, settings: {}}, port, () => text);
  const body = await new Promise((ok) => http.get({port, path: '/review', headers: {host: `127.0.0.1:${port}`}}, (r) => { let d = ''; r.on('data', (c) => (d += c)); r.on('end', () => ok(d)); }));
  server.close();
  const out = JSON.parse(body);
  assert.strictEqual(out.summary.hands, 2);
  assert.strictEqual(out.summary.net, -3);
  assert.strictEqual(out.recent.length, 2);
});

test('showdown cards are recorded even when the seat name was never read', () => {
  const {HandRecorder} = require('../tools/mirror-advisor/lib/recorder.js');
  const lines = [];
  const rec = new HandRecorder({write: (l) => lines.push(l), readReveal: () => 'QhQd'});
  const c = (s) => ({rank: s[0], suit: s[1]});
  const frame = (hasCards) => ({tracker: {hands: 1}, state: {}, read: {
    cards: {hole: [c('As'), c('Kd')], board: ['2d', '9h', '5c', 'Ts', '3s'].map(c)}, amounts: {hero: {value: 100, unit: 'BB'}, pot: {value: 5, unit: 'BB'}},
    seats: [{hero: true, bet: 0}, {hero: false, hasCards, x: 0.2, y: 0.4, plate: {}}], actions: [null, {action: 'in'}], folded: false}});
  [frame(true), frame(false), frame(false)].forEach((f) => rec.frame(f, {}));
  rec.flush(true);
  assert.deepStrictEqual(JSON.parse(lines[0]).shown.map((s) => s.cards), ['QhQd']);
});

test('GET /review leaves out complete:false hands', async () => {
  const port = 40000 + Math.floor(Math.random() * 20000);
  const h = {v: 1, uid: 'c1', hand: 1, t0: 1, t1: 2, hole: {card: 'AsKd', n: 3}, board: [], boardSeen: 0, street: 0, streets: [{observed: true, bet: 1, raised: false, faced: 0, advice: null}], unit: 'BB', startStack: 100, lastStack: 99};
  const text = [{...h, complete: false}, {...h, uid: 'c2', hand: 2, complete: true}].map((x) => JSON.stringify(x)).join('\n');
  const {server} = await startServer({state: null, settings: {}}, port, () => text);
  const body = await new Promise((ok) => http.get({port, path: '/review', headers: {host: `127.0.0.1:${port}`}}, (r) => { let d = ''; r.on('data', (c) => (d += c)); r.on('end', () => ok(d)); }));
  server.close();
  assert.strictEqual(JSON.parse(body).summary.hands, 1);
});

test('a brief same-cards tracker reset is not logged as a hand and the real hand still settles', () => {
  const {HandRecorder} = require('../tools/mirror-advisor/lib/recorder.js');
  const lines = [];
  const rec = new HandRecorder({write: (l) => lines.push(JSON.parse(l))});
  const c = (s) => ({rank: s[0], suit: s[1]});
  const frame = (id, cards, stack) => ({tracker: {hands: id}, state: {}, read: {
    cards: {hole: cards.map(c), board: []}, amounts: {hero: {value: stack, unit: 'BB'}, pot: {value: 1, unit: 'BB'}},
    seats: [{hero: true, bet: 0}, {hero: false, hasCards: true, x: 0.2, y: 0.4, bet: 4}], actions: [null, {action: 'in'}], folded: false}});
  const play = (id, cards, stack, n) => { for (let i = 0; i < n; i++) rec.frame(frame(id, cards, stack), null); };
  play(1, ['As', 'Kd'], 50, 5);
  play(2, ['As', 'Kd'], 49, 1); // ghost: same cards, one frame
  play(3, ['2c', '7h'], 48, 6); // the real next deal, settled stack
  rec.flush(false);
  assert.deepStrictEqual(lines.map((l) => l.hand), [1, 3]);
  assert.strictEqual(lines[0].endStack, 48);
});

function recorderRun() {
  const {HandRecorder} = require('../tools/mirror-advisor/lib/recorder.js');
  const lines = [];
  const rec = new HandRecorder({write: (l) => lines.push(JSON.parse(l))});
  const c = (s) => ({rank: s[0], suit: s[1]});
  const frame = (id, cards, stack, bet = 0) => ({tracker: {hands: id}, state: {}, read: {
    cards: {hole: cards.map(c), board: []}, amounts: {hero: {value: stack, unit: 'BB'}, pot: {value: 1, unit: 'BB'}},
    seats: [{hero: true, bet}, {hero: false, hasCards: true, x: 0.2, y: 0.4, bet: 4}], actions: [null, {action: 'in'}], folded: false}});
  const play = (id, cards, stack, n, bet) => { for (let i = 0; i < n; i++) rec.frame(frame(id, cards, stack, bet), null); };
  return {lines, rec, play};
}

test('a 3-frame ghost with a stable stack does not settle the previous hand', () => {
  const {lines, rec, play} = recorderRun();
  play(1, ['As', 'Kd'], 50, 5);
  play(2, ['As', 'Kd'], 49, 3);
  play(3, ['2c', '7h'], 48, 6);
  rec.flush(false);
  assert.deepStrictEqual(lines.map((l) => l.hand), [1, 3]);
  assert.strictEqual(lines[0].endStack, 48);
});

test('a split pot: the hand ends on the returned stack, net zero', () => {
  const {lines, rec, play} = recorderRun();
  play(1, ['As', 'Kd'], 90, 5, 10); // 100 - 10 in front
  play(2, ['2c', '7h'], 100, 6);    // pot chopped: back to 100
  rec.flush(false);
  assert.deepStrictEqual([lines[0].startStack, lines[0].endStack], [100, 100]);
});

test('the same cards dealt twice in a row are two hands when the second is seen from the deal', () => {
  const {lines, rec, play} = recorderRun();
  play(1, ['As', 'Kd'], 50, 5);
  play(2, ['As', 'Kd'], 50, 6);
  rec.flush(false);
  assert.deepStrictEqual(lines.map((l) => l.hand), [1, 2]);
});

test('a long same-cards reset with no stack read is a ghost, not a hand', () => {
  const {lines, rec, play} = recorderRun();
  play(1, ['As', 'Kd'], 50, 5);
  play(2, ['As', 'Kd'], null, 15); // 15 frames, never a stack
  play(3, ['2c', '7h'], 48, 6);
  rec.flush(false);
  assert.deepStrictEqual(lines.map((l) => l.hand), [1, 3]);
});

test('a fold read before the hero acts on a later street is withdrawn', () => {
  const {lines, rec} = recorderRun();
  const c = (s) => ({rank: s[0], suit: s[1]});
  const f = (folded, bet, board) => rec.frame({tracker: {hands: 1}, state: {}, read: {
    cards: {hole: [c('As'), c('Kd')], board: board.map(c)}, amounts: {hero: {value: 50, unit: 'BB'}, pot: {value: 5, unit: 'BB'}},
    seats: [{hero: true, bet}, {hero: false, hasCards: true, x: 0.2, y: 0.4, bet: 0}], actions: [null, {action: 'in'}], folded}}, null);
  f(true, 0, []); // cards unread for a moment
  f(false, 0, ['2d', '9h', '5c']);
  f(false, 3, ['2d', '9h', '5c']); // chips in front on the flop
  rec.flush(false);
  assert.strictEqual(lines[0].folded, null);
});
