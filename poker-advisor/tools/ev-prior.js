#!/usr/bin/env node
// Builds the EV prior for warm-start training: the advisor's rules + EV model's choice at every information set
// of the bot's 3-handed game that random play reaches. Hands are dealt at random and walked through the bot's tree;
// at each decision the rules agent's action is recorded against the bot's infoset (seat, history, card bucket) and the
// walk then follows that action (probability 1 - epsilon) or a random legal one (epsilon) so off-path spots are covered too.
//
//   node tools/ev-prior.js --hands 20000 --workers 4 --out ev-prior.json.gz [--epsilon 0.35] [--iterations 400] [--seed 1]
//
// Output: gzip JSON {abstraction, cfg, hands, decisions, nodes: {"<seat>:<history>": {"<bucket>": [count per legal action]}}}.
// multiway_cfr.warm_start reads it. The bot is only used for its abstraction tables (dist/blueprint.mwb.gz by default).
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const {fork} = require('child_process');
const T = require('../src/trained.js');
const {loadBot} = require('./mirror-advisor/lib/bot.js');
const {makeRulesAgent} = require('./lib/rules-agent.js');

const BOARD = [0, 3, 4, 5];

function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }

/** Walk `hands` random deals; returns the counts and decisions made. */
function sample({botFile, hands, seed, epsilon, iterations}) {
  const bot = loadBot(botFile), cfg = bot.blueprint.header.cfg;
  const rulesAction = makeRulesAgent(cfg, iterations), rand = rng(seed);
  const nodes = {};
  let decisions = 0;
  for (let h = 0; h < hands; h++) {
    const deck = Array.from({length: 52}, (_, i) => i);
    for (let i = 51; i > 0; i--) { const j = Math.floor(rand() * (i + 1)); [deck[i], deck[j]] = [deck[j], deck[i]]; }
    const holes = Array.from({length: cfg.players}, (_, p) => [deck[2 * p], deck[2 * p + 1]]);
    const full = deck.slice(2 * cfg.players, 2 * cfg.players + 5);
    let game = new T.Game(cfg);
    while (!game.done) {
      const seat = game.toMove, board = full.slice(0, BOARD[game.street]);
      const legal = game.legalActions();
      let label = 'c';
      if (legal.length > 1) {
        label = rulesAction(game, seat, holes[seat], board);
        const group = nodes[`${seat}:${game.history}`] ??= {};
        const row = group[bot.abstraction.bucket(holes[seat], board)] ??= new Array(legal.length).fill(0);
        row[legal.indexOf(label)]++;
        decisions++;
        if (rand() < epsilon) label = legal[Math.floor(rand() * legal.length)];
      }
      game = game.apply(label);
    }
  }
  return {nodes, decisions};
}

function merge(into, part) {
  for (const [group, buckets] of Object.entries(part)) {
    const dest = into[group] ??= {};
    for (const [bucket, row] of Object.entries(buckets)) {
      const have = dest[bucket];
      if (!have) dest[bucket] = row; else row.forEach((c, i) => { have[i] += c; });
    }
  }
}

function main() {
  const args = process.argv.slice(2);
  const opt = (name, fallback) => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : fallback; };
  const settings = {
    botFile: opt('--bot', path.join(__dirname, '..', 'dist', 'blueprint.mwb.gz')),
    hands: Number(opt('--hands', 2000)), epsilon: Number(opt('--epsilon', 0.35)),
    iterations: Number(opt('--iterations', 400)), seed: Number(opt('--seed', 1)),
  };
  const workers = Number(opt('--workers', 1)), out = opt('--out', 'ev-prior.json.gz');
  const bot = loadBot(settings.botFile);
  const per = Math.ceil(settings.hands / workers);
  const total = {nodes: {}, decisions: 0}, t0 = Date.now();
  let pending = workers;
  const finish = () => {
    const infosets = Object.values(total.nodes).reduce((n, g) => n + Object.keys(g).length, 0);
    const doc = {abstraction: bot.blueprint.header.abstraction, cfg: bot.blueprint.header.cfg, hands: per * workers,
      decisions: total.decisions, nodes: total.nodes};
    fs.writeFileSync(out, zlib.gzipSync(JSON.stringify(doc)));
    console.log(`${doc.hands} hands, ${doc.decisions} decisions, ${infosets} infosets in ${Math.round((Date.now() - t0) / 1000)}s -> ${out}`);
  };
  for (let w = 0; w < workers; w++) {
    const child = fork(__filename, ['--worker'], {stdio: ['inherit', 'inherit', 'inherit', 'ipc']});
    child.on('message', (part) => {
      merge(total.nodes, part.nodes); total.decisions += part.decisions;
      if (--pending === 0) finish();
    });
    child.send({...settings, hands: per, seed: settings.seed * 1009 + w});
  }
}

if (process.argv.includes('--worker')) process.on('message', (job) => { process.send(sample(job), () => process.exit(0)); }); // exit only once the (large) result is flushed
else if (require.main === module) main();

module.exports = {sample, merge};
