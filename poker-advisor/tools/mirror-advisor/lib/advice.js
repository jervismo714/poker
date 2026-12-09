// Turns what the scanner read from a table (cards + amounts in big blinds) into the advisor's inputs and
// advice. Everything the screen does not show (position, who raised) is an assumption, listed in the result.
const C = require('../../../src/core.js');
const Table = require('../../../src/table.js');
const Seats = require('../../../src/seats.js');

const POSITIONS = ['UTG', 'UTG+1', 'LJ', 'HJ', 'CO', 'BTN', 'SB', 'BB'];
const PROFILES = Object.keys(C.PROFILES);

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

/** What the opponents' chips and card backs imply, exactly as the page derives it from a scan: `{opps, facing...}` or `{opps, toCall}`; null when nobody is left in. */
function readTable(seats, postflop, actions = Table.defaultActions(seats, {postflop})) {
  const hero = seats.find((s) => s.hero);
  return Table.deriveInputs(seats, actions, {postflop, heroBet: (hero && hero.bet) || 0});
}

/** One entry per opponent seat, left to right: `{n, action, amount, certainty}` for the overlay (n counts from 1). */
function opponentList(seats, actions) {
  const out = [];
  seats.forEach((s, i) => { if (!s.hero && actions[i]) out.push({n: out.length + 1, action: actions[i].action, amount: actions[i].amount || 0, certainty: actions[i].certainty || 'read'}); });
  return out;
}

/**
 * `{status, ...}`: 'waiting' (cards not readable yet), 'partial' (cards read but an amount is missing, no advice),
 * or 'ready' with `inp` and `kind` for core's advice functions. `seats` is `PokerSeats.readSeats` output: who still
 * holds cards and who has bet decide the pot's story, as on the page; `actions` (the tracker's, one per seat) replaces
 * those defaults when given. `opts`: position, profile, players.
 */
function buildSpot(scan, amounts, seats, opts = {}, actions, size = null) {
  const hole = scan.hole, board = scan.board.filter((c) => c.rank || c.suit);
  if (hole.length !== 2) return {status: 'waiting', reason: 'No hand found. Is the table on screen?'};
  if (!known(hole)) return {status: 'waiting', reason: `Reading your hand… (${label(hole)})`};
  if (![0, 3, 4, 5].includes(board.length) || (board.length && !known(board))) {
    return {status: 'waiting', reason: `Reading the board… (${label(board)})`};
  }
  if (amounts.chips) return {status: 'partial', reason: 'Amounts are in chips, not big blinds, so there is no advice yet (see the note below).', shown: {hole: label(hole), board: label(board)}};
  const assumptions = [];
  const heroStack = BB_ONLY(amounts.hero);
  const seated = heroStack !== null && seats.some((s) => s.hero);
  const players = clamp(seated ? seats.length : opts.players ?? 6, 2, 10);
  if (!seated) assumptions.push(`${players} players (stack row not read)`);
  const stack = heroStack ?? 100;
  if (heroStack === null) assumptions.push('stack 100BB (not read)');
  const toCall = BB_ONLY(amounts.toCall);
  const common = {hole: toInts(hole), profile: opts.profile || 'normal'};
  const shown = {hole: label(hole), board: label(board)};
  const derived = seated ? readTable(seats, board.length > 0, actions) : null;
  const oppList = seated && actions ? opponentList(seats, actions) : [];
  const unsure = oppList.filter((o) => o.certainty === 'unknown');
  if (unsure.length) assumptions.push(`${unsure.length === 1 ? 'one opponent' : `${unsure.length} opponents`} could not be read (counted as still in: set them below)`);

  if (!board.length) {
    const seen = seated && size ? Seats.heroPositionIndex(seats, size) : null; // from the dealer button, not assumed
    const pos = seen === null ? pickPosition(players, opts.position) : {index: seen, name: C.positionNames(players)[seen]};
    if (seen === null) assumptions.push(`you are ${pos.name} (the table's dealer button was not found on screen)`);
    if (!derived) assumptions.push(seated ? 'no opponent seen holding cards: treated as unopened' : 'no raise seen (seats not read)');
    else if (derived.facing === 'none') assumptions.push('limpers not detected (1BB chips read as blinds)');
    const {opps, ...facing} = derived || {facing: 'none'};
    return {status: 'ready', kind: 'preflop', position: {name: pos.name, fromButton: seen !== null}, inp: {...common, players, posIndex: pos.index, bb: 1, stack, ...facing}, assumptions, shown, opponents: oppList};
  }

  const pot = BB_ONLY(amounts.pot);
  const missing = [pot === null && 'pot', toCall === null && 'bet to call', !seated && 'your stack'].filter(Boolean);
  if (missing.length) return {status: 'partial', reason: `Cards read; could not read the ${missing.join(', ')}.`, shown};
  const opponents = clamp(derived ? derived.opps : 1, 1, 9);
  if (!derived) assumptions.push('1 opponent (no one seen holding cards)');
  const inp = {...common, board: toInts(board), opponents, pot: Math.max(pot, toCall), toCall, stack, preflopRaised: opts.preflopRaised ?? true};
  assumptions.push(`pre-flop was ${inp.preflopRaised ? 'raised' : 'limped'} (not tracked)`);
  return {status: 'ready', kind: 'postflop', inp, assumptions, shown, opponents: oppList};
}

/** Runs the advisor's rules + Monte Carlo on a 'ready' spot. */
function advise(spot, {iterations = 5000} = {}) {
  const inp = {...spot.inp, iterations};
  if (spot.kind === 'preflop') {
    const chart = C.preflopAdvice(inp);
    const res = C.reconcilePreflop(inp, chart, C.preflopEVs(inp, chart)); // same headline as the web page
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
    status: 'ready', street: spot.kind, shown: spot.shown, assumptions: spot.assumptions, position: spot.position || null,
    action: res.action, headline: res.headline, opponents: spot.opponents || [],
    why: Array.isArray(res.why) ? res.why : [res.why].filter(Boolean),
    notes, ev: evs ? evs.rows.map((r) => ({label: r.label, bb: +(r.ev).toFixed(2), best: r.key === evs.baseline})) : [],
    sizes: evs && evs.sizes ? evs.sizes.map((r) => ({label: r.label, tag: r.tag, bb: +r.ev.toFixed(2), advised: !!r.advised})) : [],
  };
}

module.exports = {buildSpot, advise, summarize, pickPosition, POSITIONS, PROFILES};
