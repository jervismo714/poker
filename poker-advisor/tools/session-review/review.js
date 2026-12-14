// Review after play: turns a session log (tools/mirror-advisor/lib/recorder.js, one JSON line per hand) into per-hand
// results and session totals. Nothing here is used while playing. Every figure the log could not support is left
// null and said so, never guessed: a board card that was never read stays "??" and the hand is marked incomplete.
const STREETS = ['preflop', 'flop', 'turn', 'river'];
const MAX_GAP_MS = 5 * 60 * 1000; // a longer pause between two hands may hide a rebuy or a table change: no result across it

/** Hands from the log's text; lines that are not a v1 hand record are skipped and counted. */
function parseLog(text) {
  const hands = [];
  const fixes = [], seen = new Set();
  let skipped = 0;
  for (const raw of text.split('\n')) {
    const line = raw.trim();
    if (!line) continue;
    try {
      const h = JSON.parse(line);
      if (h?.v === 1 && h.kind === 'fix' && h.uid && h.set) { fixes.push(h); continue; }
      if (h?.v !== 1 || !pair(h.hole?.card) || !Array.isArray(h.board) ||
          !Number.isInteger(h.street) || !STREETS[h.street] || !Array.isArray(h.streets) ||
          !STREETS.slice(0, h.street + 1).every((_, i) => h.streets[i])) { skipped++; continue; }
      if (h.uid && seen.has(h.uid)) continue;
      if (h.uid) seen.add(h.uid);
      h.board = h.board.slice(0, 5).map(b => /^[2-9TJQKA][cdhs]$/.test(b?.card) ? b : null);
      // One deal the recorder split in two (a capture break mid-hand): the later part joins the earlier one.
      const last = hands.at(-1);
      if (last && !last.ghost && sameDeal(last, h)) { joinDeal(last, h); continue; }
      // Logs written before the recorder dropped ghosts: the same two cards on the next tracker hand is one deal read twice.
      if (last && last.hole.card === h.hole.card && h.hand === (last.handEnd ?? last.hand) + 1 && (h.startStack ?? null) === null) h.ghost = true;
      // A hero with chips in front on a later street had not folded (a fold read while the cards were unread).
      if (Number.isInteger(h.folded) && h.streets.slice(h.folded + 1).some(s => s?.bet > 0)) h.folded = null;
      h.shown = Array.isArray(h.shown) ? h.shown.filter(s => pair(s?.cards)) : [];
      if (h.opp && (!Number.isFinite(h.t0) || !/^[a-zA-Z0-9_-]{1,64}$/.test(h.uid) ||
          !Array.isArray(h.opp) || ![...h.opp, ...(h.hero ? [h.hero] : [])].every(p =>
        /^(hero|\d{1,2},\d{1,2})$/.test(p?.k) && Array.isArray(p.bets) && Array.isArray(p.bets[0]) && p.bets.every(st =>
          Array.isArray(st) && st.every(e => Array.isArray(e) && Number.isFinite(e[0]) && Number.isInteger(e[1])))))) {
        delete h.opp;
        skipped++;
      }
      hands.push(h);
    } catch { skipped++; }
  }
  for (const f of fixes) {
    const h = hands.find(h => h.uid === f.uid);
    const p = h?.opp?.find(p => p.k === f.opp);
    if (!p) continue;
    if (positionNames(h.opp.length + 1).includes(f.set.pos)) {
      p.fixedPos = f.set.pos;
      h.revision = (h.revision || 0) + 1;
    }
    if (pair(f.set.shown) || f.set.shown === null) {
      p.revision = (p.revision || 0) + 1;
      h.shown = h.shown.filter(s => s.k !== p.k);
      if (f.set.shown) h.shown.push({k: p.k, pid: p.pid, cards: f.set.shown, confirmed: true, seat: h.opp.indexOf(p) + 1});
    }
  }
  return {hands, fixes, skipped};
}

const SPLIT_MS = 90 * 1000; // a split deal's parts are seconds apart; the same two cards again is 1 deal in 1,326

/**
 * `later` is the rest of deal `h`: the same two hole cards within SPLIT_MS, no board card read differently, and either
 * the recorder did not see it start from a deal (`fromDeal: false`) or it shows a board card `h` showed too.
 */
function sameDeal(h, later) {
  if (h.hole.card !== later.hole.card || !Number.isFinite(h.t1) || !Number.isFinite(later.t0)) return false;
  if (later.t0 - h.t1 > SPLIT_MS || later.t0 < h.t0) return false;
  if (Number.isInteger(h.hand) && Number.isInteger(later.hand) && later.hand <= (h.handEnd ?? h.hand)) return false; // a split moves the count on
  let shared = 0;
  for (let k = 0; k < 5; k++) {
    const a = h.board[k]?.card, b = later.board[k]?.card;
    if (a && b && a !== b) return false;
    if (a && b) shared++;
  }
  return later.fromDeal === false || shared > 0;
}

/** Adds the later part of a split deal to its first part: the streets, board cards and stacks the first part missed. */
function joinDeal(h, later) {
  const has = (v) => v !== null && v !== undefined;
  const reached = h.street;
  for (let k = 0; k < 5; k++) if (!h.board[k] && later.board[k]) h.board[k] = later.board[k];
  h.boardSeen = Math.max(h.boardSeen || 0, later.boardSeen || 0, h.board.filter(Boolean).length);
  if (later.street > reached) {
    for (let s = reached + 1; s <= later.street; s++) h.streets[s] = later.streets[s];
    h.street = later.street;
  }
  // A fold seen in the later part counts only from the street the first part reached (earlier, it was a misread).
  if (!has(h.folded) && Number.isInteger(later.folded) && later.folded >= reached) h.folded = later.folded;
  if (!has(h.allIn) && has(later.allIn)) h.allIn = later.allIn;
  if (!has(h.endStack) && has(later.endStack)) {
    h.endStack = later.endStack;
    h.endUncertain = later.endUncertain;
    h.endChecked = later.endChecked;
  }
  if (has(later.lastStack)) h.lastStack = later.lastStack;
  if (later.pot > (h.pot || 0)) h.pot = later.pot;
  for (const sh of later.shown) if (!h.shown.some((x) => x.k === sh.k)) h.shown.push(sh);
  h.t1 = Math.max(h.t1, later.t1);
  h.frames = (h.frames || 0) + (later.frames || 0);
  if (Number.isInteger(later.hand)) h.handEnd = later.hand; // the tracker's count goes on from the later part
  h.joined = (h.joined || 0) + 1;
}

/** The kind of the hero's last action on a street ("BET, CALL" counts as the call). */
const category = (action) => {
  const a = String(action || '').toUpperCase().split(',').pop().trim();
  if (a === 'FOLD') return 'fold';
  if (a === 'CHECK' || a === 'CALL') return 'passive';
  if (a === 'BET' || a === 'RAISE' || a === 'ALL-IN') return 'aggressive';
  return null;
};

/** The blind the hero posted from their position (0 when not a blind or not known). */
const blindOf = (pos) => ((pos === 'SB' || pos === 'SB/BTN') ? 0.5 : pos === 'BB' ? 1 : 0);

/**
 * The hero stayed in the hand after street `s`: a later street saw them fold, or no fold was seen and the board went on.
 * A call that closes the betting is gathered into the pot at once, so its chips are often never seen in front of the hero.
 */
const stayed = (h, s) => h.allIn === null || h.allIn === undefined || h.allIn > s ?
  (h.folded !== null && h.folded !== undefined ? h.folded > s : h.street > s) : false;

/** The hero's chips on street `s`: the bet seen, or the bet they must have called to stay in. */
function putOn(h, s) {
  const st = h.streets[s];
  const seen = st.bet || 0;
  return stayed(h, s) && st.faced > seen ? st.faced : seen;
}

/** On the last street, a bet faced and no fold: a call when the stack dropped by exactly the chips this needs. */
function calledLast(h, s) {
  const st = h.streets[s];
  if (s !== h.street || h.folded !== null || h.allIn === s || !(st.faced > (st.bet || 0))) return false;
  if (h.startStack === null || h.startStack === undefined || h.lastStack === null || h.lastStack === undefined) return false;
  let put = 0;
  for (let k = 0; k < s; k++) put += putOn(h, k);
  put += st.faced;
  return Math.abs(h.startStack - h.lastStack - put) <= Math.max(0.25, 0.01 * h.startStack);
}

/** What the hero did on one street, from the chips seen in front of them; null when it cannot be told. */
function heroAction(h, s) {
  const st = h.streets[s];
  const out = (k) => k !== null && k !== undefined && k < s;
  if (out(h.folded) || out(h.allIn)) return null; // nothing to do after folding or going all-in
  if (h.folded === s) return 'FOLD';
  if (h.allIn === s) return 'ALL-IN';
  if (st.raised) {
    const own = s > 0 && !st.faced ? 'BET' : 'RAISE';
    // Raised over after betting: the last decision on the street was the call (the advice kept is the one for it).
    if (st.faced > (st.bet || 0) && (stayed(h, s) || calledLast(h, s))) return s > 0 ? 'BET, CALL' : 'RAISE, CALL';
    return own;
  }
  const base = s === 0 ? blindOf(h.position && h.position.name) : 0;
  if (st.bet > base) return 'CALL';
  if (st.faced > (st.bet || 0) && (stayed(h, s) || calledLast(h, s))) return 'CALL'; // the call's chips went straight to the pot
  const moved = h.street > s || (h.folded === null && h.street === s && s === 3);
  if (moved && !st.faced) return 'CHECK';
  return null;
}

/** A call read from the hero staying in (or the stack), not from chips seen in front of them. */
const inferredCall = (h, s) => heroAction(h, s) === 'CALL' && !(h.streets[s].bet > (s === 0 ? blindOf(h.position && h.position.name) : 0));

/**
 * Advice that cannot fit the bet the hero faced on that street: an open raise to less than the bet already in front of
 * them, or a check while facing a bet. The advisor did not refresh it for the later decision, so it is not compared.
 */
function staleAdvice(st) {
  const adv = st.advice;
  if (!adv || !(st.faced > 0)) return false;
  const a = String(adv.action || '').toUpperCase();
  if (a === 'CHECK') return true;
  const to = /raise to\s+([\d.]+)/i.exec(`${adv.best || ''} ${adv.headline || ''}`);
  return a === 'RAISE' && !!to && +to[1] <= st.faced;
}

/** The next hand follows this one in the tracker's count; a hand dropped from the log (cards never read) breaks the chain. */
const follows = (h, n) => !Number.isInteger(h.hand) || !Number.isInteger(n.hand) || n.hand === (h.handEnd ?? h.hand) + 1;

/** Chips the hero put in over the hand's streets (blinds, calls, bets, raises): the chips seen in front of them, or a call they must have made. */
const investedOf = (h) => {
  const bets = h.streets.slice(0, h.street + 1).map((st, s) => (calledLast(h, s) ? st.faced : putOn(h, s)));
  bets[0] = Math.max(bets[0], h.position?.fromButton ? blindOf(h.position.name) : 0); // a blind folded before its chips were seen
  const sum = +bets.reduce((a, b) => a + b, 0).toFixed(2);
  return h.startStack === null || h.startStack === undefined ? sum : Math.min(h.startStack, sum);
};

/**
 * Net result of hand `i` in the log's unit, and how it was found (`method`). Null when it cannot be trusted.
 * exact: stack read once stable after the payout (endStack). stack-delta: the next hand's starting stack, when it
 * directly follows. action-based: a fold, so minus the chips put in. estimated: the last stack seen in the hand.
 * A stack-based result must also fit what the hero put in (between losing it all and winning the pot, a few % of
 * the stack aside); if not, the hand is `needs-check` and neither figure is used.
 */
function netOf(hands, i) {
  const h = hands[i], next = hands[i + 1];
  const has = (v) => v !== null && v !== undefined;
  const prev = hands[i - 1];
  const conflict = prev && h.session && prev.session === h.session && follows(prev, h) &&
    prev.unit === h.unit && has(prev.endStack) && has(h.startStack) && prev.endStack !== h.startStack;
  // A checked payout used the adjacent deal even if unread hole cards kept that deal out of the log.
  const skippedDeal = h.endChecked !== true && has(h.endStack) && next && !follows(h, next) &&
    !(h.session && next.session && h.session !== next.session);
  // A fold loses exactly the chips put in, whatever the stack reads did: only an unknown blind (no chips seen, no position) is left open.
  if (has(h.folded) && (h.startUncertain || h.endUncertain || conflict || skippedDeal || !has(h.startStack))) {
    const invested = investedOf(h);
    const grew = has(h.endStack) && has(h.startStack) && h.endStack - h.startStack > -invested + 0.01; // a "fold" that won chips was misread
    if (!invested && !h.position?.fromButton) return {net: null, why: 'folded without chips seen and position unknown', method: null};
    // A real fold faced a bet or had chips in front; a "fold" that did neither may be a hand checked down and won.
    const fs = h.streets[h.folded], real = fs.faced > 0 || fs.bet > 0;
    // Chips never seen in front (inferred blind, or none): antes and straddles may be missing, so the figure is flagged estimated.
    const seen = h.streets.slice(0, h.street + 1).some((x) => x.bet > 0);
    if (!grew && real) return {net: invested ? -invested : 0, estimated: !seen, why: seen ? 'folded: minus the chips put in' : 'folded: the blind, no chips seen (antes or straddles not counted)', method: 'action-based'};
  }
  if (h.startUncertain || h.endUncertain || conflict || skippedDeal)
    return {net: null, why: 'stack at the deal did not settle consistently', method: 'needs-check', check: true};
  if (!has(h.startStack)) return {net: null, why: 'stack not read', method: null};
  const invested = investedOf(h), folded = has(h.folded);
  const chained = next && !next.startUncertain && next.unit === h.unit && has(next.startStack) && next.t0 - h.t1 <= MAX_GAP_MS;
  let net = null, method = null, why = null;
  if (has(h.endStack)) { net = h.endStack - h.startStack; method = 'exact'; }
  else if (chained && follows(h, next)) { net = next.startStack - h.startStack; method = 'stack-delta'; }
  else if (folded) { net = -invested; method = 'action-based'; why = 'folded: minus the chips put in'; }
  else if (has(h.lastStack)) {
    net = h.lastStack - h.startStack; method = 'estimated';
    why = chained ? 'next hand missing from the log: last stack seen in the hand' : 'from the last stack seen in the hand';
  }
  if (net === null) return {net: null, why: 'no stack after the hand', method: null};
  net = +net.toFixed(2);
  if (folded && net > 0) return {net: null, why: 'stack grew after folding', method: 'needs-check', check: true};
  if (net < -h.startStack - 0.01) return {net: null, why: 'lost more than the stack: misread', method: null};
  if (h.pot && net > h.pot + 0.01) return {net: null, why: 'stack grew more than the pot (rebuy or top-up?)', method: null};
  const tol = 0.01 * h.startStack;
  if ((method === 'exact' || method === 'stack-delta') && (folded ? Math.abs(net + invested) > tol : net < -invested - tol || (h.pot && net > h.pot - invested + tol)))
    return {net: null, why: `stack change ${net} does not fit the ${invested} put in${folded ? ' (folded)' : ''}: check this hand`, method: 'needs-check', check: true};
  return {net, estimated: method === 'estimated', why, method};
}

/** One hand made ready to show: cards, result, what the hero did and what the advisor had said, per street. */
function reviewHand(hands, i, log, chart = null) {
  const h = hands[i];
  const board = h.board.map((b) => (b ? b.card : null));
  const missing = board.map((c, k) => (c ? null : k + 1)).filter(Boolean);
  const {net, estimated, why, method, check} = netOf(hands, i);
  const streets = [];
  for (let s = 0; s <= h.street; s++) {
    const did = heroAction(h, s);
    const adv = h.streets[s].advice;
    if (!did && !adv) continue;
    const stale = staleAdvice(h.streets[s]);
    const differs = Boolean(!stale && did && adv && category(did) && category(adv.action) && category(did) !== category(adv.action));
    streets.push({street: STREETS[s], did, inferred: inferredCall(h, s), advised: adv ? adv.action : null, headline: adv ? adv.headline : null, stale, differs});
  }
  const rows = oppHand(h, log);
  const hero = rows.find(p => p.k === 'hero');
  const walk = hero ? hero.line === 'walk' : h.position?.name === 'BB' && h.position.fromButton &&
    h.street === 0 && h.folded === null && h.streets[0].bet === 1 && !h.streets[0].faced;
  const vpip = hero ? (hero.stats.vpip.opp ? !!hero.stats.vpip.n : null) : walk ? null : isVpip(h);
  const showdown = h.shown.length > 0 || (h.folded === null && h.street === 3 && h.boardSeen === 5);
  let bot = null;
  if (chart && h.opp) { const seats = seatsOf(h); bot = botFor(chart, h, seats, events(seats, 0)); }
  return {
    n: i + 1, hand: h.hand, t0: h.t0, hole: h.hole.card, holeSure: h.hole.n >= 2,
    board, boardSeen: h.boardSeen, incomplete: missing.length > 0, missing,
    position: hero?.pos || h.position?.name || null, positionSure: Boolean(hero?.pos || h.position?.fromButton),
    unit: h.unit || 'BB', net, estimated: Boolean(estimated), method, check: Boolean(check), netWhy: why, pot: h.pot,
    reached: STREETS[h.folded ?? h.street], folded: h.folded === null ? null : STREETS[h.folded], allIn: h.allIn !== null && h.allIn !== undefined,
    showdown, shown: h.shown, streets, differs: streets.some((s) => s.differs),
    uid: h.uid, opponents: rows.filter(p => p !== hero), walk, vpip,
    session: typeof h.session === 'string' ? h.session : null, players: h.players || null, bb: h.bb > 0 ? h.bb : null,
    threeBet: hero?.stats.threeBet.opp ? !!hero.stats.threeBet.n : null,
    pfr: hero ? (hero.stats.pfr.opp ? !!hero.stats.pfr.n : null) : vpip === null ? null : Boolean(h.streets[0].raised),
    bot,
  };
}

/** Put money in voluntarily before the flop: more than the posted blind, or saw the flop from outside the big blind. */
function isVpip(h) {
  const pos = h.position?.fromButton && h.position.name;
  if (!pos && h.streets[0].bet <= 1) return null;
  if (h.streets[0].bet > (pos ? blindOf(pos) : 1)) return true;
  return h.folded !== 0 && h.street >= 1 && pos !== 'BB' && pos !== null && pos !== undefined;
}

const pct = (a, b) => (b ? Math.round((100 * a) / b) : null);

/** Session totals use the same default selection and conversion as the report. */
function summarize(reviewed) {
  const counted = reviewed.filter((r) => r.net !== null && !r.estimated);
  const {total} = groupRows(reviewed, 'position');
  const byPos = Object.create(null);
  for (const r of reviewed) {
    const k = r.position || 'unknown';
    const p = byPos[k] || (byPos[k] = {hands: 0, decisions: 0, raisesKnown: 0, vpip: 0, pfr: 0, net: null, unit: null, counted: 0});
    p.hands++; if (r.vpip !== null) p.decisions++; if (r.pfr !== null) p.raisesKnown++; if (r.vpip) p.vpip++; if (r.pfr) p.pfr++;
    if (r.net !== null && !r.estimated) {
      p.unit = p.counted && p.unit !== r.unit ? 'mixed' : r.unit;
      p.net = p.unit === 'mixed' ? null : +((p.net ?? 0) + r.net).toFixed(2);
      p.counted++;
    }
  }
  for (const p of Object.values(byPos)) { p.vpipPct = pct(p.vpip, p.decisions); p.pfrPct = pct(p.pfr, p.raisesKnown); }
  const sorted = total.net !== null ? [...counted].sort((a, b) => a.net - b.net) : [];
  const t0 = reviewed.length ? reviewed[0].t0 : null;
  return {
    hands: reviewed.length, counted: total.counted, unit: total.unit, net: total.net, bb100: total.bb100,
    estimated: total.estimated, needsCheck: total.needsCheck,
    vpipPct: pct(reviewed.filter((r) => r.vpip).length, reviewed.filter(r => r.vpip !== null).length), pfrPct: pct(reviewed.filter((r) => r.pfr).length, reviewed.filter(r => r.pfr !== null).length),
    walks: reviewed.filter(r => r.walk).length, unknown: reviewed.filter(r => !r.walk && r.vpip === null).length,
    won: counted.filter((r) => r.net > 0).length, lost: counted.filter((r) => r.net < 0).length,
    biggestWins: sorted.filter((r) => r.net > 0).slice(-3).reverse(), biggestLosses: sorted.filter((r) => r.net < 0).slice(0, 3),
    showdownLosses: counted.filter((r) => r.shown.length && r.net < 0),
    differs: reviewed.filter((r) => r.differs),
    botChecked: reviewed.filter((r) => r.bot).length, botDiffers: reviewed.filter((r) => r.bot?.differs),
    incomplete: reviewed.filter((r) => r.incomplete).length,
    byPosition: byPos, start: t0, end: reviewed.length ? reviewed[reviewed.length - 1].t0 : null,
  };
}

/**
 * Rows grouped (position: HJ/LJ are MP, UTG* are EP) by 'position' | 'session' | 'date' with a totals row. Self-contained: the report page runs this same
 * function. Results flagged estimated count only when `opts.estimated`; a figure that cannot be told is null.
 */
function groupRows(rows, by, opts = {}) {
  const day = (t) => { const d = new Date(t); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
  const posKey = (p) => (!p ? 'unknown' : p === 'HJ' || p === 'LJ' ? 'MP' : /^UTG/.test(p) ? 'EP' : p);
  const keyOf = (r) => (by === 'session' ? r.session || 'unknown' : by === 'date' ? (r.t0 ? day(r.t0) : 'unknown') : posKey(r.position));
  const pct = (a, b) => (b ? Math.round((100 * a) / b) : null);
  const map = new Map();
  if (by === 'position') for (const k of ['BTN', 'CO', 'MP', 'EP', 'SB', 'BB']) map.set(k, []);
  for (const r of rows) { const k = keyOf(r); if (!map.has(k)) map.set(k, []); map.get(k).push(r); }
  const sum = (key, list) => {
    const c = list.filter((r) => r.net !== null && (opts.estimated || !r.estimated));
    const units = [...new Set(c.map((r) => r.unit))], bbs = [...new Set(c.map((r) => r.bb))];
    const net = units.length === 1 ? +c.reduce((a, r) => a + r.net, 0).toFixed(2) : null;
    const bb = bbs.length === 1 ? bbs[0] : null;
    const ok = c.length && units.length === 1;
    const inBB = ok && units[0] === 'BB';
    const profitBB = !ok ? null : inBB ? net : bb ? +(net / bb).toFixed(2) : null;
    const profitChips = !ok ? null : inBB ? (bb ? +(net * bb).toFixed(2) : null) : net;
    const dec = (f) => list.filter((r) => r[f] !== null && r[f] !== undefined);
    return {
      key, unit: units.length === 1 ? units[0] : units.length ? 'mixed' : null, hands: list.length, counted: c.length, won: c.filter((r) => r.net > 0).length, net, profitBB, profitChips,
      bb100: profitBB !== null ? +((100 * profitBB) / c.length).toFixed(1) : null,
      vpipPct: pct(dec('vpip').filter((r) => r.vpip).length, dec('vpip').length), pfrPct: pct(dec('pfr').filter((r) => r.pfr).length, dec('pfr').length),
      threeBetPct: pct(dec('threeBet').filter((r) => r.threeBet).length, dec('threeBet').length),
      needsCheck: list.filter((r) => r.check).length, walks: list.filter((r) => r.walk).length, unknown: list.filter((r) => !r.walk && r.vpip === null).length,
      estimated: list.filter((r) => r.net !== null && r.estimated).length, estimatedUsed: !!opts.estimated,
    };
  };
  const rank = (k) => { const i = ['BTN', 'CO', 'MP', 'EP', 'SB', 'BB', 'SB/BTN', 'unknown'].indexOf(k); return i < 0 ? 99 : i; };
  const keys = [...map.keys()].sort((a, b) => (by === 'position' ? rank(a) - rank(b) : a < b ? -1 : a > b ? 1 : 0));
  return {groups: keys.map((k) => sum(k, map.get(k))), total: sum('Total', rows)};
}

/** Cumulative net over the hands that have a result, in the order played: [{n, cum}]. */
function cumulative(rows, opts = {}) {
  let cum = 0, n = 0;
  const counted = rows.filter((r) => r.net !== null && (opts.estimated || !r.estimated));
  if (counted.some(r => r.unit !== counted[0].unit)) return [];
  return counted.map((r) => ({n: ++n, hand: r.n, cum: (cum = +(cum + r.net).toFixed(2))}));
}

const {positionNames} = require('../../src/core.js');
const {botFor} = require('./bot-chart.js');
const {createHash} = require('crypto');
const hash = s => createHash('sha256').update(s).digest('hex');
const metrics = ['vpip', 'pfr', 'threeBet', 'cbet', 'af'];
const count = (n = 0, opp = 0, unknown = 0) => ({n: +n, opp, unknown});
const unknown = () => count(0, 0, 1);
const ranks = '23456789TJQKA';
const pair = s => typeof s === 'string' && /^([2-9TJQKA][cdhs]){2}$/.test(s) && s.slice(0, 2) !== s.slice(2);

function handClass(cards) {
  const [a, b] = cards.match(/../g).sort((a, b) => ranks.indexOf(b[0]) - ranks.indexOf(a[0]));
  return a[0] + b[0] + (a[0] === b[0] ? '' : a[1] === b[1] ? 's' : 'o');
}

function reliableShows(h) {
  const shows = h.shown.filter(s => pair(s.cards) && s.k && s.confirmed === true);
  const used = [h.hole.card, ...h.board.map(c => c?.card), ...shows.map(s => s.cards)].filter(Boolean).join('').match(/../g) || [];
  return shows.filter(s => shows.filter(t => t.k === s.k).length === 1 &&
    s.cards.match(/../g).every(c => used.indexOf(c) === used.lastIndexOf(c)));
}

function seatsOf(h) {
  const hero = h.hero || {k: 'hero', x: .5, y: .85, bets: [[], [], [], []]};
  const seats = [hero, ...h.opp].map(p => ({...p, pos: null, post: 0, stats: Object.fromEntries(metrics.map(m => [m, count()])),
    line: 'unknown', coverage: {preflop: 'known', order: 'known'}}));
  const angle = p => Math.atan2(p.y - .52, p.x - .5);
  seats.sort((a, b) => angle(a) - angle(b));
  const button = seats.findIndex(p => p.k === h.dealer);
  const n = seats.length, names = positionNames(n);
  const sure = button >= 0 && seats.every((p, i) => Number.isFinite(angle(p)) && !(p.first > 1) &&
    (!i || angle(p) !== angle(seats[i - 1])));
  seats.forEach((p, i) => {
    p.order = sure ? (i - button + n + (n === 2 ? 0 : n - 3)) % n : null;
    p.pos = p.fixedPos || names[p.order] || null;
    p.post = blindOf(p.pos);
    if (p.order === 0 && n >= 4 && p.bets[0]?.[0]?.[0] === 2 && p.bets[0][0][1] === 1) p.post = 2;
  });
  return seats;
}

// Keep frame boundaries. Even if position resolves an opener, a simultaneous
// response is insufficient evidence of an opportunity facing that raise.
function events(seats, street) {
  const frames = new Map();
  function add(frame, event) {
    if (!frames.has(frame)) frames.set(frame, []);
    frames.get(frame).push(event);
  }
  for (const p of seats) {
    let high = street ? 0 : p.post;
    for (const [to, frame] of p.bets[street] || []) {
      if (to > high) add(frame, {p, to});
      high = Math.max(high, to);
    }
    if (p.gone?.[0] === street && !(p.allin?.[0] <= street)) add(p.gone[1], {p, fold: true});
  }
  return [...frames].sort(([a], [b]) => a - b).map(([, group]) => group.sort((a, b) => a.p.order - b.p.order));
}

function preflop(seats) {
  let top = Math.max(1, ...seats.map(p => p.post)), raises = 0, last = null, limped = false;
  for (const group of events(seats, 0)) {
    const bets = group.filter(e => !e.fold);
    const aggression = bets.some(e => e.to > top);
    const simultaneous = aggression && bets.length > 1;
    const unresolved = simultaneous && (raises || bets.some(e => e.p.order === null) || top === 2 || limped);
    for (const {p, to, fold} of group) {
      const raise = to > top;
      p.acted = true;
      // Folds cannot change the high bet, but may fall on either side of a raise.
      if (simultaneous || (fold && aggression)) {
        p.coverage.order = 'unknown';
        if (!p.stats.threeBet.opp) p.stats.threeBet = unknown();
      } else if (raises === 1 && last !== p && !p.stats.threeBet.unknown) p.stats.threeBet = count(raise, 1);
      if (fold) continue;
      p.voluntary = true;
      if (unresolved) p.uncertainRaise = true;
      if (raise) {
        p.raised = true;
        last = unresolved ? null : p;
        top = to;
        raises++;
        p.line = raises === 1 ? (limped ? 'iso-raise' : 'open') : raises === 2 ? '3bet' : '4bet+';
      } else if (!p.raised) {
        p.line = raises >= 3 ? 'call-4bet+' : raises === 2 ? 'call-3bet' : raises ? 'call-open' : p.post === .5 ? 'complete' : 'limp';
        limped = true;
      }
    }
  }
  return {last, raises, top};
}

function postflop(h, seats, last) {
  for (let street = 1; street <= h.street; street++) {
    let top = 0;
    const partial = (h.complete === false && street === h.street) || h.streets[street]?.observed === false;
    const canBet = street === 1 && last && last.allin?.[0] !== 0 && last.gone?.[0] !== 0;
    for (const group of events(seats, street)) {
      const bets = group.filter(e => !e.fold);
      const tied = bets.length > 1 && bets.some(e => e.to > top);
      if (canBet && !top && tied && bets.some(e => e.p === last)) last.stats.cbet = unknown();
      for (const {p, to} of bets) {
        if (partial || tied) {
          p.stats.af.unknown = 1;
          p.coverage.order = 'unknown';
        } else if (to > top) p.stats.af.n++;
        else p.stats.af.opp++;
        if (canBet && !top && p === last) p.stats.cbet = partial || tied ? unknown() : count(1, 1);
      }
      top = Math.max(top, ...bets.map(e => e.to));
    }
    if (partial) for (const p of seats) if (!(p.gone?.[0] < street)) {
      p.stats.af.unknown = 1;
      p.coverage.order = 'unknown';
    }
    if (canBet && !top) last.stats.cbet = !partial && h.street > 1 ? count(0, 1) : unknown();
    if (canBet && last.stats.cbet.unknown) last.coverage.order = 'unknown';
  }
}

function oppHand(h, log = 'session') {
  if (!h.opp?.length || !h.uid) return [];
  const seats = seatsOf(h);
  const {last, raises, top} = preflop(seats);
  postflop(h, seats, last);
  const shows = reliableShows(h);
  const session = /^[a-f0-9]{16}$/.test(h.session) ? h.session : hash(log).slice(0, 16);
  const late = !h.fromDeal || h.unit !== 'BB' || (!h.street && h.complete === false) ||
    seats.some(p => p.bets[0]?.[0]?.[1] === 1 && p.bets[0][0][0] > Math.max(1, p.post));
  return seats.map(p => {
    const {k, pos, stats, coverage} = p;
    const high = Math.max(0, ...p.bets[0].map(e => e[0]));
    if (p.uncertainRaise && h.street) stats.cbet = unknown();
    const walk = pos === 'BB' && !h.street && !raises && !p.voluntary &&
      seats.every(q => q === p || (!q.voluntary && q.gone?.[0] === 0));
    if (late || p.first > 1 || p.cards?.firstCards === false && k !== 'hero' ||
        (!pos && high <= 1) || (!p.acted && !walk && !(h.street && p.post === top))) {
      coverage.preflop = coverage.order = 'unknown';
      for (const m of metrics) stats[m] = unknown();
      p.line = 'unknown';
    } else if (walk) p.line = 'walk';
    else {
      stats.vpip = count(!!p.voluntary, 1);
      stats.pfr = p.uncertainRaise ? unknown() : count(!!p.raised, 1);
      if (p.uncertainRaise) p.line = 'unknown';
      if (!p.voluntary && h.street && !raises && p.gone?.[0] !== 0 && p.allin?.[0] !== 0 && p.post === top) {
        if (pos === 'BB') p.line = 'bb-check';
        else if (p.post === 2) p.line = 'straddle-check';
      }
    }
    const pid = typeof p.pid === 'string' && /^[a-f0-9]{16}$/.test(p.pid) ? p.pid : null;
    const sid = p.named && /^s?\d+$/.test(p.sid) ? p.sid : null;
    const duplicate = seats.some(q => q !== p && (pid && pid === q.pid || sid && sid === q.sid || p.k === q.k));
    const id = k === 'hero' || p.ambiguous || duplicate ? null : pid || (sid ? `session:${session}:${sid}` : null);
    const show = shows.find(s => s.k === k && (s.pid ?? null) === pid);
    const shown = id && show && h.complete !== false ? show.cards : null;
    return {players: seats.length, bb: h.bb > 0 ? h.bb : null, uid: h.uid, revision: (h.revision || 0) + (p.revision || 0), log: session, t0: h.t0, complete: h.complete !== false, id, sid, k, pos, posSure: !!pos,
      line: p.line, reached: STREETS[p.gone?.[0] ?? h.street], shown, cls: shown ? handClass(shown) : null,
      board: h.board.map(c => c?.card || null), coverage, stats};
  });
}

function summarizeOpponents(rows, minHands = 20) {
  const groups = new Map();
  for (const r of rows) {
    if (!groups.has(r.id)) groups.set(r.id, {id: r.id, hands: 0, walks: 0, lines: new Map(),
      stats: Object.fromEntries(metrics.map(m => [m, count()]))});
    const g = groups.get(r.id);
    g.hands++;
    if (r.line === 'walk') g.walks++;
    for (const m of metrics) {
      const stat = g.stats[m];
      for (const field of ['n', 'opp', 'unknown']) stat[field] += r.stats[m][field];
      stat.pct = stat.opp >= minHands && m !== 'af' ? pct(stat.n, stat.opp) : null;
    }
    if (!r.id) continue;
    const key = (r.pos || '?') + ' ' + r.line;
    if (!g.lines.has(key)) g.lines.set(key, {hands: 0, classes: []});
    const line = g.lines.get(key);
    line.hands++;
    if (r.cls) line.classes.push(r.cls);
  }
  return [...groups.values()];
}

/** The whole review from the log's text. */
function reviewSession(text, log, {chart = null} = {}) {
  const {hands, skipped} = parseLog(text);
  const reviewed = hands.map((_, i) => reviewHand(hands, i, log, chart)).filter((_, i) => !hands[i].ghost);
  const opponentRows = reviewed.flatMap(h => h.opponents);
  const joined = hands.reduce((n, h) => n + (h.ghost ? 0 : h.joined || 0), 0);
  return {opponentRows, opponents: summarizeOpponents(opponentRows), hands: reviewed, summary: summarize(reviewed), skipped, joined,
    chart: chart ? {label: chart.label || '', made: chart.made || '', players: chart.players} : null};
}

module.exports = {seatsOf, events, investedOf, sameDeal, joinDeal, groupRows, cumulative, oppHand, summarizeOpponents, pair, hash, parseLog, reviewHand, reviewSession, summarize, heroAction, staleAdvice, netOf, category, STREETS};
