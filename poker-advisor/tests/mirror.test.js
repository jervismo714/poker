const test = require('node:test');
const assert = require('node:assert');
const http = require('http');
const path = require('path');
const {decodePng} = require('./png.js');
const {decodePngBuffer} = require('../src/png.js');
const {encodePng} = require('../tools/mirror-advisor/lib/pngenc.js');
const {prepareFrame, fingerprint} = require('../tools/mirror-advisor/lib/frame.js');
const {pickWindow} = require('../tools/mirror-advisor/lib/windows.js');
const {buildSpot} = require('../tools/mirror-advisor/lib/advice.js');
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
  analyzer.analyze(preflop);
  assert.strictEqual(analyzer.analyze(preflop).status, 'ready');
  const paused = analyzer.pause('Window closed');
  assert.deepStrictEqual([paused.status, paused.message, paused.shown], ['waiting', 'Window closed', null]);
  assert.strictEqual(analyzer.pause('Window closed'), null);
  assert.strictEqual(analyzer.configure({position: 'BB'}).status, 'waiting'); // nothing stale is re-advised
  analyzer.analyze(preflop);
  assert.strictEqual(analyzer.analyze(preflop).status, 'ready');
});

test('a window narrower than the scanner can read asks to be enlarged', () => {
  const small = {width: MIN_WIDTH - 1, height: 1800, data: new Uint8ClampedArray((MIN_WIDTH - 1) * 1800 * 4)};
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
  analyzer.analyze(preflop); analyzer.analyze(preflop);
  assert.ok(analyzer.settled);
  analyzer.analyze(preflop); // last animation frame, then the screen stops changing
  analyzer.analyze(flop);
  assert.ok(!analyzer.settled, 'a new reading waits for its confirming look');
  const state = analyzer.analyze(flop); // the live loop re-feeds the unchanged frame while unsettled
  assert.ok(analyzer.settled);
  assert.strictEqual(state.shown.hole, 'Ks Tc');
  assert.strictEqual(state.shown.board, '2d 5h 5c');
});
