const test = require('node:test');
const assert = require('node:assert');
const http = require('http');
const path = require('path');
const {decodePng} = require('./png.js');
const {decodePngBuffer} = require('../tools/mirror-advisor/lib/png.js');
const {encodePng} = require('../tools/mirror-advisor/lib/pngenc.js');
const {prepareFrame, fingerprint} = require('../tools/mirror-advisor/lib/frame.js');
const {pickWindow} = require('../tools/mirror-advisor/lib/windows.js');
const {buildSpot} = require('../tools/mirror-advisor/lib/advice.js');
const {Analyzer} = require('../tools/mirror-advisor/lib/analyzer.js');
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

test('buildSpot waits for readable cards and withholds advice when postflop amounts are missing', () => {
  const card = (rank, suit) => ({rank, suit});
  const none = {pot: null, toCall: null, hero: null, others: []};
  assert.strictEqual(buildSpot({hole: [], board: []}, none).status, 'waiting');
  assert.strictEqual(buildSpot({hole: [card('A', 'h'), card(null, null)], board: []}, none).status, 'waiting');
  const flop = {hole: [card('A', 'h'), card('K', 'h')], board: [card('2', 'c'), card('7', 'd'), card('9', 's')]};
  assert.match(buildSpot(flop, none).reason, /pot.*bet to call.*your stack/);
  const spot = buildSpot(flop, {pot: {value: 6, unit: 'BB'}, toCall: {value: 2, unit: 'BB'}, hero: {value: 90, unit: 'BB'}, others: [{value: 80, unit: 'BB'}]});
  assert.deepStrictEqual([spot.status, spot.kind, spot.inp.opponents, spot.inp.pot], ['ready', 'postflop', 1, 6]);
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
  assert.match(moved.assumptions.join(' '), /UTG|BB|SB|BTN|HJ|CO|LJ/);
  assert.strictEqual(moved.street, 'preflop');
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
    assert.strictEqual((await request('POST', '/config', {origin: 'http://evil.example'}, '{}')).status, 403);
    assert.strictEqual((await request('POST', '/config', {origin: `http://127.0.0.1:${port}`}, '{"position":"CO"}')).status, 204);
    assert.strictEqual(analyzer.settings.position, 'CO');
  } finally {
    server.closeAllConnections();
    server.close();
  }
});
