const test = require('node:test');
const assert = require('node:assert/strict');
const {startServer} = require('../tools/mirror-advisor/lib/server.js');
const {OpponentProfiler} = require('../tools/mirror-advisor/lib/profiler.js');
const {HandRecorder, attachRecorder} = require('../tools/mirror-advisor/lib/recorder.js');

// Clockwise: hero (button), small blind, big blind, cutoff. Same deal over many scans.
function deal(frames) {
  let hand;
  const rec = new HandRecorder({write: line => { hand = JSON.parse(line); }});
  for (const [bets, folded = [], flop = false, stacks = []] of frames) {
    const seats = [[.5,.9], [.15,.45], [.5,.1], [.85,.45]].map(([x,y], i) => ({
      x, y, hero: !i, bet: bets[i], stack: stacks[i], dealer: !i, hasCards: !folded.includes(i), name: {sig: 'test'},
    }));
    rec.frame({tracker: {hands: 1}, profiler: {find: x => ({id: x === .15 ? 's1' : x === .5 ? 's2' : 's3', sig: 'test'})},
      read: {seats, amounts: {hero: {value: 99, unit: 'BB'}}, folded: folded.includes(0), actions: [],
        cards: {hole: [{rank:'A',suit:'s'}, {rank:'K',suit:'d'}], board: flop ? [{rank:'2',suit:'c'}] : []}}});
  }
  rec.flush(true);
  return hand;
}
const posts = [[0,.5,1,0]];
const flop = [[0,0,0,0], [], true];
const lines = (...rows) => rows.map(r => JSON.stringify(r)).join('\n');

async function overlay(t, source, analyzer = {}) {
  const {server, url} = await startServer(analyzer, 40000 + Math.floor(Math.random() * 20000), source);
  t.after(() => server.close());
  return url;
}

test('People: editing one percentage through the actual endpoint preserves the other', async t => {
  const p = new OpponentProfiler();
  const url = await overlay(t, () => '', {setStats: (n, patch) => p.setOverride(.5, .5, patch)});
  for (const edit of [{vpip: 36}, {pfr: 12}]) {
    const r = await fetch(url + 'stats', {method: 'POST', headers: {origin: new URL(url).origin}, body: JSON.stringify({n: 1, ...edit})});
    assert.equal(r.status, 204);
  }
  assert.deepEqual(p.seats[0].override, {vpip: 36, pfr: 12});
});

test('Latest hands distinguishes an uncounted estimate, an inconsistent result, and a duplicate log record', async t => {
  const h = {...deal([posts, [[5,.5,1,5]]]), startStack: 100, lastStack: 95};
  const url = await overlay(t, () => lines(h, h, {...h, uid: 'b2', hand: 2, startUncertain: true}, {...h, uid:'b3', complete:false}) + '\nbroken');
  const {summary, recent, skipped} = await (await fetch(url + 'review')).json();
  assert.deepEqual([summary.hands, summary.counted, summary.estimated, summary.needsCheck], [2,0,1,1]);
  assert.deepEqual(recent.map(r => [r.net, r.unit, r.check, r.estimated]), [[null, 'BB', true, false], [-5, 'BB', false, true]]);
  assert.ok(recent.every(r => r.netWhy));
  assert.equal(skipped, 1);
});

test('Results: the opener’s 4-bet is not a 3-bet; no chance for a seat facing two raises', async t => {
  const open = [[0,.5,1,3]], reraise = [[0,9,1,3]];
  const h = deal([posts, open, open, reraise, reraise, [[0,9,1,24], [0,2]]]);
  const url = await overlay(t, () => lines(h, h));
  const {observed} = await (await fetch(url + 'review')).json();
  assert.deepEqual(['s1','s2','s3'].map(id => [observed[id].threeBet.n, observed[id].threeBet.opp]), [[1,1],[0,0],[0,0]]);
});

test('Results: a limp and small-blind completion count; a checked BB does not. Late starts and forced antes stay unknown', async t => {
  const h = deal([posts, [[0,.5,1,1]], [[0,1,1,1]], flop]);
  const ante = {...deal([[[.1,.5,1,.1]], [[.1,.5,1,.1],[0,1,3]]]), uid:'ante'};
  const late = {...deal([flop]), uid:'late'};
  const url = await overlay(t, () => lines(h, late, ante));
  const {observed} = await (await fetch(url + 'review')).json();
  assert.deepEqual(['s1','s2','s3'].map(id => [observed[id].vpip.n, observed[id].vpip.opp, observed[id].vpip.unknown]), [[1,1,2],[0,1,2],[1,1,2]]);
});

test('Results: changed seats, ambiguous identity and simultaneous raises never inflate observed chances', async t => {
  const h = deal([posts, [[0,9,1,3]], flop]);
  const next = {...deal([posts, [[0,.5,1,3]], [[0,3,1,3]]]), uid:'a2'};
  next.opp[0].sid = 's4';
  next.opp[1].ambiguous = true;
  const url = await overlay(t, () => lines(h, next));
  const {observed} = await (await fetch(url + 'review')).json();
  assert.equal(observed.s2.vpip.unknown, 1); // only the first hand
  assert.deepEqual([observed.s1.threeBet.unknown, observed.s1.threeBet.opp], [1,0]);
  assert.deepEqual([observed.s4.threeBet.n, observed.s4.threeBet.opp], [0,1]);
});

test('Review: a stale session sharing the same file cannot leak into this run', async t => {
  const h = deal([posts, [[0,.5,1,3]], [[0,9,1,3]]]);
  const prior = {...h, uid: 'old', session: '0000000000000000'};
  const url = await overlay(t, () => ({text: lines(prior, h), session: h.session, pending: true}));
  const payload = await (await fetch(url + 'review')).json();
  assert.equal(payload.summary.hands, 1);
  assert.equal(payload.observed.s1.threeBet.opp, 1);
  assert.equal(payload.pending, true);
  assert(!JSON.stringify(payload).includes(h.session));
});

test('Review: a short all-in call is not a missed 3-bet; a fold facing the open is a chance', async t => {
  const h = deal([posts, [[0,.5,1,3]], [[0,2,1,3], [2]]]);
  h.opp[0].allin = [0, 3];
  const url = await overlay(t, () => lines(h));
  const {observed} = await (await fetch(url + 'review')).json();
  assert.equal(observed.s1.threeBet.opp, 0);
  assert.equal(observed.s1.vpip.n, 1);
  assert.deepEqual([observed.s2.threeBet.n, observed.s2.threeBet.opp], [0,1]);
});

test('Review distinguishes disabled logging, waiting for a deal, lost writes and failed reads', async t => {
  const session = attachRecorder({analyze() {}}, {dir: '/not-used'});
  let source = null;
  const url = await overlay(t, () => source && session.review());
  const get = () => fetch(url + 'review');
  assert.equal((await (await get()).json()).disabled, true);
  source = true;
  assert.equal((await (await get()).json()).summary.hands, 0);
  session.recorder.write = () => { throw new Error('forced failure'); };
  session.recorder.emit({});
  assert.equal((await (await get()).json()).writeFailed, true);
  session.recorder.write = () => {}; // the recorder now expects a file; it is missing
  session.recorder.emit({});
  assert.equal((await get()).status, 503);
  source = null;
  assert.equal((await get()).status, 200);
});

test('Review: exact results survive repeated scans, chip values stay in chips and incompatible units never add', async t => {
  const h = {...deal([posts, [[5,.5,1,5]]]), startStack: 100, endStack: 105, unit: 'chips', endChecked: true};
  const lost = {...h, uid: 'loss', endStack:95};
  const mixed = {...h, uid: 'blind', unit:'BB'};
  const url = await overlay(t, () => lines(h, h, lost, mixed));
  const {summary, recent} = await (await fetch(url + 'review')).json();
  assert.deepEqual([summary.counted, summary.won, summary.lost, summary.net, summary.unit], [3,2,1,null,'mixed']);
  assert.deepEqual(recent.map(r => [r.net, r.unit]), [[5,'BB'],[-5,'chips'],[5,'chips']]);
});

test('Review: a BB walk has no VPIP decision, and a 3-bet chance cannot be inferred from late cards', async t => {
  const h = deal([posts, [[0,.5,1,0],[0,1,3]]]);
  const late = {...deal([[[0,.5,1,3]], [[0,9,1,3]]]), uid:'late'};
  const url = await overlay(t, () => lines(h, late));
  const {observed} = await (await fetch(url + 'review')).json();
  assert.deepEqual([observed.s2.vpip.n, observed.s2.vpip.opp, observed.s2.vpip.unknown], [0,0,1]);
  assert.deepEqual([observed.s1.threeBet.n, observed.s1.threeBet.opp, observed.s1.threeBet.unknown], [0,0,1]);
});

test('Review skips a malformed record without hiding a later valid record with the same UID', async t => {
  const valid = deal([posts, [[0,.5,1,3]], [[0,9,1,3]]]);
  const malformed = {v: 1, uid: valid.uid};
  const url = await overlay(t, () => lines(malformed, valid));
  const res = await fetch(url + 'review');
  assert.equal(res.status, 200);
  const {summary, skipped, observed} = await res.json();
  assert.equal(summary.hands, 1);
  assert.equal(skipped, 1);
  assert.deepEqual(observed.s1.threeBet, {n:1, opp:1, unknown:0, pct:100});
});

test('Review retains the first 3-bet chance when the same player later short-calls all-in', async t => {
  // SB could raise to 5 but calls the 3 BB open. BB raises to 9, then SB calls off their remaining 2 BB.
  const h = deal([posts, [[0,.5,1,3]], [[0,3,1,3]], [[0,3,9,3]], [[0,3,9,9]], [[0,5,9,9]],
    [[0,5,9,9], [], false, [99,0,90,90]]]);
  assert.deepEqual(h.opp[0].allin, [0,7]);
  const url = await overlay(t, () => lines(h));
  const {observed} = await (await fetch(url + 'review')).json();
  assert.deepEqual(observed.s1.threeBet, {n:0, opp:1, unknown:0, pct:0});
});

test('Review withholds a short first response even when the recorder sees the zero stack one frame later', async t => {
  const h = deal([posts, [[0,.5,1,3]], [[0,2,1,3]], [[0,2,1,3], [], false, [99,0,98,97]]]);
  assert.deepEqual(h.opp[0].bets[0], [[.5,1], [2,3]]);
  assert.deepEqual(h.opp[0].allin, [0,4]);
  const url = await overlay(t, () => lines(h));
  const {observed} = await (await fetch(url + 'review')).json();
  assert.deepEqual(observed.s1.threeBet, {n:0, opp:0, unknown:1, pct:null});
});

test('Review distinguishes an ordinary full call from a full all-in call with a delayed zero stack', async t => {
  let hand;
  const url = await overlay(t, () => lines(hand));
  for (const stack of [97, 0]) {
    const full = [[0,3,1,3]];
    hand = deal([posts, [[0,.5,1,3]], full, [full[0], [], false, [99,stack,98,97]]]);
    assert.deepEqual(hand.opp[0].bets[0], [[.5,1], [3,3]]);
    assert.deepEqual(hand.opp[0].allin, stack ? null : [0,4]);
    const {observed} = await (await fetch(url + 'review')).json();
    assert.deepEqual(observed.s1.threeBet, stack ? {n:0, opp:1, unknown:0, pct:0} : {n:0, opp:0, unknown:1, pct:null});
  }
});
