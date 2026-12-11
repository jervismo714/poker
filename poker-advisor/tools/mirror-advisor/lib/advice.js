// Turns what the scanner read from a table (cards + amounts in big blinds) into the advisor's inputs and
// advice. Everything the screen does not show (position, who raised) is an assumption, listed in the result.
const C = require('../../../src/core.js');
const Table = require('../../../src/table.js');
const Seats = require('../../../src/seats.js');
const {applyExploit} = require('./exploit.js');

const POSITIONS = ['UTG', 'UTG+1', 'LJ', 'HJ', 'CO', 'BTN', 'SB', 'BB'];
const PROFILES = Object.keys(C.PROFILES);

const BB_ONLY = (x) => (x && x.unit === 'BB' ? x.value : null);
const known = (cards) => cards.length > 0 && cards.every((c) => c.rank && c.suit);
const toInts = (cards) => cards.map((c) => C.parseCard(c.rank + c.suit));
/** "Ks Tc"; a card not read says so ("(unread)") and a half-read one shows what was read ("K(suit unread)"). */
const label = (cards) => cards.map((c) => (c.rank || c.suit ? `${c.rank || '(rank unread)'}${c.suit || '(suit unread)'}` : '(unread)')).join(' ');
/** Which part of the cards is missing, in plain words, for the waiting message. */
const missingWords = (cards, what) => {
  const bad = cards.map((c, i) => (c.rank && c.suit ? null : `${what} card ${i + 1}${c.duplicate ? ' (read twice)' : c.conflict ? ' (two reads disagree)' : ''}`)).filter(Boolean);
  return bad.join(', ');
};
// Preflop: a pot this much bigger than the chips read in front of players (blinds, limpers, antes up to ~0.25 BB x 9)
// means a bet or raise went into the pot unseen. The pot figure includes the chips in front, as the screen shows it.
const UNEXPLAINED_POT_BB = 2.5;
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
  seats.forEach((s, i) => { if (!s.hero && actions[i]) out.push({n: out.length + 1, action: actions[i].action, amount: actions[i].amount || 0, certainty: actions[i].certainty || 'read', checked: Boolean(actions[i].checked)}); });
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
  const turn = Boolean(opts.heroTurn);
  const turnNote = turn ? ' It is your turn, but advice needs both cards.' : '';
  if (hole.length !== 2) return {status: 'waiting', reason: `No hand found (no cards under your name). Is the table on screen?${turnNote}`, heroTurn: turn};
  if (!known(hole)) return {status: 'waiting', reason: `Reading your hand: ${missingWords(hole, 'your')} not read yet (${label(hole)}).${turnNote}`, shown: {hole: label(hole), board: ''}, heroTurn: turn};
  // Cards of the board that are fully read, in order, up to the first gap; advice may use 3, 4 or 5 of them.
  const readRun = board.findIndex((c) => !(c.rank && c.suit));
  const usable = [5, 4, 3, 0].find((n) => n <= (readRun < 0 ? board.length : readRun));
  const boardOk = [0, 3, 4, 5].includes(board.length) && (!board.length || known(board));
  const boardNote = [];
  if (!boardOk) {
    // On the hero's turn the cards that are read are enough when they make at least a flop; never an unread card.
    if (!(turn && usable >= 3)) {
      return {status: 'waiting', reason: `Reading the board: ${board.length} cards seen, ${missingWords(board, 'board') || 'count looks wrong'} (${label(board) || 'none'}).${turnNote}`, shown: {hole: label(hole), board: ''}, heroTurn: turn};
    }
    boardNote.push(`board not fully read: advised on the first ${usable} cards (${label(board.slice(0, usable))})`);
  }
  if (amounts.chips) return {status: 'partial', reason: `Amounts are in chips: enter how many chips one big blind is (box on the page, or --bb N), or switch the table to BB display.${turn ? ' It is your turn.' : ''}`, shown: {hole: label(hole), board: label(board)}, heroTurn: turn};
  const used = boardOk ? board : board.slice(0, usable);
  const assumptions = [...(opts.notes || []), ...(opts.profileNotes || []), ...boardNote];
  const heroStack = BB_ONLY(amounts.hero);
  if (heroStack === 0) {
    return {status: 'waiting', reason: 'You are all-in (0 BB behind): nothing left to decide, waiting for the showdown.', shown: {hole: label(hole), board: label(board)}, heroTurn: false};
  }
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

  if (!used.length) {
    const seen = seated && size ? Seats.heroPositionIndex(seats, size) : null; // from the dealer button, not assumed
    const pos = seen === null ? pickPosition(players, opts.position) : {index: seen, name: C.positionNames(players)[seen]};
    if (seen === null) assumptions.push(`you are ${pos.name} (the table's dealer button was not found on screen)`);
    if (!derived) assumptions.push(seated ? 'no opponent seen holding cards: treated as unopened' : 'no raise seen (seats not read)');
    else if (derived.facing === 'none') assumptions.push('limpers not detected (1BB chips read as blinds)');
    // Pot chips that no chip in front of a player explains mean someone acted unseen: "nobody raised" would be a guess.
    // Skipped once the person set a seat by hand (the overlay must not ask for something it cannot take).
    const potBB = BB_ONLY(amounts.pot);
    const inFront = seats.reduce((a, s) => a + (s.bet || 0), 0);
    if (potBB !== null && !opts.handSet && potBB - inFront > UNEXPLAINED_POT_BB && (!derived || derived.facing === 'none')) {
      return {status: 'partial', reason: `The pot is ${potBB} BB but only ${+inFront.toFixed(1)} BB of chips were read in front of players, so a bet or raise was missed and the advice would be a guess.${turn ? ' It is your turn.' : ''}`, shown, heroTurn: turn, opponents: oppList, flag: 'pot-mismatch'};
    }
    const {opps, ...facing} = derived || {facing: 'none'};
    const live = derived ? {hole: common.hole, board: [], opponents: clamp(opps, 1, 9), pot: potBB, profile: common.profile} : null;
    return {status: 'ready', live, kind: 'preflop', position: {name: pos.name, fromButton: seen !== null}, inp: {...common, players, posIndex: pos.index, bb: 1, stack, heroBet: (seats.find((s) => s.hero) || {}).bet || 0, ...facing}, assumptions, shown, opponents: oppList, heroTurn: turn};
  }

  let pot = BB_ONLY(amounts.pot), toCallBB = toCall;
  const chips = [amounts.pot, amounts.toCall].some((x) => x && x.unit && x.unit !== 'BB');
  const missing = [pot === null && 'pot', toCall === null && 'bet to call', !seated && 'your stack'].filter(Boolean);
  const fromSeats = derived && Number.isFinite(derived.toCall) ? derived.toCall : null;
  // Chips-mode numbers are never advised on (the person must switch to BB); on the hero's turn a pot can be estimated,
  // but a bet to call that is neither read nor worked out from the chips would make "check" look safe while facing a bet.
  const unsafe = chips || (toCallBB === null && fromSeats === null);
  if (missing.length && (!turn || unsafe)) {
    const why = chips ? 'amounts are in chips: enter the big blind in chips (box on the page, or --bb N), or switch the table to show big blinds (BB)' : `could not read the ${missing.join(', ')}`;
    return {status: 'partial', reason: `Cards read; ${why}.${turn ? ' It is your turn.' : ''}`, shown, heroTurn: turn};
  }
  // The hero's turn must always get advice: fill each missing number from the chips on the table, or a stated default.
  if (toCallBB === null) { toCallBB = fromSeats; assumptions.push(`bet to call ${toCallBB}BB (worked out from the opponents' chips)`); }
  if (pot === null) {
    const bets = seats.reduce((a, s) => a + (s.bet || 0), 0);
    pot = Math.max(3, 2 * bets + toCallBB);
    assumptions.push(`pot ${pot}BB (not read: estimated from the chips in front of players)`);
  }
  const opponents = clamp(derived ? derived.opps : 1, 1, 9);
  if (!derived) assumptions.push('1 opponent (no one seen holding cards)');
  const inp = {...common, board: toInts(used), opponents, pot: Math.max(pot, toCallBB), toCall: toCallBB, stack, preflopRaised: opts.preflopRaised ?? true};
  assumptions.push(`pre-flop was ${inp.preflopRaised ? 'raised' : 'limped'} (not tracked)`);
  const live = {hole: inp.hole, board: inp.board, opponents: inp.opponents, pot: inp.pot, profile: inp.profile};
  return {status: 'ready', live, kind: 'postflop', inp, assumptions, shown, opponents: oppList, heroTurn: turn};
}

/**
 * The hand after the hero folded: `scan.hole` is the last hand read before the cards went away. Not advice:
 * `{status: 'folded', inp}` for `foldedEquity`, or a 'waiting' spot (no panel) when nobody is left to play against.
 */
function buildFoldedSpot(scan, amounts, seats, opts = {}, actions, size = null) {
  const board = scan.board.filter((c) => c.rank || c.suit);
  const readRun = board.findIndex((c) => !(c.rank && c.suit));
  const usable = [5, 4, 3, 0].find((n) => n <= (readRun < 0 ? board.length : readRun));
  const used = board.slice(0, usable);
  const shown = {hole: label(scan.hole), board: label(used)};
  const assumptions = [...(opts.profileNotes || [])];
  if (used.length < board.length) assumptions.push(`board not fully read: using the first ${usable} cards`);
  const derived = seats.length ? readTable(seats, used.length > 0, actions) : null;
  const opponents = clamp(derived ? derived.opps : 0, 0, 9);
  if (!seats.length) assumptions.push('seats not read: nobody counted as still in');
  const pot = BB_ONLY(amounts.pot);
  if (!opponents) return {status: 'waiting', reason: 'Hand over: nobody is left to play against (no folded-hand panel).', heroTurn: false};
  return {status: 'folded', shown, assumptions, opponents: seats.length && actions ? opponentList(seats, actions) : [], inp: {hole: toInts(scan.hole), board: toInts(used), opponents, pot, profile: opts.profile || 'normal'}};
}

/** Equity of a folded hand against the opponents still in, each assumed to hold the profile's postflop range (bets are not used to narrow it). */
function foldedEquity({hole, board, opponents, pot, profile}, {iterations = 5000, rng} = {}) {
  const pct = (typeof profile === 'object' ? profile : C.PROFILES[profile]).postflopRaised; // a name, or the profiler's read of the opponents
  const dead = C.deadMask([...hole, ...board]);
  const ranges = Array.from({length: opponents}, () => C.buildRange(pct, dead));
  const {equity, stderr} = C.equity({hole, board, ranges, iterations, rng});
  return {equity, stderr, pct, share: pot === null ? null : equity * pot, hand: C.describeHand(hole, board)};
}

/** Runs the advisor's rules + Monte Carlo on a 'ready' spot, then the exploit layer (`exploit`: {kind, chip} when it changed the pick). */
function advise(spot, {iterations = 5000} = {}) {
  const inp = {...spot.inp, iterations};
  if (spot.kind === 'preflop') {
    const chart = C.preflopAdvice(inp);
    const base = C.reconcilePreflop(inp, chart, C.preflopEVs(inp, chart)); // same headline as the web page
    const ex = applyExploit(spot, base);
    const res = ex ? ex.res : base;
    return {res, notes: C.preflopEquityNotes(inp), evs: C.preflopEVs(inp, res), exploit: ex && chipOf(ex.kind)};
  }
  const base = C.postflopAdvice(inp);
  const ex = applyExploit(spot, base);
  const res = ex ? ex.res : base;
  return {res, notes: [], evs: C.postflopEVs(inp, res), exploit: ex && chipOf(ex.kind)};
}

const chipOf = (kind) => ({kind, chip: `+ vs ${kind}`});

/** Plain summary for the overlay and the terminal. */
function summarize(spot, advice, live = null) {
  if (spot.status === 'folded') {
    const eq = advice;
    return {
      status: 'folded', shown: spot.shown, assumptions: spot.assumptions, opponents: spot.opponents || [], heroTurn: false,
      ...(eq && {equity: +eq.equity.toFixed(3), margin: +(2 * eq.stderr).toFixed(3), rangePct: eq.pct, hand: eq.hand, players: spot.inp.opponents, pot: spot.inp.pot, share: eq.share === null ? null : +eq.share.toFixed(2)}),
    };
  }
  if (spot.status !== 'ready') return {status: spot.status, message: spot.reason, shown: spot.shown || null, heroTurn: Boolean(spot.heroTurn), flag: spot.flag};
  const {res, notes, evs, exploit} = advice;
  return {
    status: 'ready', street: spot.kind, shown: spot.shown, assumptions: spot.assumptions, position: spot.position || null,
    action: res.action, headline: res.headline, exploit: exploit || null, opponents: spot.opponents || [], heroTurn: Boolean(spot.heroTurn),
    why: Array.isArray(res.why) ? res.why : [res.why].filter(Boolean),
    notes, ev: evs ? evs.rows.map((r) => ({label: r.label, bb: +(r.ev).toFixed(2), best: r.key === evs.baseline})) : [],
    sizes: evs && evs.sizes ? evs.sizes.map((r) => ({label: r.label, tag: r.tag, bb: +r.ev.toFixed(2), advised: !!r.advised})) : [],
    live: live && {equity: +live.equity.toFixed(3), margin: +(2 * live.stderr).toFixed(3), rangePct: live.pct, hand: live.hand, players: spot.live.opponents},
  };
}

module.exports = {buildSpot, buildFoldedSpot, foldedEquity, advise, summarize, pickPosition, POSITIONS, PROFILES};
