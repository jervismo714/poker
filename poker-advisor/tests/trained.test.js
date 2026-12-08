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
  const hole = core.parseCards('2c 2d') // bucket 0, which the small fixture covers;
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
