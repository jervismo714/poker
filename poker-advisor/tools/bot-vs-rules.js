#!/usr/bin/env node
// Head-to-head in the bot's own 3-handed game (100bb, abstract bet sizes): the trained blueprint against the
// advisor's rules + EV model (what the page recommends without the bot). Duplicate deals: every deal is played with
// the bot in each seat, the other two seats being the rules agent, then the reverse (rules agent in each seat
// against two bots), so card luck cancels. Prints bb/100 for the bot with its standard error.
//
//   node tools/bot-vs-rules.js [--hands 2000] [--seed 1] [--bot dist/blueprint.mwb.gz] [--iterations 1200] [--purify [0.1]] [--json]
//
// The rules agent maps the advisor's answer onto the nearest legal bot raise size, so both sides use the same tree.
const path = require('path');
const C = require('../src/core.js');
const T = require('../src/trained.js');
const {loadBot} = require('./mirror-advisor/lib/bot.js');

const args = process.argv.slice(2);
const opt = (name, fallback) => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : fallback; };
const HANDS = Number(opt('--hands', 2000)), SEED = Number(opt('--seed', 1));
const purifyAt = args.indexOf('--purify');
// Off unless asked; a bare `--purify` uses the default threshold. Off keeps old numbers comparable.
const PURIFY = purifyAt < 0 ? 0 : (args[purifyAt + 1] && !args[purifyAt + 1].startsWith('--') ? Number(args[purifyAt + 1]) : T.DEFAULT_PURIFY);
const bot = loadBot(opt('--bot', path.join(__dirname, '..', 'dist', 'blueprint.mwb.gz')));
const cfg = bot.blueprint.header.cfg, BB = cfg.big_blind;
const ITER = Number(opt('--iterations', 1200)), JSON_OUT = args.includes('--json');

function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }

const nearest = (game, wantChips) => {
  const targets = game.raiseTargets();
  if (!targets.length) return 'c';
  return targets.reduce((b, t) => (Math.abs(Math.log(wantChips / t[1])) < Math.abs(Math.log(wantChips / b[1])) ? t : b))[0];
};

/** The bot's sampled action, or call/check when its blueprint has no row for the spot (counted). */
function botAction(game, seat, hole, board, rand, stats) {
  const res = T.advise({blueprint: bot.blueprint, abstraction: bot.abstraction, line: game.history, seat, hole, board, purify: PURIFY});
  if (res.fallback) { stats.botMiss++; return 'c'; }
  let x = rand();
  for (const o of res.options) { x -= o.prob; if (x <= 0) return o.label; }
  return res.options[res.options.length - 1].label;
}

/** What the page's rules + EV model would do, as one of the bot's action labels. */
function rulesAction(game, seat, hole, board) {
  const me = seat, toCall = game.top - game.bets[me];
  const pre = game.history.split('/')[0], firstRaise = pre.search(/[^fc]/);
  const limpers = [...(firstRaise < 0 ? pre : pre.slice(0, firstRaise))].filter((a) => a === 'c').length;
  const callers = firstRaise < 0 ? 0 : [...pre.slice(firstRaise + 1)].filter((a) => a === 'c').length;
  const legal = game.legalActions();
  const pick = (want) => (legal.includes(want) ? want : toCall ? 'c' : 'c');
  const stackLeft = (cfg.stack - game.invested[me]) / BB;
  if (board.length === 0) {
    const raises = game.raises, raiseTo = game.top / BB;
    const inp = {hole, profile: 'normal', players: 3, posIndex: me, bb: 1, stack: (cfg.stack - game.invested[me] + game.bets[me]) / BB, iterations: ITER,
      facing: raises === 0 ? (limpers ? 'limp' : 'none') : raises === 1 ? 'raise' : 'threebet', limpers: raises === 0 ? limpers : 0, callers, raiseTo};
    const chart = C.preflopAdvice(inp);
    const res = C.reconcilePreflop(inp, chart, C.preflopEVs(inp, chart));
    return fromAdvice(res, game, toCall, (r) => (r.action === 'ALL-IN' ? 'a' : nearest(game, r.amount * BB)));
  }
  const opponents = game.active().filter((p) => p !== me).length;
  const inp = {hole, profile: 'normal', board, opponents, pot: game.pot / BB, toCall: toCall / BB, stack: stackLeft, preflopRaised: /[^fc]/.test(pre), iterations: ITER};
  const res = C.postflopAdvice(inp);
  return fromAdvice(res, game, toCall, (r) => {
    if (r.action === 'ALL-IN') return 'a';
    const want = r.betFrac ? game.top + r.betFrac * (game.pot) : game.top * 2.5;
    return nearest(game, want);
  });
}

function fromAdvice(res, game, toCall, size) {
  if (res.action === 'FOLD') return toCall ? 'f' : 'c';
  if (res.action === 'CHECK' || res.action === 'CALL') return 'c';
  const label = size(res);
  return game.legalActions().includes(label) ? label : 'c';
}

/** One hand: `agents[seat]` is 'bot' or 'rules'; returns chips won per seat in bb. */
function play(agents, deck, rand, stats) {
  const holes = [0, 1, 2].map((p) => [deck[2 * p], deck[2 * p + 1]]);
  const full = deck.slice(6, 11);
  let game = new T.Game(cfg);
  while (!game.done) {
    const seat = game.toMove, board = full.slice(0, [0, 3, 4, 5][game.street]);
    const label = agents[seat] === 'bot' ? botAction(game, seat, holes[seat], board, rand, stats) : rulesAction(game, seat, holes[seat], board);
    game = game.apply(label);
  }
  const live = game.active();
  const gain = game.invested.map((x) => -x);
  let winners = live;
  if (live.length > 1) {
    const score = live.map((p) => C.evaluate(holes[p].concat(full)));
    const best = Math.max(...score);
    winners = live.filter((_, i) => score[i] === best);
  }
  for (const w of winners) gain[w] += game.pot / winners.length;
  return gain.map((g) => g / BB);
}

function main() {
  const rand = rng(SEED), deckRand = rng(SEED * 7919 + 17), stats = {botMiss: 0}; // own deck RNG: same deals whichever bot plays
  const botResults = [], rulesResults = [];
  const t0 = Date.now();
  for (let h = 0; h < HANDS; h++) {
    const deck = Array.from({length: 52}, (_, i) => i);
    for (let i = 51; i > 0; i--) { const j = Math.floor(deckRand() * (i + 1)); [deck[i], deck[j]] = [deck[j], deck[i]]; }
    let sumBot = 0, sumRules = 0;
    for (let s = 0; s < 3; s++) {
      const a = ['rules', 'rules', 'rules']; a[s] = 'bot';
      sumBot += play(a, deck, rand, stats)[s]; // bot in seat s against two rules agents
      const b = ['bot', 'bot', 'bot']; b[s] = 'rules';
      sumRules += play(b, deck, rand, stats)[s]; // rules agent in seat s against two bots
    }
    botResults.push(sumBot / 3); rulesResults.push(sumRules / 3);
    if (!JSON_OUT && (h + 1) % 250 === 0) report(h + 1, botResults, rulesResults, stats, t0);
  }
  report(HANDS, botResults, rulesResults, stats, t0, true);
}

function meanSe(xs) {
  const n = xs.length, m = xs.reduce((a, b) => a + b, 0) / n;
  const v = xs.reduce((a, b) => a + (b - m) ** 2, 0) / (n - 1);
  return [m * 100, Math.sqrt(v / n) * 100];
}

function report(n, bots, rules, stats, t0, final = false) {
  const [b, bse] = meanSe(bots), [r, rse] = meanSe(rules);
  const diff = bots.map((x, i) => x - rules[i]);
  const [d, dse] = meanSe(diff);
  if (JSON_OUT) { console.log(JSON.stringify({deals: n, botVsRules: b, botVsRulesSe: bse, rulesVsBots: r, rulesVsBotsSe: rse, diff: d, diffSe: dse, misses: stats.botMiss})); return; }
  console.log(`${final ? 'FINAL ' : ''}${n} deals (${Math.round((Date.now() - t0) / 1000)}s): bot vs 2 rules ${b.toFixed(1)} ±${bse.toFixed(1)} bb/100 | rules vs 2 bots ${r.toFixed(1)} ±${rse.toFixed(1)} | bot minus rules ${d.toFixed(1)} ±${dse.toFixed(1)} | bot blueprint misses ${stats.botMiss}`);
}

main();
