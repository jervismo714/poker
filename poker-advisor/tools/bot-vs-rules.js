#!/usr/bin/env node
// Head-to-head in the bot's own game (3-handed or 6-max) (100bb, abstract bet sizes): the trained blueprint against the
// advisor's rules + EV model (what the page recommends without the bot). Duplicate deals: every deal is played with
// the bot in each seat, the other two seats being the rules agent, then the reverse (rules agent in each seat
// against two bots), so card luck cancels. Prints bb/100 for the bot with its standard error.
//
//   node tools/bot-vs-rules.js [STRATEGY] [--players N] [--hands 2000] [--seed 1] [--bot dist/blueprint.mwb.gz] [--iterations 1200] [--purify [0.2]] [--json]
//                              [--cache-dir DIR] [--no-equity] [--no-luck-correction]
//                              [--hybrid-conf 0.5] [--hybrid-value]
//
// Hybrid bot (when either --hybrid flag is given, the 'bot' side plays it): the trained blueprint decides unless
//   - it has no usable row for the spot (counted as a miss in plain mode),
//   - its most likely action has probability below --hybrid-conf (a thin or undecided row), or
//   - --hybrid-value is set, it is postflop and the hand is a strong made hand (set or better, two pair, overpair, top pair
//     with a good kicker) - there the rules + EV agent decides, so value hands are bet.
// The deferral share is reported as `deferred`.
//
// Variance reduction: (1) every deal is played in all six seat/agent arrangements (above); (2) a hand that ends all-in before
// the river is paid by equity over the cards still to come (exact for one or two, 600 samples for more), not by the one
// runout dealt (`--no-equity` turns this off); (2b) card-luck correction (AIVAT-style control variate): at every street the
// hero's pot equity after the cards actually dealt is compared with its average over the cards that could have come,
// and the difference (times the pot) is taken off the hero's result. Each term has mean zero whatever the players do, so the
// estimate stays unbiased (`--no-luck-correction` turns it off); (3) the rules agent's answer is cached per spot, so it is the same whichever
// bot it plays and costs nothing the second time; with `--cache-dir` the cache is kept in DIR/rules-<seed>-<iterations>-<hash>.json (the hash covers the game config and the advisor and harness code), so scoring
// another bot on the same seed reuses it. Deals come from their own RNG: the same seed gives the same deals for every bot.
//
// Table size: the blueprint's own game config decides (3-handed for today's pool, 6-max for a `--players 6` run); `--players N`
// is a check that the blueprint really is N-handed. STRATEGY is a blueprint (.mwb.gz) or a training pickle (.pkl, exported
// to a temporary blueprint first with `python3 -m multiway_cfr.export`); `--bot FILE` is the same thing. With N seats every
// deal is played 2N times (the bot in each seat against N-1 rules agents, then the reverse).
//
// The rules agent maps the advisor's answer onto the nearest legal bot raise size, so both sides use the same tree.
const fs = require('fs');
const path = require('path');
const C = require('../src/core.js');
const T = require('../src/trained.js');
const {loadBot} = require('./mirror-advisor/lib/bot.js');
const {handClass, MONSTER_CLASSES} = require('./lib/hand-class.js');

const args = process.argv.slice(2);
const opt = (name, fallback) => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : fallback; };
const HANDS = Number(opt('--hands', 2000)), SEED = Number(opt('--seed', 1));
const purifyAt = args.indexOf('--purify');
// Off unless asked; a bare `--purify` uses the default threshold. Off keeps old numbers comparable.
const PURIFY = purifyAt < 0 ? 0 : (args[purifyAt + 1] && !args[purifyAt + 1].startsWith('--') ? Number(args[purifyAt + 1]) : T.DEFAULT_PURIFY);
if (!(PURIFY >= 0 && PURIFY < 1)) { console.error('--purify takes a threshold in [0, 1), e.g. --purify 0.1'); process.exit(2); }
const VALUE_OPTS = new Set(['--hands', '--seed', '--bot', '--iterations', '--purify', '--cache-dir', '--hybrid-conf', '--luck-scale', '--players']);
const positional = args.filter((a, i) => !a.startsWith('--') && !(VALUE_OPTS.has(args[i - 1]) && !(args[i - 1] === '--purify' && !/^[\d.]+$/.test(a))));
const strategy = positional[0] || opt('--bot', path.join(__dirname, '..', 'dist', 'blueprint.mwb.gz'));

/** A blueprint file for the strategy: a training pickle is exported to a temporary one first. */
function blueprintFile(file) {
  if (!/\.pkl(\.xz)?$/.test(file)) return file;
  const out = path.join(fs.mkdtempSync(path.join(require('os').tmpdir(), 'bvr-')), 'strategy.mwb.gz');
  const r = require('child_process').spawnSync('python3', ['-m', 'multiway_cfr.export', file, out, '--iterations', String(opt('--iterations', 1200))], {stdio: ['ignore', 'ignore', 'inherit']});
  if (r.status !== 0) { console.error(`Could not export ${file} (needs the multiway-cfr package: pip install -e multiway-cfr).`); process.exit(2); }
  return out;
}
const bot = loadBot(blueprintFile(strategy));
const cfg = bot.blueprint.header.cfg, BB = cfg.big_blind;
const N = cfg.players;
if (opt('--players', null) !== null && Number(opt('--players', N)) !== N) {
  console.error(`--players ${opt('--players')} but this blueprint is ${N}-handed; train and pass a ${opt('--players')}-player strategy.`); process.exit(2);
}
const ITER = Number(opt('--iterations', 1200)), JSON_OUT = args.includes('--json'), EQUITY = !args.includes('--no-equity'), LUCK = !args.includes('--no-luck-correction');
// Pots grow after a card comes, so the pot at that moment understates what the card is worth; the term has mean zero for any
// scale, and 2.4 is the least-squares scale measured over 900 hands (it cut the variance of a hand's result by two thirds).
const LUCK_SCALE = Number(opt('--luck-scale', 2.4));
const CACHE_DIR = opt('--cache-dir', null);
const HYBRID_CONF = opt('--hybrid-conf', null) === null ? 0 : Number(opt('--hybrid-conf', 0)), HYBRID_VALUE = args.includes('--hybrid-value');
const HYBRID = opt('--hybrid-conf', null) !== null || HYBRID_VALUE;
const BOARD_LEN = [0, 3, 4, 5];

function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }

const nearest = (game, wantChips) => {
  const targets = game.raiseTargets();
  if (!targets.length) return 'c';
  return targets.reduce((b, t) => (Math.abs(Math.log(wantChips / t[1])) < Math.abs(Math.log(wantChips / b[1])) ? t : b))[0];
};

/** The bot's sampled action, or call/check when its blueprint has no row for the spot (counted). */
function botAction(game, seat, hole, board, rand, stats) {
  const res = T.advise({blueprint: bot.blueprint, abstraction: bot.abstraction, line: game.history, seat, hole, board, purify: PURIFY});
  if (HYBRID) {
    stats.hybridDecisions++;
    const sure = !res.fallback && Math.max(...res.options.map((o) => o.prob)) >= HYBRID_CONF;
    const value = HYBRID_VALUE && board.length > 0 && MONSTER_CLASSES.has(handClass(hole, board));
    if (!sure || value) { stats.deferred++; return rulesAction(game, seat, hole, board); }
  }
  if (res.fallback) { stats.botMiss++; return 'c'; }
  let x = rand();
  for (const o of res.options) { x -= o.prob; if (x <= 0) return o.label; }
  return res.options[res.options.length - 1].label;
}

const rulesCache = new Map();
// The answers are only valid for this exact rules code and game, so both are part of the file name.
const CODE_HASH = require('crypto').createHash('sha256').update(JSON.stringify(cfg))
  .update(fs.readFileSync(require.resolve('../src/core.js'))).update(fs.readFileSync(__filename)).digest('hex').slice(0, 10);
const cacheFile = () => path.join(CACHE_DIR, `rules-${SEED}-${ITER}-${CODE_HASH}.json`);
function loadCache() {
  if (CACHE_DIR && fs.existsSync(cacheFile())) for (const [k, v] of Object.entries(JSON.parse(fs.readFileSync(cacheFile(), 'utf8')))) rulesCache.set(k, v);
}
function saveCache() {
  if (!CACHE_DIR) return;
  fs.mkdirSync(CACHE_DIR, {recursive: true});
  const tmp = `${cacheFile()}.${process.pid}.tmp`; // write then rename, so a reader never sees half a file
  fs.writeFileSync(tmp, JSON.stringify(Object.fromEntries(rulesCache)));
  fs.renameSync(tmp, cacheFile());
}

/** The rules agent's answer for a spot, computed once (the advisor's Monte Carlo makes repeat calls differ). */
function rulesAction(game, seat, hole, board) {
  const key = `${seat}|${game.history}|${hole.join(',')}|${board.join(',')}`;
  let label = rulesCache.get(key);
  if (label === undefined) { label = rulesDecision(game, seat, hole, board); rulesCache.set(key, label); }
  return label;
}

/** FNV-1a, so the advisor's Monte Carlo is seeded by the spot and a rerun gives the same score. */
function spotSeed(text) {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  return h >>> 0;
}

/** What the page's rules + EV model would do, as one of the bot's action labels. */
function rulesDecision(game, seat, hole, board) {
  const draws = rng(spotSeed(`${SEED}|${seat}|${game.history}|${hole.join(',')}|${board.join(',')}`));
  const me = seat, toCall = game.top - game.bets[me];
  const pre = game.history.split('/')[0], firstRaise = pre.search(/[^fc]/);
  const limpers = [...(firstRaise < 0 ? pre : pre.slice(0, firstRaise))].filter((a) => a === 'c').length;
  const callers = firstRaise < 0 ? 0 : [...pre.slice(firstRaise + 1)].filter((a) => a === 'c').length;
  const legal = game.legalActions();
  const pick = (want) => (legal.includes(want) ? want : toCall ? 'c' : 'c');
  const stackLeft = (cfg.stack - game.invested[me]) / BB;
  if (board.length === 0) {
    const raises = game.raises, raiseTo = game.top / BB;
    const inp = {rng: draws, hole, profile: 'normal', players: N, posIndex: (me + N - 3) % N, bb: 1, stack: (cfg.stack - game.invested[me] + game.bets[me]) / BB, iterations: ITER,
      facing: raises === 0 ? (limpers ? 'limp' : 'none') : raises === 1 ? 'raise' : 'threebet', limpers: raises === 0 ? limpers : 0, callers, raiseTo};
    const chart = C.preflopAdvice(inp);
    const res = C.reconcilePreflop(inp, chart, C.preflopEVs(inp, chart));
    return fromAdvice(res, game, toCall, (r) => (r.action === 'ALL-IN' ? 'a' : nearest(game, r.amount * BB)));
  }
  const opponents = game.active().filter((p) => p !== me).length;
  const inp = {rng: draws, hole, profile: 'normal', board, opponents, pot: game.pot / BB, toCall: toCall / BB, stack: stackLeft, preflopRaised: /[^fc]/.test(pre), iterations: ITER};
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

/** Each live seat's expected share of the pot over the cards still to come (all-in before the river). */
function equityShares(live, holes, board, deck, eqRand) {
  const used = new Set([...board, ...holes.flat()]);
  const rest = deck.filter((c) => !used.has(c)), need = 5 - board.length;
  const wins = live.map(() => 0);
  const settle = (extra) => {
    const full = board.concat(extra), score = live.map((p) => C.evaluate(holes[p].concat(full)));
    const best = Math.max(...score), won = score.filter((x) => x === best).length;
    score.forEach((x, i) => { if (x === best) wins[i] += 1 / won; });
  };
  let runs = 0;
  if (need <= 2) {
    const pick = (from, k, acc) => {
      if (k === 0) { settle(acc); runs++; return; }
      for (let i = from; i < rest.length; i++) pick(i + 1, k - 1, acc.concat(rest[i]));
    };
    pick(0, need, []);
  } else {
    for (; runs < 600; runs++) {
      const pool = rest.slice(), extra = [];
      for (let k = 0; k < need; k++) extra.push(pool.splice(Math.floor(eqRand() * pool.length), 1)[0]);
      settle(extra);
    }
  }
  return wins.map((w) => w / runs);
}

/** Hero's share of the pot if no more chips go in, over the cards still to come (exact for <= 2, sampled otherwise). */
function heroEquity(hero, live, holes, board, deck, eqRand, samples) {
  const used = new Set([...board, ...holes.flat()]);
  const rest = deck.filter((c) => !used.has(c)), need = 5 - board.length, at = live.indexOf(hero);
  let total = 0, runs = 0;
  const settle = (extra) => {
    const full = board.concat(extra), score = live.map((p) => C.evaluate(holes[p].concat(full)));
    const best = Math.max(...score);
    if (score[at] === best) total += 1 / score.filter((x) => x === best).length;
    runs++;
  };
  if (need === 0) settle([]);
  else if (need === 1) rest.forEach((c) => settle([c]));
  else {
    for (let i = 0; i < samples; i++) {
      const pool = rest.slice(), extra = [];
      for (let k = 0; k < need; k++) extra.push(pool.splice(Math.floor(eqRand() * pool.length), 1)[0]);
      settle(extra);
    }
  }
  return total / runs;
}

/** Hero's equity after `next` cards come minus its average over the possible next cards (mean zero). */
function luckTerm(hero, live, holes, board, next, deck, eqRand) {
  const used = new Set([...board, ...holes.flat()]);
  const rest = deck.filter((c) => !used.has(c)), k = next.length;
  const actual = heroEquity(hero, live, holes, board.concat(next), deck, eqRand, 80);
  let sum = 0, n = 0;
  if (k === 1) { for (const c of rest) { sum += heroEquity(hero, live, holes, board.concat(c), deck, eqRand, 80); n++; } }
  else {
    for (; n < 40; n++) {
      const pool = rest.slice(), draw = [];
      for (let i = 0; i < k; i++) draw.push(pool.splice(Math.floor(eqRand() * pool.length), 1)[0]);
      sum += heroEquity(hero, live, holes, board.concat(draw), deck, eqRand, 80);
    }
  }
  return actual - sum / n;
}

/** One hand: `agents[seat]` is 'bot' or 'rules'; `hero` is the seat whose result gets the luck correction; returns chips won per seat in bb. */
function play(agents, deck, rand, stats, eqRand, hero) {
  const holes = Array.from({length: N}, (_, p) => [deck[2 * p], deck[2 * p + 1]]);
  const full = deck.slice(2 * N, 2 * N + 5);
  let game = new T.Game(cfg), luck = 0;
  while (!game.done) {
    const seat = game.toMove, board = full.slice(0, [0, 3, 4, 5][game.street]);
    const label = agents[seat] === 'bot' ? botAction(game, seat, holes[seat], board, rand, stats) : rulesAction(game, seat, holes[seat], board);
    const before = game.street;
    game = game.apply(label);
    if (LUCK && !game.done && game.street > before && game.active().includes(hero)) {
      const known = full.slice(0, BOARD_LEN[before]), next = full.slice(BOARD_LEN[before], BOARD_LEN[game.street]);
      luck += LUCK_SCALE * luckTerm(hero, game.active(), holes, known, next, deck, eqRand) * game.pot;
    }
  }
  const live = game.active();
  const gain = game.invested.map((x) => -x);
  let winners = live;
  if (live.length > 1 && EQUITY && game.street < 3) {
    const shares = equityShares(live, holes, full.slice(0, BOARD_LEN[game.street]), deck, eqRand);
    live.forEach((p, i) => { gain[p] += game.pot * shares[i]; });
    gain[hero] -= luck;
    return gain.map((g) => g / BB);
  }
  if (live.length > 1) {
    const score = live.map((p) => C.evaluate(holes[p].concat(full)));
    const best = Math.max(...score);
    winners = live.filter((_, i) => score[i] === best);
  }
  for (const w of winners) gain[w] += game.pot / winners.length;
  gain[hero] -= luck;
  return gain.map((g) => g / BB);
}

function main() {
  loadCache();
  const rand = rng(SEED), deckRand = rng(SEED * 7919 + 17), stats = {botMiss: 0, hybridDecisions: 0, deferred: 0}; // own deck RNG: same deals whichever bot plays
  const botResults = [], rulesResults = [];
  const t0 = Date.now();
  for (let h = 0; h < HANDS; h++) {
    const deck = Array.from({length: 52}, (_, i) => i);
    for (let i = 51; i > 0; i--) { const j = Math.floor(deckRand() * (i + 1)); [deck[i], deck[j]] = [deck[j], deck[i]]; }
    let sumBot = 0, sumRules = 0;
    for (let s = 0; s < N; s++) {
      const a = Array(N).fill('rules'); a[s] = 'bot';
      sumBot += play(a, deck, rand, stats, rng(SEED * 1e6 + h), s)[s]; // bot in seat s against N-1 rules agents
      const b = Array(N).fill('bot'); b[s] = 'rules';
      sumRules += play(b, deck, rand, stats, rng(SEED * 1e6 + h), s)[s]; // rules agent in seat s against N-1 bots
    }
    botResults.push(sumBot / N); rulesResults.push(sumRules / N);
    if (!JSON_OUT && (h + 1) % 250 === 0) report(h + 1, botResults, rulesResults, stats, t0);
  }
  saveCache();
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
  if (JSON_OUT) { console.log(JSON.stringify({players: N, deals: n, botVsRules: b, botVsRulesSe: bse, rulesVsBots: r, rulesVsBotsSe: rse, diff: d, diffSe: dse, misses: stats.botMiss, purify: PURIFY, deferred: stats.hybridDecisions ? stats.deferred / stats.hybridDecisions : 0})); return; }
  console.log(`${final ? 'FINAL ' : ''}${n} deals (${Math.round((Date.now() - t0) / 1000)}s): bot vs ${N - 1} rules ${b.toFixed(1)} ±${bse.toFixed(1)} bb/100 | rules vs ${N - 1} bots ${r.toFixed(1)} ±${rse.toFixed(1)} | bot minus rules ${d.toFixed(1)} ±${dse.toFixed(1)} | bot blueprint misses ${stats.botMiss}`);
}

main();
