#!/usr/bin/env node
// After play only: writes the hands of session logs as one JSON file for the bot replay
// (python -m multiway_cfr.session_bot). It reads the logs the mirror advisor recorded and sends nothing anywhere.
// Usage: node tools/session-review/export-hands.js [DIR | LOG.jsonl ...] [--out FILE]
// DIR (default ~/poker-sessions): every session-*.jsonl in it.
const fs = require('fs');
const os = require('os');
const path = require('path');
const R = require('./review.js');
const {positionNames} = require('../../src/core.js');

const MAX_GAP_MS = 5 * 60 * 1000;
const has = (v) => v !== null && v !== undefined;

/**
 * The hand's result in big blinds, and how it was found: the review's own figure when it is exact or a fold; else the
 * next hand's starting stack when it follows within 5 minutes (a bust followed by a fresh 100bb counts as the stack
 * lost); else the review's figure unless it needs checking. Null when none of these holds.
 */
function actualOf(h, rev, next) {
  if (rev.net !== null && (rev.method === 'exact' || rev.method === 'action-based')) return {net: rev.net, how: rev.method};
  if (next && has(next.startStack) && has(h.startStack) && next.session === h.session && next.t0 - h.t1 <= MAX_GAP_MS) {
    let d = null;
    if (has(h.allIn) && h.lastStack === 0 && Math.abs(next.startStack - 100) < 0.05 && h.startStack < 99) d = -h.startStack;
    else {
      d = +(next.startStack - h.startStack).toFixed(2);
      if (d < -h.startStack - 0.5 || (h.pot && d > h.pot + 0.5) || (has(h.folded) && d > 0.5)) d = null;
    }
    if (d !== null) return {net: d, how: 'next-stack'};
  }
  if (rev.net !== null && rev.method !== 'needs-check') return {net: rev.net, how: rev.method};
  return {net: null, how: null};
}

/**
 * Preflop acting order (0 = first to act, last = big blind) when the review could not place the button: the blinds
 * from their first chips (0.5 and 1), the hero from a position read off the button, and everyone else in the order
 * they first acted. Null when neither blind nor the hero can be placed.
 */
function guessOrders(h, seats) {
  const n = seats.length, names = positionNames(n);
  const opening = (p) => (p.bets[0] && p.bets[0][0]) || null;
  const firstFrame = (p) => Math.min(...(p.bets[0] || []).map((e) => e[1]), p.gone && p.gone[0] === 0 ? p.gone[1] : Infinity);
  const blind = (amount) => seats.filter((p) => opening(p) && opening(p)[0] === amount)
    .sort((a, b) => opening(a)[1] - opening(b)[1])[0] || null;
  const fixed = new Map();
  const heroName = h.position && h.position.fromButton ? h.position.name : null;
  const hero = seats.find((p) => p.k === 'hero');
  if (hero && heroName && names.includes(heroName)) fixed.set(hero, names.indexOf(heroName));
  const sb = blind(0.5), bb = blind(1);
  if (bb && !fixed.has(bb) && ![...fixed.values()].includes(n - 1)) fixed.set(bb, n - 1);
  if (sb && sb !== bb && !fixed.has(sb) && ![...fixed.values()].includes(n === 2 ? 0 : n - 2)) fixed.set(sb, n === 2 ? 0 : n - 2);
  if (!fixed.size) return null;
  const free = [...Array(n).keys()].filter((o) => ![...fixed.values()].includes(o));
  const rest = seats.filter((p) => !fixed.has(p)).sort((a, b) => firstFrame(a) - firstFrame(b));
  rest.forEach((p, i) => fixed.set(p, free[i]));
  return seats.map((p) => fixed.get(p));
}

function exportHand(file, h, rev, next) {
  const out = {
    file: path.basename(file), n: rev.n, uid: h.uid || null, hole: rev.hole, board: rev.board, boardSeen: h.boardSeen,
    street: h.street, folded: h.folded ?? null, allIn: h.allIn ?? null, position: rev.position,
    startStack: h.startStack ?? null, pot: h.pot ?? null, unit: h.unit || 'BB',
    streets: h.streets.slice(0, h.street + 1).map((st, s) => ({
      faced: st.faced || 0, bet: st.bet || 0, raised: !!st.raised,
      did: R.heroAction(h, s), advised: st.advice ? st.advice.action || null : null,
      best: st.advice ? st.advice.best || st.advice.headline || null : null, stale: R.staleAdvice(st),
    })),
    seats: null, events: null, ...actualOf(h, rev, next),
  };
  if (h.opp && h.opp.length) {
    const seats = R.seatsOf(h);
    if (seats.some((p) => p.order === null)) {
      const guessed = guessOrders(h, seats);
      if (guessed) seats.forEach((p, i) => { p.order = guessed[i]; });
      out.orderGuessed = Boolean(guessed);
    }
    out.seats = seats.map((p) => ({k: p.k, hero: p.k === 'hero', order: p.order, pos: p.pos, post: p.post,
      gone: p.gone || null, allin: p.allin || null}));
    out.events = [0, 1, 2, 3].map((s) => R.events(seats, s).flat().map((e) => (e.fold ? {o: e.p.order, k: e.p.k, fold: true} : {o: e.p.order, k: e.p.k, to: e.to})));
  }
  return out;
}

function logsIn(args) {
  const named = args.length ? args : [path.join(os.homedir(), 'poker-sessions')];
  return named.flatMap((a) => (fs.statSync(a).isDirectory() ?
    fs.readdirSync(a).filter((f) => /\.jsonl$|^session-.*\.txt$/.test(f)).sort().map((f) => path.join(a, f)) : [a]));
}

function main(argv) {
  const args = [], opts = {};
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === '--out') opts.out = argv[++i];
    else args.push(argv[i]);
  }
  const hands = [];
  for (const file of logsIn(args)) {
    const text = fs.readFileSync(file, 'utf8');
    const live = R.parseLog(text).hands.filter((h) => !h.ghost);
    const reviewed = R.reviewSession(text, path.basename(file)).hands;
    live.forEach((h, i) => hands.push(exportHand(file, h, reviewed[i], live[i + 1])));
  }
  const json = JSON.stringify({v: 1, hands});
  if (opts.out) fs.writeFileSync(opts.out, json);
  else process.stdout.write(json + '\n');
  if (opts.out) console.error(`${hands.length} hands -> ${opts.out}`);
}

if (require.main === module) main(process.argv.slice(2));
module.exports = {exportHand, actualOf, guessOrders};
