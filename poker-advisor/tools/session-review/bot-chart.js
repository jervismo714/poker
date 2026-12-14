// After-play review only: what the trained bot would do before the flop in the hero's spot, read from a chart the
// trainer writes (python -m multiway_cfr.review_chart). Nothing here is used while playing.
//
// A 4 to 7 player hand maps to the chart's table by the players left to act behind each seat: first in (everyone
// before folded), or facing one raise with everyone in between folded. Other spots (limps, callers, re-raises before
// the hero, unclear order) are left out, never guessed.
const fs = require('fs');

const CATEGORY = {f: 'fold', c: 'passive'};
const categoryOf = (label) => CATEGORY[label] || 'aggressive';
const RANKS = 'AKQJT98765432';
const SEAT_NAMES = {3: 'UTG', 4: 'HJ', 5: 'CO', 0: 'BTN', 1: 'SB', 2: 'BB'};
const BIG_OPEN = Math.sqrt(3 * 4.75); // between the chart's 3bb open and its big open, by ratio
const MAX_OPEN = 9; // a bigger first raise is no open the chart has

/** The chart from its JSON text, or null when it is not one. */
function parseChart(text) {
  try {
    const c = JSON.parse(text);
    if (c?.v !== 1 || !Number.isInteger(c.players) || !Array.isArray(c.order) || typeof c.spots !== 'object') return null;
    return c;
  } catch { return null; }
}

function loadChart(file) {
  return fs.existsSync(file) ? parseChart(fs.readFileSync(file, 'utf8')) : null;
}

/** AKs / AKo / AA from 'AsKd'. */
function handClass(card) {
  const a = card.slice(0, 2), b = card.slice(2, 4);
  const [hi, lo] = [a, b].sort((x, y) => RANKS.indexOf(x[0]) - RANKS.indexOf(y[0]));
  if (hi[0] === lo[0]) return hi[0] + lo[0];
  return hi[0] + lo[0] + (hi[1] === lo[1] ? 's' : 'o');
}

/**
 * The hero's first preflop decision: {opener, size, did} where opener is null when first in. `seats` and `groups`
 * come from the review (seatsOf, events on street 0). Null when the spot is not one the chart covers.
 */
function heroSpot(seats, groups, folded) {
  const hero = seats.find((p) => p.k === 'hero');
  if (!hero || seats.some((p) => p.order === null || p.order === undefined)) return null;
  let top = Math.max(1, ...seats.map((p) => p.post)), opener = null, size = null;
  for (const group of groups) {
    const bets = group.filter((e) => !e.fold);
    if (bets.length > 1 && bets.some((e) => e.to > top)) return null; // a raise and another bet in one frame: order unclear
    for (const e of group) {
      if (e.p === hero) {
        const did = e.fold ? 'fold' : e.to > top ? 'aggressive' : 'passive';
        return {opener, size, did};
      }
      // the hero's fold was never seen: only players before the hero count
      if (folded && e.p.order > hero.order) return {opener, size, did: 'fold'};
      if (e.fold) continue;
      if (e.to <= top) return null; // a limp or a call before the hero
      if (opener) return null; // a re-raise before the hero
      opener = e.p; size = e.to; top = e.to;
    }
  }
  return folded ? {opener, size, did: 'fold'} : null;
}

/** The bot's answer for hand `h` (a review row's source), or null. */
function botFor(chart, h, seats, groups) {
  if (!chart || !h.opp || h.unit && h.unit !== 'BB') return null;
  const n = seats.length;
  if (n < 4 || n > 7 || chart.players !== 6) return null;
  const spot = heroSpot(seats, groups, h.folded === 0);
  if (!spot) return null;
  const order = chart.order;
  const seatOf = (p) => { const behind = n - 1 - p.order; return behind <= order.length - 1 ? order[order.length - 1 - behind] : null; };
  const hero = seatOf(seats.find((p) => p.k === 'hero'));
  if (hero === null) return null;
  let key, name;
  if (!spot.opener) {
    if (hero === 2) return null; // the big blind first in: a walk or a check
    key = `first|${hero}`; name = `first in from ${SEAT_NAMES[hero]}`;
  } else {
    const from = seatOf(spot.opener);
    if (from === null || spot.size > MAX_OPEN) return null;
    const label = spot.size <= BIG_OPEN ? 's' : 'l';
    key = `open|${from}|${label}|${hero}`; name = `${SEAT_NAMES[hero]} facing a ${+spot.size.toFixed(2)}bb open from ${SEAT_NAMES[from]}`;
  }
  const s = chart.spots[key], row = s?.hands?.[handClass(h.hole.card)];
  if (!row || !Array.isArray(row.p) || row.p.length !== s.actions.length) return null;
  const share = {fold: 0, passive: 0, aggressive: 0};
  s.actions.forEach((a, i) => { share[categoryOf(a)] += row.p[i]; });
  const ranked = row.p.map((p, i) => [p, i]).filter(([p]) => p >= 0.1).sort((a, b) => b[0] - a[0]);
  const advice = ranked.map(([p, i]) => `${s.names[i]}${p < 0.995 ? ` ${Math.round(p * 100)}%` : ''}`).join(', ');
  const did = {fold: 'fold', passive: 'call', aggressive: 'raise'}[spot.did];
  return {spot: name, did, advice, learned: row.src === 'learned', differs: share[spot.did] < 0.2};
}

module.exports = {parseChart, loadChart, handClass, heroSpot, botFor};
