const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const {decodePng} = require('./png.js');
const {scan} = require('../src/scanner.js');
const Seats = require('../src/seats.js');
const {ActionTracker} = require('../src/actions.js');
const {OpponentProfiler} = require('../tools/mirror-advisor/lib/profiler.js');
const {ProfileStore} = require('../tools/mirror-advisor/lib/profile-store.js');
const {villainProfile, profileForSpot} = require('../tools/mirror-advisor/lib/villain.js');
const {readReveal, revealBox} = require('../tools/mirror-advisor/lib/showdown.js');
const {HandRecorder} = require('../tools/mirror-advisor/lib/recorder.js');
const {Analyzer} = require('../tools/mirror-advisor/lib/analyzer.js');
const C = require('../src/core.js');

// --- scripted frames: each frame is [boardCount, ...seats]; the hero is seat 0, opponents sit at x = 0.4, 0.6, 0.8 ---
const seat = (x, o = {}) => ({x, y: 0.5, hero: false, hasCards: true, backsUnclear: false, bet: null, stack: 100, unit: 'BB', ...o});
const hero = (o = {}) => seat(0.2, {y: 0.85, hero: true, ...o});
const V1 = 0.4, V2 = 0.6, V3 = 0.8;
const table = (o1 = {}, o2 = {}, o3 = {}, h = {}) => [hero(h), seat(V1, o1), seat(V2, o2), seat(V3, o3)];
const frame = (seats) => Object.assign(seats, {labels: [], size: {width: 1000, height: 2000}});

/** Plays frames through a tracker into a profiler; each hand is a list of [boardCount, seats]; a hand's cards differ so the tracker starts a new one. */
function play(profiler, hands, tracker = new ActionTracker()) {
  hands.forEach((frames, n) => {
    const handKey = `hand${n}${Math.random()}`;
    for (const [boardCount, seats] of frames.flatMap((f) => [f, f])) { // each frame twice, as the helper confirms readings
      const out = tracker.observe({seats: frame(seats), boardCount, handKey});
      profiler.observe({hand: tracker.hands, seats: out.seats, actions: out.actions, boardCount});
    }
  });
  profiler.commit();
}
const statOf = (profiler, x) => profiler.stats(profiler.find(x, 0.5));

test('VPIP and PFR: a call and an open raise are counted per hand, a fold or a blind is not', () => {
  const p = new OpponentProfiler();
  play(p, [
    [[0, table({bet: 3}, {}, {})], [0, table({bet: 3}, {bet: 3}, {hasCards: false})]],  // V1 opens, V2 calls, V3 folds
    [[0, table({}, {}, {})], [0, table({}, {hasCards: false}, {})]],                    // nobody puts chips in; V2 folds
  ]);
  assert.deepStrictEqual(['vpip', 'pfr'].map((k) => statOf(p, V1)[k]), [50, 50]);
  assert.deepStrictEqual(['vpip', 'pfr'].map((k) => statOf(p, V2)[k]), [50, 0]);
  assert.strictEqual(statOf(p, V3).hands, 2, 'a fold is still a hand dealt');
  assert.strictEqual(statOf(p, V3).vpip, 0);
});

test('a raise over an opener is a 3-bet; seats that faced the open count as chances, an earlier folder does not', () => {
  const p = new OpponentProfiler();
  play(p, [[
    [0, table({bet: 3}, {}, {hasCards: false})],
    [0, table({bet: 3}, {bet: 9}, {hasCards: false})],
  ]]);
  assert.deepStrictEqual([p.find(V1, 0.5).threeBetOpp, statOf(p, V1).threeBet, statOf(p, V1).pfr], [0, null, 100], 'the opener is not a 3-bet chance');
  assert.deepStrictEqual([p.find(V2, 0.5).threeBetOpp, statOf(p, V2).threeBet], [1, 100]);
  assert.strictEqual(p.find(V3, 0.5).threeBetOpp, 0);
});

test('the hero opening makes an opponent raise a 3-bet', () => {
  const p = new OpponentProfiler();
  play(p, [[[0, table({}, {}, {}, {bet: 3})], [0, table({bet: 9}, {}, {}, {bet: 3})]]]);
  assert.strictEqual(p.find(V1, 0.5).threeBet, 1);
  assert.strictEqual(p.find(V2, 0.5).threeBetOpp, 1);
});

test('aggression factor and c-bet: flop bets by the preflop raiser, calls by others', () => {
  const p = new OpponentProfiler();
  play(p, [[
    [0, table({bet: 3}, {})],
    [0, table({bet: 3}, {bet: 3})],
    [3, table({}, {})],
    [3, table({bet: 4}, {})],           // V1 c-bets
    [3, table({bet: 4}, {bet: 4})],     // V2 calls
  ]]);
  const a = statOf(p, V1), b = statOf(p, V2);
  assert.deepStrictEqual([a.cbet, a.raw.aggr, a.raw.calls], [100, 1, 0]);
  assert.deepStrictEqual([b.cbet, b.raw.aggr, b.raw.calls, b.af], [null, 0, 1, 0]);
});

test('one frame repeated, or a hand re-read, never counts twice', () => {
  const p = new OpponentProfiler();
  const frames = [[0, table({bet: 3})], [0, table({bet: 3})], [0, table({bet: 3})]];
  play(p, [frames]);
  assert.deepStrictEqual([statOf(p, V1).hands, statOf(p, V1).raw.vpip], [1, 1]);
});

test('actions that were only guessed are not counted', () => {
  const p = new OpponentProfiler();
  p.observe({hand: 1, boardCount: 0, seats: frame(table({bet: 3})), actions: [null, {action: 'raise', amount: 3, certainty: 'guess'}, null, null]});
  p.commit();
  assert.strictEqual(p.find(V1, 0.5).vpip, 0);
});

test('expiry: seats not seen for the time limit are forgotten, others kept', () => {
  let t = 1_000_000;
  const p = new OpponentProfiler({ttlHours: 4, now: () => t});
  play(p, [[[0, table({bet: 3}, {bet: 3})]]]);
  t += 3 * 3600e3;
  play(p, [[[0, table({bet: 3})]]]); // only V1 shows up again (the others fold: seen but dealt-less)
  t += 2 * 3600e3;
  p.seats.find((s) => Math.abs(s.x - V3) < 0.01).lastSeen = 0;
  assert.ok(p.expire() >= 1);
  assert.ok(p.find(V1, 0.5), 'seen 2h ago, kept');
  assert.strictEqual(p.find(V3, 0.5), null);
});

test('wipe forgets everything and removes the file; the file is owner-only and reloads within the time limit', () => {
  const file = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'prof-')), 'o.json');
  const store = new ProfileStore(file);
  const p = new OpponentProfiler({store});
  play(p, [[[0, table({bet: 3})]]]);
  assert.ok(fs.existsSync(file));
  assert.strictEqual(fs.statSync(file).mode & 0o077, 0, 'no group/other access');
  assert.strictEqual(new OpponentProfiler({store}).find(V1, 0.5).hands, 1, 'reloaded after a restart');
  const old = JSON.parse(fs.readFileSync(file, 'utf8'));
  old.seats.forEach((s) => { s.lastSeen = 0; });
  fs.writeFileSync(file, JSON.stringify(old));
  assert.strictEqual(new OpponentProfiler({store}).seats.length, 0, 'too old: dropped on load');
  p.wipe();
  assert.strictEqual(p.seats.length, 0);
  assert.ok(!fs.existsSync(file));
});

// --- turning counts into ranges ---

const stats = (hands, vpip, pfr, tb = 0, opp = 0, aggr = 0, calls = 0) => ({hands, reliable: hands >= 20,
  raw: {vpip: Math.round(hands * vpip / 100), pfr: Math.round(hands * pfr / 100), threeBet: tb, threeBetOpp: opp, aggr, calls},
  vpip, pfr, threeBet: opp ? Math.round(100 * tb / opp) : null, af: calls ? aggr / calls : null});

test('a loose-passive player gets wider ranges than the setting; a low VPIP never narrows them (limps are not read)', () => {
  const fish = villainProfile(stats(60, 55, 6, 0, 10, 6, 24), 'normal');
  const limper = villainProfile(stats(60, 5, 3, 0, 10, 2, 12), 'normal');
  const normal = C.PROFILES.normal;
  assert.ok(fish.call > normal.call && fish.postflopRaised > normal.postflopRaised, JSON.stringify(fish));
  assert.ok(limper.call >= normal.call && limper.raiser >= 0.7 * normal.raiser, JSON.stringify(limper));
  assert.match(limper.name, /at least/);
});

test('a small sample stays near the setting; more hands move it further', () => {
  const small = villainProfile(stats(20, 60, 5), 'normal'), big = villainProfile(stats(200, 60, 5), 'normal');
  assert.ok(small.call < big.call && small.call > C.PROFILES.normal.call);
});

test('fewer than 20 hands: the setting is used unchanged', () => {
  const few = {stats: stats(19, 80, 5), label: 'Player 1'};
  assert.strictEqual(profileForSpot([few], 'tight').profile, 'tight');
  const {profile, notes} = profileForSpot([{...few, stats: stats(25, 80, 5)}], 'tight');
  assert.strictEqual(typeof profile, 'object');
  assert.match(notes[0], /Player 1: plays 80% of hands/);
});

test('with several opponents the ranges are averaged, unread ones staying at the setting', () => {
  const {profile} = profileForSpot([{stats: stats(40, 55, 6), label: 'a'}, {stats: null, label: 'b'}], 'normal');
  assert.ok(profile.call > C.PROFILES.normal.call && profile.call < villainProfile(stats(40, 55, 6), 'normal').call);
});

test('core takes a profile object: opponents are priced as holding the read range, and the advice says so', () => {
  const inp = {hole: C.parseCards('Ah Kd'), board: C.parseCards('Kc 7d 2s'), opponents: 1, pot: 6, toCall: 0, stack: 100, iterations: 300, rng: C.mulberry32(3)};
  const loose = villainProfile(stats(80, 55, 6), 'normal');
  const a = C.postflopAdvice({...inp, profile: 'normal'}), b = C.postflopAdvice({...inp, profile: loose});
  assert.match(b.why.join(' '), /top (3\d|4\d)(\.\d)?% of hands .*read: VPIP/);
  assert.match(a.why.join(' '), /top 20% of hands .*normal table/);
  assert.ok(b.equity > a.equity, 'a wider range is weaker on average, so top pair does better against it');
  assert.ok(C.postflopEVs({...inp, profile: loose}, b).rows.length > 0);
  assert.ok(C.preflopAdvice({hole: C.parseCards('Ah Kd'), players: 6, posIndex: 3, bb: 1, stack: 100, facing: 'raise', raiseTo: 3, profile: loose}).why.join(' ').includes('read: VPIP'));
});

// --- showdown reader on a real frame: another player's face-up hand ---

const TABLE = decodePng(path.join(__dirname, 'fixtures', 'table-qd6c-3c5sAs3s.png'));

/** The hero's two cards pasted above the opponent's plate, as the app shows an opponent's revealed hand. */
function withReveal(img, copyTo) {
  const raw = scan(img);
  const [c1, c2] = raw.hole;
  const x0 = c1.box.x, x1 = c2.box.x + c2.box.w;
  const y0 = c1.box.y, h = Math.round(c1.box.w * 1.4);
  const data = new Uint8ClampedArray(img.data);
  for (let y = 0; y < h; y++) for (let x = x0; x < x1; x++) data.set(img.data.subarray((( y0 + y) * img.width + x) * 4, ((y0 + y) * img.width + x) * 4 + 4), ((copyTo.y + y) * img.width + copyTo.x + (x - x0)) * 4);
  return {width: img.width, height: img.height, data};
}

test('showdown: two face-up cards above an opponent are read; the hero\'s own cards and the board are refused', () => {
  const seats = Seats.readSeats(TABLE, scan(TABLE));
  const opp = seats.find((s) => !s.hero);
  const heroCards = scan(TABLE).hole.map((c) => c.rank + c.suit);
  const frameWith = withReveal(TABLE, {x: Math.round(opp.plate.x0), y: Math.round(opp.plate.y0 - 0.1 * TABLE.height)});
  assert.strictEqual(readReveal(frameWith, opp, []), heroCards.join(''), 'cards read from above the plate');
  assert.strictEqual(readReveal(frameWith, opp, [heroCards[0]]), null, 'a card that is already on the table cannot be theirs');
  assert.strictEqual(readReveal(TABLE, opp, []), false, 'no cards turned over: nothing read, and not a failed try');
  for (const cover of [0, 0.3, 0.5]) { // a hand part hidden by the avatar and flag still passes the cheap pre-check
    const part = withReveal(TABLE, {x: Math.round(opp.plate.x0), y: Math.round(opp.plate.y0 - 0.1 * TABLE.height)});
    const c = scan(TABLE).hole, h = Math.round(c[0].box.w * 1.4 * cover), x0 = Math.round(opp.plate.x0), y0 = Math.round(opp.plate.y0 - 0.1 * TABLE.height) + Math.round(c[0].box.w * 1.4) - h;
    for (let y = y0; y < y0 + h; y++) for (let x = x0 + Math.round(c[0].box.w * 0.9); x < x0 + c[1].box.x - c[0].box.x + c[1].box.w; x++) part.data.set([20, 30, 40, 255], (y * part.width + x) * 4); // the lower part of the cards, away from their corners
    const got = readReveal(part, opp, []);
    if (cover === 0) assert.strictEqual(got, heroCards.join(''));
    else assert.notStrictEqual(got, false, `cover ${cover}: face-up cards are never skipped by the pre-check`);
  }
});

test('showdown: a dark sliver of avatar rim above a card does not hide its rank', () => {
  const opp = Seats.readSeats(TABLE, scan(TABLE)).find((s) => !s.hero);
  const at = {x: Math.round(opp.plate.x0), y: Math.round(opp.plate.y0 - 0.1 * TABLE.height)};
  const frame = withReveal(TABLE, at);
  const paint = (x0, x1, y0, y1, v) => { for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) frame.data.set([v, v, v, 255], (y * frame.width + x) * 4); };
  const lift = Math.round(scan(TABLE).hole[0].box.w * 0.05); // the card reader's crop starts this far above the card
  paint(at.x + 28, at.x + 46, at.y - lift - 1, at.y, 170); // light rim, not ink and not card-white
  paint(at.x + 33, at.x + 41, at.y - lift + 1, at.y - lift + 3, 60); // its dark core: a loose "glyph" inside the crop, above the card
  assert.strictEqual(readReveal(frame, opp, []), scan(TABLE).hole.map((c) => c.rank + c.suit).join(''));
});

test('showdown: card backs, a folded or mucked seat and the coloured equity text never read as cards (real reader, no stub)', () => {
  const opponents = (img) => Seats.readSeats(img, scan(img)).filter((s) => !s.hero);
  const names = ['mirror-clubgg-8-opponent-names.png', 'mirror-clubgg-KsTc-2d5h5c-flop.png', 'table-5c2s-Qc7c4sKd.png', 'table-qd6c-3c5sAs3s.png'];
  let backs = 0;
  for (const f of names) {
    const img = decodePng(path.join(__dirname, 'fixtures', f));
    for (const s of opponents(img)) { backs += s.hasCards ? 1 : 0; assert.strictEqual(readReveal(img, s, []), false, `${f}: nothing face up: false, not a failed try`); }
  }
  assert.ok(backs > 0, 'the fixtures include seats still on card backs');
  // The equity percent under a revealed hand (red and green digits on the dark plate) is not a card, even with a rim sliver beside it.
  const opp = opponents(TABLE)[0], box = revealBox(TABLE, opp);
  const text = new Uint8ClampedArray(TABLE.data);
  const ink = [[255, 60, 60], [100, 255, 80]];
  for (let k = 0; k < 6; k++) for (let y = box.y1 - 40; y < box.y1 - 12; y++) for (let x = box.x0 + 60 + k * 22; x < box.x0 + 74 + k * 22; x++) text.set([...ink[k % 2], 255], (y * TABLE.width + x) * 4);
  assert.strictEqual(readReveal({...TABLE, data: text}, opp, []), false);
  const rim = new Uint8ClampedArray(TABLE.data); // an avatar-rim sliver with no card under it is not a card either
  for (let y = box.y0 + 20; y < box.y0 + 23; y++) for (let x = box.x0 + 60; x < box.x0 + 70; x++) rim.set([60, 60, 60, 255], (y * TABLE.width + x) * 4);
  assert.strictEqual(readReveal({...TABLE, data: rim}, opp, []), false);
});

/** Real seats of the committed table frame, all-in; the first opponent is the one that will show. */
function showdownTable() {
  const seats = Seats.readSeats(TABLE, scan(TABLE));
  const board = ['2c', '3c', '4d', '5h', '6s'].map((n) => ({rank: n[0], suit: n[1]}));
  const actions = seats.map((s) => (s.hero ? null : {action: 'allin', certainty: 'read', amount: 5}));
  const opp = seats.find((s) => !s.hero);
  const frameWith = withReveal(TABLE, {x: Math.round(opp.plate.x0), y: Math.round(opp.plate.y0 - 0.1 * TABLE.height)});
  return {seats, board, actions, opp, frameWith, cards: scan(TABLE).hole.map((c) => c.rank + c.suit).join('')};
}

test('analyzer: a card-back seat over 40 all-in frames spends no tries, so a late reveal is still read', () => {
  const {seats, board, actions, opp, frameWith, cards} = showdownTable();
  const p = new OpponentProfiler(), a = new Analyzer({}, {profiler: p});
  for (let i = 0; i < 40; i++) a.track(TABLE, seats, actions, {hole: [], board});
  assert.ok([...a.revealTries.n.values()].every((n) => n === 0), 'nothing read, nothing spent');
  for (let i = 0; i < 2; i++) a.track(frameWith, seats, actions, {hole: [], board}); // the same reading twice confirms it
  assert.strictEqual(p.cur.seats.get(p.find(opp.x, opp.y).id).shown, cards);
});

test('recorder: card backs over 40 all-in frames do not use up the tries of a player who shows late', (t) => {
  const {seats, board, actions, opp, frameWith, cards} = showdownTable();
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'rec-'));
  t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
  let line;
  const rec = new HandRecorder({write: (l) => { line = JSON.parse(l); }, dir, now: () => 10});
  const feed = (img) => rec.frame({tracker: {hands: 1}, profiler: {find: () => null}, read: {seats: seats.map((s) => ({...s, hasCards: true})), actions, folded: false,
    amounts: {hero: {value: 99, unit: 'BB'}}, cards: {hole: [{rank: 'A', suit: 's'}, {rank: 'K', suit: 'd'}], board}}}, img);
  for (let i = 0; i < 40; i++) feed(TABLE);
  for (let i = 0; i < 3; i++) feed(frameWith);
  rec.flush(true);
  assert.deepStrictEqual(line.shown.map((r) => r.cards), [cards]);
});

test('a reveal counts only when the same cards are read twice, and lands in the showdown notes', () => {
  const p = new OpponentProfiler();
  p.observe({hand: 1, boardCount: 5, seats: frame(table({bet: 3})), actions: [null, {action: 'call', amount: 3, certainty: 'read'}, null, null]});
  assert.strictEqual(p.reveal(V1, 0.5, 'AsKd'), false);
  assert.strictEqual(p.reveal(V1, 0.5, 'AsKh'), false, 'a different reading restarts the check');
  assert.strictEqual(p.reveal(V1, 0.5, 'AsKh'), true);
  p.commit();
  const st = statOf(p, V1);
  assert.deepStrictEqual([st.shown, st.showdown.hands], [1, ['AKo']]);
});

test('shown hands keep their context (position, preflop line, street), persist with the seat, and are summarised', () => {
  const file = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'prof-')), 'p.json');
  const p = new OpponentProfiler({store: new ProfileStore(file)});
  const seats = frame(table({bet: 3, dealer: true}));
  p.observe({hand: 1, boardCount: 0, seats, actions: [null, {action: 'raise', amount: 3, certainty: 'read'}, null, null]});
  p.observe({hand: 1, boardCount: 5, seats, actions: [null, null, null, null]});
  assert.strictEqual(p.reveal(V1, 0.5, 'AsKd', 5), false);
  assert.strictEqual(p.reveal(V1, 0.5, 'AsKd', 5), true);
  p.commit();
  const entry = p.find(V1, 0.5).shown[0];
  assert.deepStrictEqual([entry.hand, entry.line, entry.street, entry.voluntary, typeof entry.pos], ['AKo', 'open', 'river', true, 'string']);
  const back = new OpponentProfiler({store: new ProfileStore(file)});
  const sd = back.stats(back.find(V1, 0.5)).showdown;
  assert.deepStrictEqual([sd.n, sd.volN, sd.recent[0].line, sd.recent[0].street], [1, 1, 'open', 'river']);
});

test('shown hands narrow or widen the read in proportion to how many there are; typed and app figures still win', () => {
  const base = stats(60, 40, 10, 2, 10, 6, 12);
  const withShown = (volN, volAvgPct) => ({...base, showdown: {n: volN, avgPct: volAvgPct, volN, volAvgPct, hands: [], recent: []}});
  const wide = (st) => villainProfile(st, 'normal').postflopRaised;
  const [none, few, many] = [wide(base), wide(withShown(2, 6)), wide(withShown(30, 6))];
  assert.ok(none > few && few > many, [none, few, many].join(' > '));
  assert.ok(none - few < 2, 'two shown hands barely move a 60-hand read');
  assert.ok(wide(withShown(30, 40)) > none, 'weak shown hands widen it');
  assert.strictEqual(wide({...withShown(30, 6), edited: true}), wide({...base, edited: true}), 'a typed VPIP is used as given');
  assert.strictEqual(wide({...withShown(30, 6), app: true}), wide({...base, app: true}), 'so is the app\'s own figure');
});

test('strong shown hands never pull VPIP under the table prior; typed and app figures still win', () => {
  const base = stats(60, 5, 3, 0, 10, 2, 12);
  const shown = {...base, showdown: {n: 30, avgPct: 5, volN: 30, volAvgPct: 5, hands: [], recent: []}};
  const vp = (st) => +villainProfile(st, 'normal').name.match(/VPIP (?:at least )?(\d+)%/)[1];
  assert.ok(vp(shown) >= vp(base), `${vp(shown)} < ${vp(base)}`);
  assert.strictEqual(vp({...shown, edited: true, vpip: 12}), 12);
  assert.strictEqual(vp({...shown, app: true, vpip: 12}), 12);
});

test('Analyzer: profiling feeds advice only after enough hands, and wiping goes back to the setting', () => {
  const profiler = new OpponentProfiler();
  const analyzer = new Analyzer({position: 'BTN', profile: 'normal'}, {profiler});
  const opps = [{x: 0.5, y: 0.4, hands: 30}];
  profiler.seatAt(0.5, 0.4);
  Object.assign(profiler.seats[0], {hands: 30, vpip: 21, pfr: 3, calls: 12, aggr: 3});
  const seats = frame([hero(), seat(0.5, {y: 0.4})]);
  const {profile, notes} = analyzer.opponentRead(seats, [null, {action: 'in', amount: 0, certainty: 'read'}]);
  assert.strictEqual(typeof profile, 'object');
  assert.ok(profile.call > C.PROFILES.normal.call && notes.length === 1, JSON.stringify(profile));
  assert.deepStrictEqual(analyzer.opponentRead(seats, [null, {action: 'fold', amount: 0, certainty: 'read'}]), {profile: 'normal', notes: [], reads: []}, 'folded: not in the pot');
  analyzer.wipeProfiles();
  assert.strictEqual(analyzer.opponentRead(seats, [null, {action: 'in', amount: 0, certainty: 'read'}]).profile, 'normal');
  assert.ok(opps.length);
});

// --- review fixes ---

const {onShutdown} = require('../tools/mirror-advisor/lib/shutdown.js');
const {EventEmitter} = require('events');

test('shutdown cleanup runs once on exit, Ctrl+C, kill and a closed Terminal window (SIGHUP)', () => {
  for (const sig of ['SIGINT', 'SIGTERM', 'SIGHUP', 'exit']) {
    const proc = Object.assign(new EventEmitter(), {exit: (code) => proc.emit('exit', code)});
    let runs = 0;
    onShutdown(() => { runs++; }, proc);
    proc.emit(sig);
    assert.strictEqual(runs, 1, sig);
  }
});

test('c-bet seen on the first flop frame still counts', () => {
  const p = new OpponentProfiler();
  play(p, [[[0, table({bet: 3}, {})], [0, table({bet: 3}, {bet: 3})], [3, table({bet: 4}, {})]]]);
  assert.deepStrictEqual([statOf(p, V1).cbet, p.find(V1, 0.5).cbetOpp], [100, 1]);
});

test('after the hero 3-bets, the opener leading the flop is not a c-bet', () => {
  const p = new OpponentProfiler();
  play(p, [[[0, table({bet: 3})], [0, table({bet: 3}, {}, {}, {bet: 9})], [0, table({bet: 9}, {}, {}, {bet: 9})], [3, table({bet: 6})]]]);
  assert.deepStrictEqual([p.find(V1, 0.5).cbetOpp, p.find(V1, 0.5).cbet], [0, 0]);
});

test('seats unseen for the time limit disappear from the stats and the file even with no hand played', () => {
  const file = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'prof-')), 'o.json');
  let t = 1_000_000;
  const p = new OpponentProfiler({ttlHours: 4, now: () => t, store: new ProfileStore(file)});
  play(p, [[[0, table({bet: 3})]]]);
  assert.ok(fs.existsSync(file));
  t += 10 * 3600e3;
  assert.deepStrictEqual(p.statsAt([{x: V1, y: 0.5}]), [null]);
  assert.ok(!fs.existsSync(file));
});

test('a seat nobody is read at for 90 seconds is forgotten: a newcomer starts fresh, a short gap keeps the notes', () => {
  let t = 1_000_000;
  const p = new OpponentProfiler({now: () => t});
  const tracker = new ActionTracker();
  const hand = (n, seats) => { const out = tracker.observe({seats: frame(seats), boardCount: 0, handKey: `k${n}`}); p.observe({hand: tracker.hands, seats: out.seats, actions: out.actions, boardCount: 0}); };
  hand(1, table({bet: 3}, {bet: 3}));
  t += 30e3; hand(1, [hero(), seat(V2, {bet: 3})]);           // V1's seat is not read for 30 s
  assert.ok(p.find(V1, 0.5), 'short gap: kept');
  t += 20e3; hand(1, table({bet: 3}, {bet: 3}));              // back
  assert.strictEqual(p.find(V1, 0.5).missingSince, undefined);
  t += 100e3; hand(1, [hero(), seat(V2, {bet: 3})]);
  t += 100e3; hand(1, [hero(), seat(V2, {bet: 3})]);
  assert.strictEqual(p.find(V1, 0.5), null, 'gone for over 90 s');
});

test('store: default file is per overlay port, and a loosened file mode is tightened on the next save', () => {
  assert.notStrictEqual(new ProfileStore(undefined, 8765).file, new ProfileStore(undefined, 8766).file);
  const file = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'prof-')), 'o.json');
  fs.writeFileSync(file, '{}', {mode: 0o644});
  new ProfileStore(file).save({seats: []});
  assert.strictEqual(fs.statSync(file).mode & 0o077, 0);
});

test('a 1 BB preflop bet from a non-blind seat is a limp (VPIP); the blinds are not counted', () => {
  // Clockwise by angle: V1, V2, V3, hero. The button on V3 makes the hero the small blind and V1 the big blind.
  const p = new OpponentProfiler();
  const seats = table({bet: 1}, {bet: 1}, {bet: 1}, {bet: 0.5});
  seats[3].dealer = true;
  play(p, [[[0, seats]]]);
  assert.deepStrictEqual([V1, V2, V3].map((x) => statOf(p, x).vpip), [0, 100, 100]);
});

test('a typed VPIP/PFR changes the profile the advice is priced against', () => {
  const base = {hands: 2, reliable: true, edited: false, vpip: 5, pfr: 3, raw: {vpip: 0, pfr: 0, threeBet: 0, threeBetOpp: 0, aggr: 0, calls: 0}, threeBet: null, af: null};
  const counted = villainProfile(base, 'normal');
  const typed = villainProfile({...base, edited: true, vpip: 55, pfr: 30}, 'normal');
  assert.ok(typed.openPct > counted.openPct || typed.raiser > counted.raiser);
  assert.match(typed.name, /set by hand: VPIP 55%/);
});
