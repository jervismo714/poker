// Turns what the scanner read from a table (cards + amounts in big blinds) into the advisor's inputs and
// advice. Everything the screen does not show (position, who raised) is an assumption, listed in the result.
const C = require('../../../src/core.js');

const BB_ONLY = (x) => (x && x.unit === 'BB' ? x.value : null);
const known = (cards) => cards.length > 0 && cards.every((c) => c.rank && c.suit);
const toInts = (cards) => cards.map((c) => C.parseCard(c.rank + c.suit));
const label = (cards) => cards.map((c) => `${c.rank || '?'}${c.suit || '?'}`).join(' ');
const clamp = (x, lo, hi) => Math.min(Math.max(x, lo), hi);

/** Position names for `players`, with the requested one if it exists there (else the button). */
function pickPosition(players, wanted) {
  const names = C.positionNames(players);
  const index = names.indexOf(wanted);
  if (index >= 0) return {index, name: wanted};
  const btn = names.indexOf('BTN') >= 0 ? names.indexOf('BTN') : 0;
  return {index: btn, name: names[btn]};
}

function preflopFacing(toCall, posted) {
  if (!toCall) return {facing: 'none', limpers: 0};
  if (toCall <= 1) return {facing: 'limp', limpers: 1};
  return {facing: 'raise', callers: 0, raiseTo: toCall + posted};
}

/**
 * `{status, ...}`: 'waiting' (cards not readable yet), 'partial' (cards read but an amount is missing, no advice),
 * or 'ready' with `inp` and `kind` for core's advice functions. `opts`: position, profile, players, opponents.
 */
function buildSpot(scan, amounts, opts = {}) {
  const hole = scan.hole, board = scan.board.filter((c) => c.rank || c.suit);
  if (hole.length !== 2) return {status: 'waiting', reason: 'No hand found. Is the table on screen?'};
  if (!known(hole)) return {status: 'waiting', reason: `Reading your hand… (${label(hole)})`};
  if (![0, 3, 4, 5].includes(board.length) || (board.length && !known(board))) {
    return {status: 'waiting', reason: `Reading the board… (${label(board)})`};
  }
  const assumptions = [];
  const heroStack = BB_ONLY(amounts.hero);
  const others = heroStack !== null ? amounts.others.length : null;
  const players = clamp(others !== null ? others + 1 : opts.players ?? 6, 2, 10);
  if (others === null) assumptions.push(`${players} players (stack row not read)`);
  const stack = heroStack ?? 100;
  if (heroStack === null) assumptions.push('stack 100BB (not read)');
  const toCall = BB_ONLY(amounts.toCall);
  const common = {hole: toInts(hole), profile: opts.profile || 'normal'};
  const shown = {hole: label(hole), board: label(board)};

  if (!board.length) {
    const pos = pickPosition(players, opts.position);
    assumptions.push(`you are ${pos.name} (the table's dealer button is not read)`);
    const posted = pos.name === 'BB' ? 1 : pos.name.startsWith('SB') ? 0.5 : 0;
    if (toCall === null) assumptions.push('no bet to call (call button not read)');
    const inp = {...common, players, posIndex: pos.index, bb: 1, stack, ...preflopFacing(toCall || 0, posted)};
    return {status: 'ready', kind: 'preflop', inp, assumptions, shown};
  }

  const pot = BB_ONLY(amounts.pot);
  const missing = [pot === null && 'pot', toCall === null && 'bet to call', heroStack === null && 'your stack'].filter(Boolean);
  if (missing.length) return {status: 'partial', reason: `Cards read; could not read the ${missing.join(', ')}.`, shown};
  const inp = {
    ...common, board: toInts(board), opponents: clamp(others, 1, 9), pot: Math.max(pot, toCall), toCall, stack,
    preflopRaised: opts.preflopRaised ?? true,
  };
  assumptions.push(`pre-flop was ${inp.preflopRaised ? 'raised' : 'limped'} (not tracked)`);
  return {status: 'ready', kind: 'postflop', inp, assumptions, shown};
}

/** Runs the advisor's rules + Monte Carlo on a 'ready' spot. */
function advise(spot, {iterations = 5000} = {}) {
  const inp = {...spot.inp, iterations};
  if (spot.kind === 'preflop') {
    const res = C.preflopAdvice(inp);
    return {res, notes: C.preflopEquityNotes(inp), evs: C.preflopEVs(inp, res)};
  }
  const res = C.postflopAdvice(inp);
  return {res, notes: [], evs: C.postflopEVs(inp, res)};
}

/** Plain summary for the overlay and the terminal. */
function summarize(spot, advice) {
  if (spot.status !== 'ready') return {status: spot.status, message: spot.reason, shown: spot.shown || null};
  const {res, notes, evs} = advice;
  return {
    status: 'ready', street: spot.kind, shown: spot.shown, assumptions: spot.assumptions,
    action: res.action, headline: res.headline,
    why: Array.isArray(res.why) ? res.why : [res.why].filter(Boolean),
    notes, ev: evs ? evs.rows.map((r) => ({label: r.label, bb: +(r.ev).toFixed(2), best: r.key === evs.baseline})) : [],
  };
}

module.exports = {buildSpot, advise, summarize, pickPosition};
