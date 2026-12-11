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

test('reads the VPIP badge of every seat on a full ClubGG table; a dim badge is unknown, never wrong', () => {
  const img = decodePngBuffer(fs.readFileSync(path.join(__dirname, 'fixtures', 'clubgg-9seat-vpip-badges.png')));
  const seats = readSeats(img, scan(img));
  const read = Object.fromEntries(seats.map((s) => [s.stack, readVpip(img, s)]));
  assert.deepStrictEqual(read, {12.7: 83, 14: 33, 7.5: 0, 26.6: 23, 4: 40, 7.9: null, 14.7: 66, 15.9: 66, 4.6: 15});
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
