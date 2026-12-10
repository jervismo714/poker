const test = require('node:test');
const assert = require('node:assert');
const path = require('path');
const {decodePng} = require('./png.js');
const {scan} = require('../src/scanner.js');
const Seats = require('../src/seats.js');
const {readName, sameName, distance} = require('../tools/mirror-advisor/lib/names.js');
const {recognizeName, enlarge} = require('../tools/mirror-advisor/lib/ocr.js');
const {OpponentProfiler} = require('../tools/mirror-advisor/lib/profiler.js');
const {Analyzer} = require('../tools/mirror-advisor/lib/analyzer.js');

// Jervis's ClubGG table, 8 opponents (muklo13, Ciucky, famaxs, klays wrong, Val papa, kk10777, miguelcara, Brandon3333) and the hero.
const FRAME = decodePng(path.join(__dirname, 'fixtures', 'mirror-clubgg-8-opponent-names.png'));
const readFrame = (img) => Seats.readSeats(img, scan(img)).map((s) => ({...s, name: s.hero ? null : readName(img, s)}));

/** The picture shrunk by `k` (box filter): what a smaller mirror window shows. */
function shrink(img, k) {
  const w = Math.floor(img.width * k), h = Math.floor(img.height * k), data = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const sum = [0, 0, 0, 0]; let n = 0;
      for (let sy = Math.floor(y / k); sy < Math.min(img.height, Math.ceil((y + 1) / k)); sy++) {
        for (let sx = Math.floor(x / k); sx < Math.min(img.width, Math.ceil((x + 1) / k)); sx++) { for (let c = 0; c < 4; c++) sum[c] += img.data[(sy * img.width + sx) * 4 + c]; n++; }
      }
      for (let c = 0; c < 4; c++) data[(y * w + x) * 4 + c] = sum[c] / n;
    }
  }
  return {width: w, height: h, data};
}

test('every opponent plate on the real ClubGG frame gives a name picture, and no two names look alike', () => {
  const seats = readFrame(FRAME).filter((s) => !s.hero);
  assert.strictEqual(seats.length, 8);
  assert.ok(seats.every((s) => s.name), 'all names found (white and gold text, with the sitting-out banner above two of them)');
  for (const a of seats) for (const b of seats) if (a !== b) assert.ok(distance(a.name.sig, b.name.sig) > 0.5, 'different players must never match');
  assert.ok(seats.every((s) => s.name.image.height < 40 && s.name.image.width > 60), 'a tight crop of the name only');
});

test('the same name at a smaller window size still matches the same player, never another', () => {
  const big = readFrame(FRAME).filter((s) => !s.hero), small = readFrame(shrink(FRAME, 0.95)).filter((s) => !s.hero);
  assert.strictEqual(small.length, 8);
  for (const a of big) {
    const same = small.find((b) => Math.hypot(a.x - b.x, a.y - b.y) < 0.03);
    assert.ok(same && sameName(a.name.sig, same.name.sig), `seat at ${a.x.toFixed(2)},${a.y.toFixed(2)}`);
    for (const b of small) if (b !== same) assert.ok(!sameName(a.name.sig, b.name.sig));
  }
});

test('no name text (an empty crop) reads as null, not as a name', () => {
  const blank = {width: 400, height: 400, data: new Uint8ClampedArray(400 * 400 * 4).fill(20)};
  assert.strictEqual(readName(blank, {plate: {x0: 100, y0: 200, x1: 220, y1: 260}}), null);
});

// --- profiler: a new name at a seat is a new player ---

const NAME_A = [...Array(192)].map((_, i) => String(10 + ((i * 7) % 80)).padStart(2, '0')).join('');
const NAME_B = [...Array(192)].map((_, i) => String(10 + ((i * 13 + (i % 5) * 29) % 80)).padStart(2, '0')).join('');
const pic = {width: 4, height: 2, data: new Uint8ClampedArray(32)};
const seatFrame = (name, hands) => {
  const seats = [{x: 0.2, y: 0.85, hero: true, hasCards: true}, {x: 0.5, y: 0.3, hero: false, hasCards: true, stack: 50, unit: 'BB', bet: 3, name: name && {sig: name, image: pic}}];
  return {hand: hands, seats, actions: [null, {action: 'raise', amount: 3, certainty: 'read'}], boardCount: 0};
};

test('same name keeps one profile; a different name for 4 frames in a row starts a fresh one; a short blip does not', () => {
  assert.ok(distance(NAME_A, NAME_B) > 0.5);
  const p = new OpponentProfiler();
  for (let hand = 1; hand <= 3; hand++) p.observe(seatFrame(NAME_A, hand));
  p.commit();
  const before = p.find(0.5, 0.3);
  assert.strictEqual(before.hands, 3);
  const id = before.id;
  for (let i = 0; i < 3; i++) p.observe(seatFrame(NAME_B, 4));      // a blip: three frames
  p.observe(seatFrame(NAME_A, 4));                                   // and the old name is back
  assert.strictEqual(p.find(0.5, 0.3).id, id);
  for (let i = 0; i < 4; i++) p.observe(seatFrame(NAME_B, 5));      // somebody else sat down
  const fresh = p.find(0.5, 0.3);
  assert.notStrictEqual(fresh.id, id);
  assert.strictEqual(fresh.hands, 0);
  assert.strictEqual(p.seats.length, 1, 'the old player is gone from the seat');
});

test('frames with no readable name keep counting by seat, as before', () => {
  const p = new OpponentProfiler();
  for (let hand = 1; hand <= 3; hand++) p.observe(seatFrame(null, hand));
  p.commit();
  assert.strictEqual(p.seats.length, 1);
  assert.strictEqual(p.find(0.5, 0.3).hands, 3);
  assert.strictEqual(p.stats(p.seats[0]).named, false);
});

test('OCR text is kept only for the player whose name it was; a typed nickname still wins; the picture is never saved to the file', () => {
  const p = new OpponentProfiler();
  p.observe(seatFrame(NAME_A, 1));
  const seat = p.find(0.5, 0.3);
  assert.strictEqual(p.setText(seat.id, NAME_B, 'someone else'), false);
  assert.strictEqual(p.setText(seat.id, NAME_A, ' muklo13 '), true);
  assert.strictEqual(p.stats(seat).name, 'muklo13');
  p.setNickname(0.5, 0.3, 'fish');
  assert.strictEqual(p.stats(seat).name, 'fish');
  assert.ok(!JSON.stringify(p.toJSON()).includes('image'));
});

test('Analyzer asks OCR once per player and tells the overlay when a name arrives', async () => {
  const p = new OpponentProfiler();
  const asked = [];
  let told = 0;
  const analyzer = new Analyzer({}, {profiler: p, ocr: async (img) => { asked.push(img); return 'Ciucky'; }, onNames: () => told++});
  p.observe(seatFrame(NAME_A, 1));
  const seats = [{x: 0.5, y: 0.3, name: {sig: NAME_A, image: pic}}];
  analyzer.readNames(seats); analyzer.readNames(seats);
  await new Promise((r) => setImmediate(r));
  assert.deepStrictEqual([asked.length, told, p.find(0.5, 0.3).text], [1, 1, 'Ciucky']);
});

test('name OCR: enlarged picture keeps its pixels on a dark margin; off macOS it answers null', async () => {
  const big = enlarge({width: 2, height: 1, data: new Uint8ClampedArray([255, 255, 255, 255, 0, 0, 0, 255])});
  assert.deepStrictEqual([big.width, big.height], [2 * 3 + 16, 3 + 16]);
  assert.strictEqual(big.data[(8 * big.width + 8) * 4], 255, 'first pixel lands inside the margin');
  if (process.platform !== 'darwin') assert.strictEqual(await recognizeName(pic), null);
});

test('after a wipe the next player at the same place gets a new id, is OCR\'d and gets their own picture', async () => {
  const p = new OpponentProfiler();
  const asked = [];
  const analyzer = new Analyzer({}, {profiler: p, ocr: async () => { asked.push(1); return asked.length === 1 ? 'Alice' : 'Bob'; }});
  const view = (name) => [{x: 0.5, y: 0.3, name: {sig: name, image: pic}}];
  p.observe(seatFrame(NAME_A, 1));
  const first = p.find(0.5, 0.3).id;
  analyzer.readNames(view(NAME_A));
  await new Promise((r) => setImmediate(r));
  analyzer.nameImage(first);
  analyzer.wipeProfiles();
  p.observe(seatFrame(NAME_B, 1));
  const second = p.find(0.5, 0.3);
  assert.notStrictEqual(second.id, first);
  analyzer.readNames(view(NAME_B));
  await new Promise((r) => setImmediate(r));
  assert.deepStrictEqual([asked.length, second.text], [2, 'Bob']);
  assert.strictEqual(analyzer.nameImages.has(first), false);
});

test('a label over the name for a second does not cost the player their notes: the name coming back restores them', () => {
  const p = new OpponentProfiler();
  for (let hand = 1; hand <= 25; hand++) p.observe(seatFrame(NAME_A, hand));
  p.commit();
  const id = p.find(0.5, 0.3).id;
  for (let i = 0; i < 4; i++) p.observe(seatFrame(NAME_B, 26));      // "Call" drawn over the name
  assert.notStrictEqual(p.find(0.5, 0.3).id, id);
  for (let i = 0; i < 4; i++) p.observe(seatFrame(NAME_A, 26));      // the name is back
  const back = p.find(0.5, 0.3);
  assert.deepStrictEqual([back.id, back.hands, p.seats.length], [id, 25, 1]);
});

test('a parked player is forgotten after 90 seconds: a returning name then starts fresh', () => {
  let t = 1000;
  const p = new OpponentProfiler({now: () => t});
  for (let hand = 1; hand <= 3; hand++) p.observe(seatFrame(NAME_A, hand));
  p.commit();
  const id = p.find(0.5, 0.3).id;
  for (let i = 0; i < 4; i++) p.observe(seatFrame(NAME_B, 4));
  t += 91 * 1000;
  for (let i = 0; i < 4; i++) p.observe(seatFrame(NAME_A, 5));
  assert.notStrictEqual(p.find(0.5, 0.3).id, id);
});
