#!/usr/bin/env node
// Value-extraction check: how often does the trained bot bet or raise its strong hands compared with the advisor's
// rules + EV model, in the spots the bot itself reaches? For every postflop decision of random hands played out by the
// bot's own blueprint (all three seats), the hero's hand is classed (Straight+, Set, Two pair, Overpair, Top pair
// good/weak kicker), and we record, by class, street and whether the hero faces a bet:
//   bot raise%  : the blueprint's total probability of a bet/raise/all-in (what a sampling bot does on average)
//   bot argmax% : how often its single most likely action is a raise (what "purification" would play)
//   rules raise%: the rules + EV agent's choice in the same spot
//   sizes       : the bot's average bet size as a fraction of the pot (all-ins counted apart)
//
//   node tools/value-leak.js [--hands 4000] [--seed 1] [--bot dist/blueprint.mwb.gz] [--iterations 200] [--json]
const path = require('path');
const C = require('../src/core.js');
const T = require('../src/trained.js');
const {loadBot} = require('./mirror-advisor/lib/bot.js');
const {makeRulesAgent} = require('./lib/rules-agent.js');
<<<<<<< HEAD
const {handClass: classOf} = require('./lib/hand-class.js');
=======
>>>>>>> origin/main

const args = process.argv.slice(2);
const opt = (name, fallback) => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : fallback; };
const HANDS = Number(opt('--hands', 4000)), SEED = Number(opt('--seed', 1)), JSON_OUT = args.includes('--json');
const bot = loadBot(opt('--bot', path.join(__dirname, '..', 'dist', 'blueprint.mwb.gz')));
const cfg = bot.blueprint.header.cfg;
const rules = makeRulesAgent(cfg, Number(opt('--iterations', 200)));
const BOARD = [0, 3, 4, 5], STREETS = ['preflop', 'flop', 'turn', 'river'];
const SIZE = Object.fromEntries([...cfg.postflop_sizes]); // label -> pot fraction

function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }

<<<<<<< HEAD
=======
/** Strength class for a postflop hand, or null for hands we do not track. */
function classOf(hole, board) {
  const name = C.describeHand(hole, board).split(' + ')[0];
  if (/\(on the board\)/.test(name)) return null;
  if (['Straight', 'Flush', 'Full house', 'Four of a kind', 'Straight flush'].includes(name)) return 'Straight or better';
  if (name === 'Three of a kind') return 'Set or trips';
  if (name === 'Two pair') return 'Two pair';
  if (name === 'Overpair') return 'Overpair';
  if (name === 'Top pair') {
    const top = Math.max(...board.map((c) => c >> 2));
    const kicker = (hole[0] >> 2) === top ? hole[1] >> 2 : hole[0] >> 2;
    return kicker >= 9 ? 'Top pair, good kicker (J+)' : 'Top pair, weak kicker';
  }
  return null;
}

>>>>>>> origin/main
const stats = new Map();
const cell = (key) => { if (!stats.has(key)) stats.set(key, {n: 0, botRaise: 0, botArgmax: 0, rulesRaise: 0, botAllin: 0, rulesAllin: 0, sizeSum: 0, sizeW: 0, rulesSizeSum: 0, rulesSizeW: 0}); return stats.get(key); };
const isRaise = (label) => label !== 'f' && label !== 'c';

function record(game, seat, hole, board, options, ruleLabel) {
  const cls = classOf(hole, board);
  if (!cls) return;
  const facing = game.top > game.bets[seat] ? 'facing a bet' : 'no bet to face';
  const c = cell(`${cls}|${STREETS[game.street]}|${facing}`);
  c.n++;
  const best = options.reduce((b, o) => (o.prob > b.prob ? o : b));
  for (const o of options) {
    if (!isRaise(o.label)) continue;
    c.botRaise += o.prob;
    if (o.label === 'a') c.botAllin += o.prob;
    else if (SIZE[o.label]) { c.sizeSum += o.prob * SIZE[o.label]; c.sizeW += o.prob; }
  }
  if (isRaise(best.label)) c.botArgmax++;
  if (isRaise(ruleLabel)) {
    c.rulesRaise++;
    if (ruleLabel === 'a') c.rulesAllin++;
    else if (SIZE[ruleLabel]) { c.rulesSizeSum += SIZE[ruleLabel]; c.rulesSizeW++; }
  }
}

function main() {
  const rand = rng(SEED), deckRand = rng(SEED * 7919 + 17);
  for (let h = 0; h < HANDS; h++) {
    const deck = Array.from({length: 52}, (_, i) => i);
    for (let i = 51; i > 0; i--) { const j = Math.floor(deckRand() * (i + 1)); [deck[i], deck[j]] = [deck[j], deck[i]]; }
    const holes = [0, 1, 2].map((p) => [deck[2 * p], deck[2 * p + 1]]), full = deck.slice(6, 11);
    let game = new T.Game(cfg);
    while (!game.done) {
      const seat = game.toMove, board = full.slice(0, BOARD[game.street]);
      const res = T.advise({blueprint: bot.blueprint, abstraction: bot.abstraction, line: game.history, seat, hole: holes[seat], board});
      let label = 'c';
      if (!res.fallback) {
        if (game.street > 0) record(game, seat, holes[seat], board, res.options, rules(game, seat, holes[seat], board));
        let x = rand();
        label = res.options[res.options.length - 1].label;
        for (const o of res.options) { x -= o.prob; if (x <= 0) { label = o.label; break; } }
      }
      game = game.apply(label);
    }
  }
  report();
}

const pct = (x, n) => (n ? `${(100 * x / n).toFixed(0)}%` : '-');
function report() {
  const rows = [...stats.entries()].map(([key, c]) => ({key, ...c})).filter((r) => r.n >= 20)
    .sort((a, b) => a.key.localeCompare(b.key));
  if (JSON_OUT) { console.log(JSON.stringify(rows)); return; }
  console.log(`${HANDS} hands played out by the bot; spots with at least 20 samples\n`);
  console.log('| hand class | street | | n | bot raise | bot argmax raise | rules raise | bot size (pot) | rules size | bot all-in | rules all-in |');
  console.log('|---|---|---|---|---|---|---|---|---|---|---|');
  for (const r of rows) {
    const [cls, street, facing] = r.key.split('|');
    console.log(`| ${cls} | ${street} | ${facing} | ${r.n} | ${pct(r.botRaise, r.n)} | ${pct(r.botArgmax, r.n)} | ${pct(r.rulesRaise, r.n)} | ` +
      `${r.sizeW ? (r.sizeSum / r.sizeW).toFixed(2) : '-'} | ${r.rulesSizeW ? (r.rulesSizeSum / r.rulesSizeW).toFixed(2) : '-'} | ${pct(r.botAllin, r.n)} | ${pct(r.rulesAllin, r.n)} |`);
  }
}

main();
