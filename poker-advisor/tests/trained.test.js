const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');
const core = require('../src/core.js');
const T = require('../src/trained.js');

const fixture = (name) => path.join(__dirname, 'fixtures', name);
const vectors = JSON.parse(fs.readFileSync(fixture('trained-vectors.json'), 'utf8'));
const strategy = JSON.parse(fs.readFileSync(fixture('trained-small-strategy.json'), 'utf8'));
const blueprint = T.parseBlueprint(zlib.gunzipSync(fs.readFileSync(fixture('trained-small.mwb.gz'))));
const abstraction = T.makeAbstraction(blueprint.header, core.evaluate);
const cfg = blueprint.header.cfg;

test('card buckets match the Python abstraction', () => {
  for (const { hole, board, bucket } of vectors.buckets) {
    assert.equal(abstraction.bucket(hole, board), bucket, `hole ${hole} board ${board}`);
  }
});

test('card buckets match Python on named edge cases', () => {
  assert.ok(vectors.edge.length >= 20);
  for (const { name, hole, board, bucket } of vectors.edge) assert.equal(abstraction.bucket(hole, board), bucket, name);
});

test('hand evaluator orders random hands exactly as the Python scorer does', () => {
  const rows = vectors.scores;
  for (let i = 1; i < rows.length; i++) {
    const [a, b] = [rows[i - 1], rows[i]];
    assert.equal(Math.sign(core.evaluate(a.cards) - core.evaluate(b.cards)), Math.sign(a.score - b.score));
  }
});

test('page and Python agree on the abstraction fingerprint', () => {
  assert.equal(T.EXPECTED_ABSTRACTION, vectors.abstraction);
  assert.equal(blueprint.header.abstraction, vectors.abstraction);
});

test('the loader refuses a file from another abstraction or format, or a truncated one', () => {
  const raw = zlib.gunzipSync(fs.readFileSync(fixture('trained-small.mwb.gz')));
  const withHeader = (change) => {
    const size = raw.readUInt32LE(4);
    const header = { ...JSON.parse(raw.subarray(8, 8 + size).toString()), ...change };
    const text = Buffer.from(JSON.stringify(header));
    const size4 = Buffer.alloc(4); size4.writeUInt32LE(text.length);
    return new Uint8Array(Buffer.concat([raw.subarray(0, 4), size4, text, raw.subarray(8 + size)]));
  };
  assert.throws(() => T.parseBlueprint(withHeader({ abstraction: 'deadbeef0000' })), /card abstraction/);
  assert.throws(() => T.parseBlueprint(withHeader({ abstraction: undefined })), /card abstraction/);
  assert.throws(() => T.parseBlueprint(withHeader({ version: 2 })), /Unsupported/);
  assert.throws(() => T.parseBlueprint(new Uint8Array(raw.subarray(0, raw.length - 5))), /incomplete/);
  assert.doesNotThrow(() => T.parseBlueprint(withHeader({})));
});

test('betting game matches Python: legal actions, raise targets, turn order', () => {
  for (const steps of vectors.games) {
    let game = new T.Game(cfg);
    for (const step of steps) {
      assert.equal(game.toMove, step.toMove);
      assert.equal(game.street, step.street);
      assert.equal(game.history, step.history);
      assert.deepEqual(game.legalActions(), step.legal);
      assert.deepEqual(game.raiseTargets(), step.targets);
      game = game.apply(step.choice);
    }
    assert.ok(game.done);
  }
});

test('blueprint rows round-trip within one quantisation step', () => {
  let checked = 0;
  for (const [key, probs] of Object.entries(strategy)) {
    const [seat, bucket, history] = key.split(':');
    const row = T.lookup(blueprint, +seat, +bucket, history);
    if (!row) continue; // near-uniform rows are dropped on export
    probs.forEach((p, i) => assert.ok(Math.abs(row[i] - p) < 0.01, `${key}: ${row} vs ${probs}`));
    checked++;
  }
  assert.ok(checked > 800);
});

test('advise returns the stored mix with chip amounts, or a reason to fall back', () => {
  const hole = core.parseCards('2c 2d'); // bucket 0, which the small fixture covers
  const ok = T.advise({ blueprint, abstraction, line: '', seat: 0, hole, board: [] });
  assert.equal(ok.options.map((o) => o.label).join(''), ok.game.legalActions().join(''));
  assert.ok(Math.abs(ok.options.reduce((s, o) => s + o.prob, 0) - 1) < 1e-9);

  assert.match(T.advise({ blueprint, abstraction, line: '', seat: 1, hole, board: [] }).fallback, /not your turn/);
  assert.match(T.advise({ blueprint, abstraction, line: 'ccc', seat: 1, hole, board: [] }).fallback, /3 board cards/);
  assert.match(T.advise({ blueprint, abstraction, line: 'zz', seat: 0, hole, board: [] }).fallback, /not legal/);
  const unseen = T.advise({ blueprint, abstraction, line: 'ccccccc', seat: 0, hole, board: [] });
  assert.ok(unseen.fallback);
});

test('applicability: 3 players and roughly 100bb only', () => {
  assert.equal(T.applicability({ players: 3, bb: 100, stack: 10000 }), null);
  assert.match(T.applicability({ players: 6, bb: 100, stack: 10000 }), /3-handed/);
  assert.match(T.applicability({ players: 3, bb: 100, stack: 3000 }), /30bb/);
});

test('purifyProbs drops tails, renormalises, and keeps the top action when the threshold is too high', () => {
  const out = T.purifyProbs([0.02, 0.58, 0.4], 0.05);
  assert.equal(out[0], 0);
  assert.ok(Math.abs(out.reduce((a, b) => a + b, 0) - 1) < 1e-12);
  assert.deepEqual(T.purifyProbs([0.2, 0.5, 0.3], 0), [0.2, 0.5, 0.3]);
  assert.deepEqual(T.purifyProbs([0.2, 0.5, 0.3], 0.9), [0, 1, 0]);
});

test('pseudo-harmonic weights: endpoints, and a bet midway in ratio is not a coin flip', () => {
  assert.equal(T.harmonicWeightLow(0.5, 1, 0.5), 1);
  assert.equal(T.harmonicWeightLow(0.5, 1, 1), 0);
  const mid = T.harmonicWeightLow(0.5, 1, 0.75);
  assert.ok(mid > 0.4 && mid < 0.5, `got ${mid}`); // (0.25*1.5)/(0.5*1.75) = 0.4286
});

test('translateRaise maps an off-tree raise onto the bracketing tree sizes only', () => {
  const game = new T.Game(cfg).apply('c').apply('c'); // button and small blind limp; big blind to act, nothing to raise yet
  const targets = game.raiseTargets();
  assert.ok(targets.length >= 2);
  const base = game.pot + game.top - game.bets[game.toMove];
  const to = (f) => Math.round(game.top + f * base);
  const labels = new Set(targets.map(([l]) => l));
  const seen = new Set();
  for (let i = 0; i < 200; i++) seen.add(T.translateRaise(game, to(0.9), () => i / 200));
  assert.ok([...seen].every((l) => labels.has(l)));
  assert.equal(T.translateRaise(game, 1, () => 0.5), targets[0][0], 'below the smallest size reads as the smallest');
  assert.equal(T.translateRaise(game, 10 ** 9, () => 0.5), targets[targets.length - 1][0]);
});
