const test = require('node:test');
const assert = require('node:assert');
const http = require('http');
const path = require('path');
const {decodePng} = require('./png.js');
const {decodePngBuffer} = require('../src/png.js');
const {encodePng} = require('../tools/mirror-advisor/lib/pngenc.js');
const {prepareFrame, fingerprint} = require('../tools/mirror-advisor/lib/frame.js');
const {pickWindow} = require('../tools/mirror-advisor/lib/windows.js');
const {buildSpot, buildFoldedSpot, summarize} = require('../tools/mirror-advisor/lib/advice.js');
const {Analyzer, MIN_WIDTH} = require('../tools/mirror-advisor/lib/analyzer.js');
const {startServer} = require('../tools/mirror-advisor/lib/server.js');
const {scan} = require('../src/scanner.js');

const TABLE = decodePng(path.join(__dirname, 'fixtures', 'table-qd6c-3c5sAs3s.png'));
const names = (cards) => cards.map((c) => `${c.rank}${c.suit}`);

/** The screenshot as a mirror window shows it: black side bars, a grey title bar on top. */
function inWindow(img, {side = 60, title = 40, bottom = 0} = {}) {
  const width = img.width + 2 * side, height = img.height + title + bottom;
  const data = new Uint8ClampedArray(width * height * 4);
  for (let i = 0; i < width * height; i++) data.set([0, 0, 0, 255], i * 4);
  for (let y = 0; y < title; y++) for (let x = 0; x < width; x++) data.set([60 + (x % 7) * 9, 62, 66, 255], (y * width + x) * 4);
  for (let y = 0; y < img.height; y++) data.set(img.data.subarray(y * img.width * 4, (y + 1) * img.width * 4), ((y + title) * width + side) * 4);
  return {width, height, data};
}

test('PNG encoder and decoder round-trip', () => {
  const back = decodePngBuffer(encodePng(TABLE));
  assert.strictEqual(back.width, TABLE.width);
  assert.ok(Buffer.from(back.data).equals(Buffer.from(TABLE.data)), 'pixels differ');
});

test('prepareFrame cuts letterbox bars and the title bar, so the scanner reads the same cards', () => {
  const framed = inWindow(TABLE);
  const cropped = prepareFrame(framed, {trimTop: 40});
  assert.strictEqual(`${cropped.width}x${cropped.height}`, `${TABLE.width}x${TABLE.height}`);
  const {hole, board} = scan(cropped);
  assert.deepStrictEqual(names(hole), ['Qd', '6c']);
  assert.deepStrictEqual(names(board), ['3c', '5s', 'As', '3s']);
});

test('trimTop is applied before the bar crop, so side bars go even when the title bar is tall', () => {
  const cropped = prepareFrame(inWindow(TABLE, {title: 300}), {trimTop: 300});
  assert.strictEqual(`${cropped.width}x${cropped.height}`, `${TABLE.width}x${TABLE.height}`);
});

test('prepareFrame leaves a frame without bars alone and keeps the fingerprint stable', () => {
  assert.ok(prepareFrame(TABLE) === TABLE, 'the app\'s own dark header is not cut off');
  assert.strictEqual(fingerprint(TABLE), fingerprint(TABLE));
  assert.notStrictEqual(fingerprint(TABLE), fingerprint(inWindow(TABLE)));
});

test('pickWindow prefers a portrait QuickTime window and honours --window', () => {
  const win = (id, owner, title, w, h, layer = 0) => ({id, owner, title, w, h, layer});
  const list = [win(1, 'Safari', 'Poker', 900, 700), win(2, 'QuickTime Player', "Jervis's iPhone", 390, 860), win(3, 'QuickTime Player', 'Menu', 390, 860, 25)];
  assert.strictEqual(pickWindow(list).id, 2);
  assert.strictEqual(pickWindow(list, 'safari').id, 1);
  assert.strictEqual(pickWindow([list[0]]), null);
});

const card = (rank, suit) => ({rank, suit});
const seat = (o) => ({hero: false, hasCards: true, backsUnclear: false, bet: null, stack: 100, ...o});
const BB = (value) => ({value, unit: 'BB'});

test('buildSpot waits for readable cards and withholds advice when postflop amounts are missing', () => {
  const none = {pot: null, toCall: null, hero: null, others: []};
  assert.strictEqual(buildSpot({hole: [], board: []}, none, []).status, 'waiting');
  assert.strictEqual(buildSpot({hole: [card('A', 'h'), card(null, null)], board: []}, none, []).status, 'waiting');
  const flop = {hole: [card('A', 'h'), card('K', 'h')], board: [card('2', 'c'), card('7', 'd'), card('9', 's')]};
  assert.match(buildSpot(flop, none, []).reason, /pot.*bet to call.*your stack/);
});

test('postflop opponents are the seats still holding cards, not every seat at the table', () => {
  const flop = {hole: [card('A', 'h'), card('K', 'h')], board: [card('2', 'c'), card('7', 'd'), card('9', 's')]};
  const amounts = {pot: BB(6), toCall: BB(2), hero: BB(90), others: [BB(1), BB(1), BB(1), BB(1), BB(1)]};
  const seats = [seat({hero: true}), seat({bet: 2}), seat({hasCards: false}), seat({hasCards: false}), seat({hasCards: false}), seat({hasCards: false})];
  const spot = buildSpot(flop, amounts, seats);
  assert.deepStrictEqual([spot.status, spot.kind, spot.inp.opponents, spot.inp.pot, spot.inp.toCall], ['ready', 'postflop', 1, 6, 2]);
});

test('preflop: the small blind in an unopened pot is not facing a limp', () => {
  const hole = [card('A', 'h'), card('9', 'h')];
  const seats = [seat({hero: true}), seat({bet: 1})];
  const spot = buildSpot({hole, board: []}, {pot: null, toCall: BB(0.5), hero: BB(100), others: [BB(100)]}, seats, {position: 'SB/BTN'});
  assert.strictEqual(spot.inp.facing, 'none');
  const raised = buildSpot({hole, board: []}, {pot: null, toCall: BB(0.5), hero: BB(100), others: [BB(100)]}, [seat({hero: true}), seat({bet: 3})]);
  assert.strictEqual(raised.inp.facing, 'raise');
});

test('Analyzer advises only after a reading repeats, and re-advises when the position changes', () => {
  const preflop = decodePng(path.join(__dirname, 'fixtures', 'clubgg-QsTd-preflop.png'));
  const analyzer = new Analyzer({position: 'BTN', iterations: 500});
  analyzer.analyze(preflop); // the opponents' VPIP badges latch on the 2nd identical read, so the reading repeats from the 3rd frame
  assert.strictEqual(analyzer.analyze(preflop), null);
  const first = analyzer.analyze(preflop);
  assert.strictEqual(first.status, 'ready');
  assert.strictEqual(first.shown.hole, 'Qs Td');
  assert.strictEqual(analyzer.analyze(preflop), null); // unchanged: not advised twice
  const moved = analyzer.configure({position: 'UTG'});
  assert.deepStrictEqual(moved.position, {name: 'SB/BTN', fromButton: true}); // read from the table's D marker: the setting is not used
  assert.doesNotMatch(moved.assumptions.join(' '), /you are/);
  assert.strictEqual(moved.street, 'preflop');
});

test('a raise arriving with the same cards is re-advised', () => {
  const analyzer = new Analyzer({iterations: 300});
  const cards = {hole: [card('Q', 's'), card('T', 'd')], board: []};
  const amounts = {pot: null, toCall: BB(0.5), hero: BB(100), others: [BB(100)]};
  const table = (bet) => ({cards, amounts, seats: [seat({hero: true}), seat({bet})]});
  assert.strictEqual(analyzer.advance(table(1)), null);
  const unopened = analyzer.advance(table(1));
  assert.strictEqual(unopened.headline, 'Raise to 3');
  assert.strictEqual(analyzer.advance(table(3)), null);
  const facingRaise = analyzer.advance(table(3));
  assert.ok(facingRaise, 'advice must change when only the action changes');
  assert.notStrictEqual(facingRaise.headline, unopened.headline);
});

test('an unknown profile or position is rejected and changes nothing, so advice keeps working', () => {
  assert.throws(() => new Analyzer({profile: 'bogus'}), /profile must be one of/);
  const preflop = decodePng(path.join(__dirname, 'fixtures', 'clubgg-QsTd-preflop.png'));
  const analyzer = new Analyzer({iterations: 300});
  analyzer.analyze(preflop); analyzer.analyze(preflop);
  assert.throws(() => analyzer.configure({profile: 'bogus'}), /profile must be one of/);
  assert.throws(() => analyzer.configure({position: 'DEALER'}), /position must be one of/);
  assert.deepStrictEqual([analyzer.settings.profile, analyzer.settings.position], ['normal', 'BTN']);
  assert.strictEqual(analyzer.configure({profile: 'Loose'}).status, 'ready');
  assert.strictEqual(analyzer.settings.profile, 'loose');
});

test('pause drops the old advice, and the same hand is advised again when frames return', () => {
  const preflop = decodePng(path.join(__dirname, 'fixtures', 'clubgg-QsTd-preflop.png'));
  const analyzer = new Analyzer({iterations: 300});
  analyzer.analyze(preflop); analyzer.analyze(preflop);
  assert.strictEqual(analyzer.analyze(preflop).status, 'ready');
  const paused = analyzer.pause('Window closed');
  assert.deepStrictEqual([paused.status, paused.message, paused.shown], ['waiting', 'Window closed', null]);
  assert.strictEqual(analyzer.pause('Window closed'), null);
  assert.strictEqual(analyzer.configure({position: 'BB'}).status, 'waiting'); // nothing stale is re-advised
  analyzer.analyze(preflop); analyzer.analyze(preflop);
  assert.strictEqual(analyzer.analyze(preflop).status, 'ready');
});

test('a window narrower than the scanner can read asks to be enlarged', () => {
  const small = {width: MIN_WIDTH - 1, height: 1800, data: new Uint8ClampedArray((MIN_WIDTH - 1) * 1800 * 4).fill(90)};
  assert.match(new Analyzer().analyze(small).message, /Window too small/);
});

test('overlay server: serves the page, streams state, rejects settings from other origins', async () => {
  const port = 38000 + Math.floor(Math.random() * 1000);
  const analyzer = new Analyzer({position: 'BTN'});
  const {server} = await startServer(analyzer, port);
  const request = (method, p, headers = {}, body = '') => new Promise((resolve, reject) => {
    const req = http.request({host: '127.0.0.1', port, method, path: p, headers}, (res) => {
      let text = '';
      res.on('data', (c) => { text += c; if (p === '/events') { res.destroy(); resolve({status: res.statusCode, text}); } });
      res.on('end', () => resolve({status: res.statusCode, text}));
    });
    req.on('error', (e) => (p === '/events' ? undefined : reject(e)));
    req.end(body);
  });
  try {
    assert.match((await request('GET', '/')).text, /Mirror advisor/);
    assert.match((await request('GET', '/events')).text, /"status":"waiting"/);
    assert.strictEqual((await request('GET', '/', {host: 'evil.example'})).status, 403);
    assert.strictEqual((await request('POST', '/config', {origin: 'http://evil.example'}, '{}')).status, 403);
    const bad = await request('POST', '/config', {origin: `http://127.0.0.1:${port}`}, '{"profile":"nope"}');
    assert.deepStrictEqual([bad.status, analyzer.settings.profile], [400, 'normal']);
    assert.strictEqual((await request('POST', '/config', {origin: `http://127.0.0.1:${port}`}, '{"position":"CO"}')).status, 204);
    assert.strictEqual(analyzer.settings.position, 'CO');
  } finally {
    server.closeAllConnections();
    server.close();
  }
});

test('Analyzer: a frame that stops moving still gets advised once fed again (the stale-advice bug)', () => {
  const analyzer = new Analyzer({iterations: 300});
  const preflop = decodePng(path.join(__dirname, 'fixtures', 'clubgg-QsTd-preflop.png'));
  const flop = decodePng(path.join(__dirname, 'fixtures', 'mirror-clubgg-KsTc-2d5h5c-flop.png'));
  analyzer.analyze(preflop); analyzer.analyze(preflop); analyzer.analyze(preflop);
  assert.ok(analyzer.settled);
  analyzer.analyze(preflop); // last animation frame, then the screen stops changing
  analyzer.analyze(flop);
  assert.ok(!analyzer.settled, 'a new reading waits for its confirming look');
  const state = analyzer.analyze(flop); // the live loop re-feeds the unchanged frame while unsettled
  assert.ok(analyzer.settled);
  assert.strictEqual(state.shown.hole, 'Ks Tc');
  assert.strictEqual(state.shown.board, '2d 5h 5c');
});

// ---- speed + reliability pass ----
const {diagnose} = require('../tools/mirror-advisor/lib/diagnose.js');
const {isBlank} = require('../tools/mirror-advisor/lib/frame.js');
const {runLoop, CONFIRM_DELAY_MS, RESCAN_MS} = require('../tools/mirror-advisor/lib/loop.js');
const amountsReader = require('../src/amounts.js');
const seatsReader = require('../src/seats.js');

const readFrame = (img) => { const cards = scan(img); return {cards, amounts: amountsReader.read(img, cards), seats: seatsReader.readSeats(img, cards)}; };
const COVERED = decodePng(path.join(__dirname, 'fixtures', 'mirror-quicktime-controls-over-hand.png'));
const FLOP = decodePng(path.join(__dirname, 'fixtures', 'mirror-pokerstars-5c2s-Qc7c4sKd.png'));

test('diagnose: a fully read table has no problems', () => {
  assert.deepStrictEqual(diagnose(readFrame(FLOP)), []);
});

test('diagnose: QuickTime controls over the hand (real frame) say so instead of "no hand"', () => {
  const problems = diagnose(readFrame(COVERED));
  assert.match(problems[0], /board is visible but your cards are not.*mouse pointer/);
  assert.strictEqual(new Analyzer().analyze(COVERED), null); // first look only; second confirms
  const state = (() => { const a = new Analyzer(); a.analyze(COVERED); return a.analyze(COVERED); })();
  // The top-left badge still shows the hand the QuickTime controls cover, so it is read from there.
  assert.strictEqual(state.shown.hole, '5c 2s');
});

test('diagnose names each unread piece', () => {
  const read = {cards: {hole: [{rank: '5', suit: null}, {rank: 'K', suit: 's'}], board: [{rank: 'Q', suit: 'c'}, {rank: '7', suit: null}, {rank: '4', suit: 's'}]},
    amounts: {pot: null, toCall: null, hero: {value: 100, unit: 'chips'}}, seats: [{hero: false, backsUnclear: true}]};
  const text = diagnose(read).join('\n');
  for (const re of [/card 1 \(suit\)/, /Board only partly read: card 2/, /chips, not big blinds/, /No seats|Your seat was not found/, /card backs are unclear/]) assert.match(text, re);
  assert.deepStrictEqual(diagnose({cards: {hole: [], board: []}, amounts: {}, seats: []}).slice(0, 2).map((p) => p.slice(0, 25)), ['Your cards were not found', 'Your stack was not read.']);
});

test('warnings: banner lists unread/shaky hole cards, pot mismatch and unclear backs; nothing for a clean table or after a fold', () => {
  const {warnings} = require('../tools/mirror-advisor/lib/warnings.js');
  assert.deepStrictEqual(warnings(readFrame(FLOP), {status: 'ready'}), []);
  const read = {cards: {hole: [{rank: 'K', suit: 's', shaky: true}, {rank: '5', suit: null}], board: [{rank: 'Q', suit: 'c'}, {rank: '7', suit: 'd'}, {rank: '4', suit: 's'}]},
    amounts: {pot: null}, seats: [{backsUnclear: true}]};
  const w = warnings(read, {status: 'ready'});
  assert.deepStrictEqual(w.map((x) => x.key), ['hole1-unread', 'pot-unread', 'hole0-shaky', 'backs']);
  assert.match(w[0].text, /2nd card was not read.*Tap/);
  assert.strictEqual(warnings({...read, cards: {hole: [{rank: 'K', suit: 's'}, {rank: '5', suit: 'c'}], board: []}, seats: []}, {status: 'partial', flag: 'pot-mismatch'})[0].key, 'pot-mismatch');
  assert.deepStrictEqual(warnings({...read, folded: true}, {status: 'ready'}), []);
  assert.deepStrictEqual(warnings(read, {status: 'folded'}), []);
});

test('a black picture is reported as black, not as "window too small"', () => {
  const black = {width: 700, height: 480, data: new Uint8ClampedArray(700 * 480 * 4)};
  assert.ok(isBlank(black) && !isBlank(TABLE));
  assert.match(new Analyzer().analyze(black).message, /picture is black/);
});

test('fingerprint moves when only a small label changes', () => {
  const copy = {...FLOP, data: new Uint8ClampedArray(FLOP.data)};
  const before = fingerprint(copy);
  for (let y = 1000; y < 1014; y += 2) for (let x = 300; x < 330; x += 3) copy.data[(y * copy.width + x) * 4] ^= 0x80;
  assert.notStrictEqual(fingerprint(copy), before);
});

/** A fake clock + frame source for the capture loop. `frames[i]` is the capture at tick i (an Error throws). */
function harness(frames, {analyzerSettled = true, interval = 500, windowsList = [{id: 7, owner: 'QuickTime Player', title: 'Movie Recording', layer: 0, w: 400, h: 900}], listDelay = 0} = {}) {
  let t = 0, i = 0, listCalls = 0; const sleeps = [], broadcasts = [], logs = [], signal = {stopped: false};
  const analyzer = new Analyzer();
  const windows = {
    listWindows: async () => { listCalls++; t += listDelay; return windowsList; },
    pickWindow: (list) => list[0] || null,
    captureWindow: async () => { const f = frames[Math.min(i++, frames.length - 1)]; t += 50; if (f instanceof Error) throw f; return f; },
  };
  const deps = {analyzer, broadcast: (s) => broadcasts.push(s), windows, prepareFrame: (x) => x, fingerprint: (x) => x.id, now: () => t, log: (m) => logs.push(m),
    sleep: async (ms) => { sleeps.push(ms); t += ms; if (i >= frames.length + 1 || sleeps.length > 40) signal.stopped = true; }};
  return {deps, signal, sleeps, broadcasts, logs, analyzer, listCalls: () => listCalls, run: () => runLoop(deps, {interval, trimTop: 0}, signal)};
}

const still = () => ({id: 'a', width: 10, height: 10, data: new Uint8ClampedArray(400).fill(80)});

test('loop: frame time counts toward the interval', async () => {
  const h = harness([still()], {interval: 500});
  Object.defineProperty(h.analyzer, 'settled', {get: () => true});
  await h.run();
  assert.strictEqual(h.sleeps[0], 450, 'captured in 50 ms, so only 450 ms remain of the 500 ms interval');
});

test('loop: while a new reading waits for its second look, the next frame is taken fast', async () => {
  const h = harness([still()], {interval: 500});
  Object.defineProperty(h.analyzer, 'settled', {get: () => false});
  h.analyzer.analyze = () => null;
  await h.run();
  assert.ok(h.sleeps.length && h.sleeps.every((ms) => ms <= CONFIRM_DELAY_MS), `waits: ${h.sleeps.slice(0, 4)}`);
});

test('loop: an unchanged frame is skipped, but still re-scanned every RESCAN_MS', async () => {
  const h = harness([still()], {interval: 500});
  let scans = 0, t = 0;
  Object.defineProperty(h.analyzer, 'settled', {get: () => true});
  h.analyzer.analyze = () => { scans++; return null; };
  h.deps.now = () => t;
  h.deps.sleep = async (ms) => { t += ms + 50; if (t > 6000) h.signal.stopped = true; }; // 50 ms to capture + the wait
  await h.run();
  assert.ok(scans >= 2 && scans <= 6, `scans over 6 s of an unchanged picture (about one per ${RESCAN_MS} ms): ${scans}`);
});

test('loop: a capture failure shows the reason, relists windows at once, and recovers', async () => {
  const ok = {id: 'a', width: 10, height: 10, data: new Uint8ClampedArray(400).fill(80)};
  const h = harness([ok, new Error('screencapture failed: could not create image'), ok]);
  await h.run();
  const failure = h.analyzer.state;
  assert.ok(h.logs.some((m) => /grant Screen Recording/.test(m)));
  assert.ok(h.listCalls() >= 2, 'window list re-read after the failure');
  assert.ok(failure.status === 'waiting');
});

test('loop: no window found says so once and keeps looking', async () => {
  const h = harness([{id: 'x', width: 10, height: 10, data: new Uint8ClampedArray(400)}], {windowsList: []});
  await h.run();
  assert.strictEqual(h.logs.filter((m) => /No mirrored iPhone window/.test(m)).length, 1);
  assert.match(h.analyzer.state.message, /No mirrored iPhone window/);
});

test('chips-mode table: with the big blind set, amounts are converted and advised; without it, nothing is invented', () => {
  const {Analyzer} = require('../tools/mirror-advisor/lib/analyzer.js');
  const a = new Analyzer({position: 'BTN'});
  assert.throws(() => a.configure({bb: -1}), /positive/);
  assert.throws(() => a.configure({bb: 'x'}), /positive/);
  a.configure({bb: '2'});
  assert.strictEqual(a.settings.bb, 2);
  a.configure({bb: ''});
  assert.strictEqual(a.settings.bb, null);
});

test('chips-mode frame (reader stubbed): a set big blind turns chips into BB and the spot is advised', () => {
  const amountsReader = require('../src/amounts.js');
  const {Analyzer} = require('../tools/mirror-advisor/lib/analyzer.js');
  const real = amountsReader.read;
  const chips = (v) => ({value: v, unit: 'chips'});
  amountsReader.read = (img, cards, opts = {}) => ({chips: true, pot: chips(40), toCall: chips(0), hero: opts.chipStacks ? chips(400) : null, others: []});
  try {
    const img = prepareFrame(inWindow(TABLE), {trimTop: 40});
    const off = new Analyzer({}); off.analyze(img);
    assert.strictEqual(off.analyze(img) || off.state, off.state);
    assert.strictEqual(off.state.status, 'partial');
    assert.match(off.state.message, /--bb/);
    const on = new Analyzer({bb: 2}); on.analyze(img); on.analyze(img);
    const state = on.analyze(img) || on.state;
    assert.strictEqual(state.status, 'ready');
    assert.ok(!state.assumptions.some((x) => /stack 100BB/.test(x)), 'the 400-chip stack is read as 200 BB, not defaulted');
  } finally { amountsReader.read = real; }
});

// ---- folded-hand equity ----
/** A copy of `img` with the hero's hole cards painted over in table green, as after a fold. */
function withoutHole(img) {
  const out = {width: img.width, height: img.height, data: new Uint8ClampedArray(img.data)};
  const boxes = scan(img).hole.map((c) => c.box);
  const x0 = Math.min(...boxes.map((b) => b.x)) - 20, x1 = Math.max(...boxes.map((b) => b.x + b.w)) + 20, y0 = boxes[0].y - 40, y1 = boxes[0].y + 200;
  for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) out.data.set([20, 90, 50, 255], (y * out.width + x) * 4);
  return out;
}

test('Analyzer: after the hero folds the held hand is shown with its equity until the next deal', () => {
  const flop = decodePng(path.join(__dirname, 'fixtures', 'table-qd6c-3c5sAs3s.png'));
  const gone = withoutHole(flop);
  assert.strictEqual(scan(gone).hole.length, 0, 'the painted frame has no hand');
  const analyzer = new Analyzer({iterations: 400});
  analyzer.analyze(flop); analyzer.analyze(flop);
  const badge = require('../src/hud.js').readHandBadge;
  require('../src/hud.js').readHandBadge = () => null; // the top-left hand pill is gone too, as when no cards are dealt to the hero
  let state;
  try { analyzer.analyze(gone); state = analyzer.analyze(gone); } finally { require('../src/hud.js').readHandBadge = badge; }
  assert.strictEqual(state.status, 'folded');
  assert.strictEqual(state.shown.hole, 'Qd 6c');
  assert.strictEqual(state.shown.board, '3c 5s As 3s');
  assert.ok(state.equity > 0 && state.equity < 1);
  assert.ok(!state.problems.some((p) => /cards were not found|not visible|Your stack/.test(p)), 'no "no hand found" noise after a fold');
});

test('Analyzer: nothing is held when the board clears, after an all-in, or when the hand was never read', () => {
  const flop = decodePng(path.join(__dirname, 'fixtures', 'mirror-clubgg-KsTc-2d5h5c-flop.png'));
  const hand = [card('K', 's'), card('T', 'c')];
  const a = new Analyzer();
  assert.strictEqual(a.holdFolded({hole: []}, 3, {}), false, 'never read: not a fold');
  a.holdFolded({hole: hand}, 3, {hero: BB(20)});
  assert.strictEqual(a.holdFolded({hole: []}, 4, {}), true, 'the board ran out: still held');
  assert.strictEqual(a.holdFolded({hole: [hand[0]]}, 4, {}), false, 'a half-read hand is not a fold');
  assert.strictEqual(a.holdFolded({hole: []}, 0, {}), false, 'board cleared: the hand is over');
  assert.strictEqual(a.holdFolded({hole: []}, 3, {}), false, 'and the old hand is forgotten');
  a.holdFolded({hole: hand}, 3, {hero: BB(0)});
  assert.strictEqual(a.holdFolded({hole: []}, 3, {}), false, 'all-in: cards stay on screen, not a fold');
  void flop;
});

test('Analyzer: a folded hand is re-estimated as the board runs out, and its equity is sane', () => {
  const analyzer = new Analyzer({iterations: 1500});
  const held = [card('A', 's'), card('A', 'h')];
  const seats = [seat({hero: true}), seat({}), seat({})];
  const read = (board) => ({cards: {hole: held, board}, amounts: {pot: BB(10), toCall: null, hero: null, others: []}, seats, folded: true});
  analyzer.advance(read([])); const pre = analyzer.advance(read([]));
  assert.strictEqual(pre.status, 'folded');
  assert.ok(pre.equity > 0.55, `aces beat two top-20% ranges (${pre.equity})`);
  assert.strictEqual(pre.share, +(pre.equity * 10).toFixed(2));
  const board = [card('K', 'd'), card('K', 'c'), card('K', 'h')];
  analyzer.advance(read(board)); const flop = analyzer.advance(read(board));
  assert.match(flop.shown.board, /Kd Kc Kh/);
  assert.notStrictEqual(flop.equity, pre.equity);
});

test('folded spot: no opponents left shows no panel, and never an action', () => {
  const seats = [seat({hero: true})];
  const spot = buildFoldedSpot({hole: [card('7', 's'), card('2', 'd')], board: []}, {pot: BB(3)}, seats, {}, [null]);
  assert.strictEqual(spot.status, 'waiting');
  const state = summarize(spot, null);
  assert.match(state.message, /nobody is left/);
  assert.strictEqual(state.action, undefined);
});

test('foldedEquity accepts a profile name or the profiler\'s profile object', () => {
  const {foldedEquity} = require('../tools/mirror-advisor/lib/advice.js');
  const C = require('../src/core.js');
  const inp = {hole: [C.parseCard('As'), C.parseCard('Ah')], board: [], opponents: 2, pot: 6};
  const byName = foldedEquity({...inp, profile: 'normal'}, {iterations: 300});
  const byObject = foldedEquity({...inp, profile: {...C.PROFILES.tight}}, {iterations: 300});
  assert.strictEqual(byName.pct, 20);
  assert.strictEqual(byObject.pct, C.PROFILES.tight.postflopRaised);
});

test('a card picked by hand replaces a read card, refuses a duplicate, and can be undone', () => {
  const preflop = decodePng(path.join(__dirname, 'fixtures', 'clubgg-QsTd-preflop.png'));
  const analyzer = new Analyzer({position: 'BTN', iterations: 300});
  assert.throws(() => analyzer.setCard('hole', 0, {rank: 'A', suit: 's'}), /no table/);
  analyzer.analyze(preflop);
  analyzer.analyze(preflop);
  const set = analyzer.setCard('hole', 1, {rank: '9', suit: 'h'});
  assert.strictEqual(set.shown.hole, 'Qs 9h');
  assert.deepStrictEqual(set.picked.hole, [false, true]);
  assert.throws(() => analyzer.setCard('hole', 1, {rank: 'Q', suit: 's'}), /already on the table/);
  assert.throws(() => analyzer.setCard('hole', 2, {rank: 'A', suit: 's'}), /no hole card/);
  assert.throws(() => analyzer.setCard('hole', 0, {rank: 'X', suit: 's'}), /a card is/);
  assert.strictEqual(analyzer.setCard('hole', 1, null).shown.hole, 'Qs Td');
});

test('a hole card covered by the win-streak flame keeps its held value; a fresh deal is not filled', () => {
  const analyzer = new Analyzer({iterations: 100});
  const c = (rank, suit) => ({rank, suit});
  analyzer.held = {hole: [c('T', 'c'), c('4', 'h')], key: 'Tc4h', boardCount: 0};
  const key = (h) => h.map((x) => (x.rank || '?') + (x.suit || '?')).join('');
  assert.strictEqual(key(analyzer.fillCovered([c('T', 'c'), c(null, null)], 0)), 'Tc4h');
  assert.strictEqual(key(analyzer.fillCovered([c('T', null), c('4', 'h')], 1)), 'Tc4h');
  assert.strictEqual(key(analyzer.fillCovered([c('T', 'c'), c('9', null)], 0)), 'Tc9?'); // covered slot disagrees: new hand
  assert.strictEqual(key(analyzer.fillCovered([c('K', 's'), c(null, null)], 0)), 'Ks??'); // no card matches the held hand
  analyzer.held.boardCount = 3;
  assert.strictEqual(key(analyzer.fillCovered([c('T', 'c'), c(null, null)], 0)), 'Tc??'); // board shrank: next hand
});

test('a hand that left the screen preflop is not used to fill the next deal', () => {
  const analyzer = new Analyzer({iterations: 100});
  const c = (rank, suit) => ({rank, suit});
  analyzer.held = {hole: [c('T', 'c'), c('4', 'h')], key: 'Tc4h', boardCount: 0};
  assert.strictEqual(analyzer.holdFolded({hole: [], board: []}, 0, {}), true);
  assert.deepStrictEqual(analyzer.fillCovered([c('T', 'c'), c(null, null)], 0), [c('T', 'c'), c(null, null)]);
});

test('a postflop ready hand carries a live equity readout; preflop has none (players yet to act are not known to be in)', () => {
  const pre = new Analyzer({position: 'BTN', iterations: 500});
  const preImg = decodePng(path.join(__dirname, 'fixtures', 'clubgg-QsTd-preflop.png'));
  pre.analyze(preImg); pre.analyze(preImg);
  assert.strictEqual(pre.analyze(preImg).live, null);
  const flop = new Analyzer({position: 'BTN', iterations: 500});
  const img = decodePng(path.join(__dirname, 'fixtures', 'mirror-pokerstars-5c2s-Qc7c4sKd.png'));
  flop.analyze(img); flop.analyze(img);
  const state = flop.analyze(img) || flop.state;
  assert.strictEqual(state.status, 'ready');
  assert.ok(state.live && state.live.equity > 0 && state.live.equity < 1, JSON.stringify(state.live));
  assert.ok(state.live.players >= 1 && state.live.rangePct > 0 && state.live.hand);
});

test('--record-only keeps the session log and shows nothing while you play', () => {
  const {parseArgs, liveParts, terminalLine} = require('../tools/mirror-advisor/cli.js');
  const opts = parseArgs(['--record-only', '--open']);
  const parts = liveParts(opts);
  assert.deepStrictEqual(parts, {overlay: false, printAdvice: false, profiling: false, bot: false, names: false, sessionLog: true});
  assert.strictEqual(terminalLine({status: 'ready', headline: 'Raise 3 BB', shown: {hole: 'AsKs'}}, parts), null);
  assert.strictEqual(terminalLine({status: 'folded', equity: 0.4, shown: {hole: 'AsKs'}}, parts), null);
  assert.strictEqual(terminalLine({status: 'paused', message: 'Window too small'}, parts), 'Window too small');
  assert.throws(() => parseArgs(['--record-only', '--no-session-log']), /session log/);
  assert.throws(() => parseArgs(['--record-only', '--image', 'x.png']), /live session/);
  const normal = liveParts(parseArgs([]));
  assert.ok(normal.overlay && normal.printAdvice && normal.profiling && normal.bot && normal.names && normal.sessionLog);
  assert.match(terminalLine({status: 'ready', headline: 'Fold', shown: {hole: '7d2c', board: ''}}, normal), /Fold/);
});
