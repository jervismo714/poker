const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const {decodePngBuffer} = require('../src/png.js');
const {scan} = require('../src/scanner.js');
const {readSeats} = require('../src/seats.js');
const {readVpip} = require('../src/vpip.js');
const {profileForSpot} = require('../tools/mirror-advisor/lib/villain.js');
const {classify, targetKind} = require('../tools/mirror-advisor/lib/exploit.js');

test('reads the VPIP badge of every seat on a full ClubGG table; a dim or 0 badge is unknown, never wrong', () => {
  const img = decodePngBuffer(fs.readFileSync(path.join(__dirname, 'fixtures', 'clubgg-9seat-vpip-badges.png')));
  const seats = readSeats(img, scan(img));
  const read = Object.fromEntries(seats.map((s) => [s.stack, readVpip(img, s)]));
  assert.deepStrictEqual(read, {12.7: 83, 14: 33, 7.5: null, 26.6: 23, 4: 40, 7.9: null, 14.7: 66, 15.9: 66, 4.6: 15});
});

test('a table badge prices an opponent when no hands have been counted', () => {
  const {profile, notes} = profileForSpot([{stats: null, badge: 66, label: 'Player 1'}], 'normal');
  assert.match(profile.name, /badge: VPIP 66%/);
  assert.ok(profile.opener > 0 || Object.keys(profile).length > 3);
  assert.match(notes[0], /table badge/);
  assert.strictEqual(profileForSpot([{stats: null, badge: null, label: 'Player 1'}], 'normal').profile, 'normal');
});

test('exploit classes from the badge alone: loose is a station, tight a nit, the middle nothing', () => {
  assert.strictEqual(classify(null, 66), 'station');
  assert.strictEqual(classify(null, 12), 'nit');
  assert.strictEqual(classify(null, 25), null);
  assert.strictEqual(targetKind([{stats: null, badge: 40, action: 'in', amount: 0}, {stats: null, badge: 66, action: 'in', amount: 0}]), 'station');
});

test('a hidden digit reads as unknown, never as the digit that is left (66 is not 6)', () => {
  const img = decodePngBuffer(fs.readFileSync(path.join(__dirname, 'fixtures', 'clubgg-9seat-vpip-badges.png')));
  const seats = readSeats(img, scan(img));
  const seat = seats.find((s) => s.stack === 14.7);
  const p = seat.plate, t = (p.y1 - p.y0) / 2.8;
  for (const side of [0, 1]) { // hide the left digit, then the right one
    const copy = {...img, data: Uint8ClampedArray.from(img.data)};
    const x0 = side ? Math.round(p.x0) : Math.round(p.x0 - 0.85 * t), x1 = side ? Math.round(p.x0 + 0.85 * t) : Math.round(p.x0);
    for (let y = Math.round(p.y0 - 1.55 * t); y < Math.round(p.y0 - 0.05 * t); y++) for (let x = x0; x < x1; x++) copy.data.set([20, 40, 30, 255], (y * img.width + x) * 4);
    assert.strictEqual(readVpip(copy, seat), null, `side ${side}`);
  }
});

test('Analyzer latches a seat badge after two matching reads and holds it for the hand', () => {
  const {Analyzer} = require('../tools/mirror-advisor/lib/analyzer.js');
  const a = new Analyzer({});
  const seat = {x: 0.9, y: 0.4};
  assert.strictEqual(a.latchVpip(seat, 66), null);
  assert.strictEqual(a.latchVpip(seat, 6), null);   // one odd read restarts the count
  assert.strictEqual(a.latchVpip(seat, 66), null);
  assert.strictEqual(a.latchVpip(seat, 66), 66);
  assert.strictEqual(a.latchVpip(seat, 6), 66);     // held for the rest of the hand
  a.vpipLatch.clear();
  assert.strictEqual(a.latchVpip(seat, null), null);
});
