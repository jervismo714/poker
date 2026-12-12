// Review after play: turns a session log (tools/mirror-advisor/lib/recorder.js, one JSON line per hand) into per-hand
// results and session totals. Nothing here is used while playing. Every figure the log could not support is left
// null and said so, never guessed: a board card that was never read stays "??" and the hand is marked incomplete.
const STREETS = ['preflop', 'flop', 'turn', 'river'];
const MAX_GAP_MS = 5 * 60 * 1000; // a longer pause between two hands may hide a rebuy or a table change: no result across it

/** Hands from the log's text; lines that are not a v1 hand record are skipped and counted. */
function parseLog(text) {
  const hands = [];
  let skipped = 0;
  for (const raw of text.split('\n')) {
    const line = raw.trim();
    if (!line) continue;
    try {
      const h = JSON.parse(line);
      if (h && h.v === 1 && h.hole) hands.push(h); else skipped++;
    } catch { skipped++; }
  }
  return {hands, skipped};
}

const category = (action) => {
  const a = String(action || '').toUpperCase();
  if (a === 'FOLD') return 'fold';
  if (a === 'CHECK' || a === 'CALL') return 'passive';
  if (a === 'BET' || a === 'RAISE' || a === 'ALL-IN') return 'aggressive';
  return null;
};

/** The blind the hero posted from their position (0 when not a blind or not known). */
const blindOf = (pos) => (pos === 'SB' ? 0.5 : pos === 'BB' ? 1 : 0);

/** What the hero did on one street, from the chips seen in front of them; null when it cannot be told. */
function heroAction(h, s) {
  const st = h.streets[s];
  if (h.folded === s) return 'FOLD';
  if (h.allIn === s) return 'ALL-IN';
  if (st.raised) return s > 0 && !st.faced ? 'BET' : 'RAISE';
  const base = s === 0 ? blindOf(h.position && h.position.name) : 0;
  if (st.bet > base) return 'CALL';
  const moved = h.street > s || (h.folded === null && h.street === s && s === 3);
  if (moved && !st.faced) return 'CHECK';
  return null;
}

/** Net result of hand `i` in the log's unit: next hand's starting stack minus this one's. Null when it cannot be trusted. */
function netOf(hands, i) {
  const h = hands[i], next = hands[i + 1];
  if (h.startStack === null || h.startStack === undefined) return {net: null, why: 'stack not read'};
  let net = null, estimated = false;
  if (next && next.unit === h.unit && next.startStack !== null && next.startStack !== undefined && next.t0 - h.t1 <= MAX_GAP_MS) net = next.startStack - h.startStack;
  else if (h.lastStack !== null && h.lastStack !== undefined) { net = h.lastStack - h.startStack; estimated = true; }
  if (net === null) return {net: null, why: 'no stack after the hand'};
  net = +net.toFixed(2);
  if (net < -h.startStack - 0.01) return {net: null, why: 'lost more than the stack: misread'};
  if (h.pot && net > h.pot + 0.01) return {net: null, why: 'stack grew more than the pot (rebuy or top-up?)'};
  return {net, estimated, why: estimated ? 'from the last stack seen in the hand' : null};
}

/** One hand made ready to show: cards, result, what the hero did and what the advisor had said, per street. */
function reviewHand(hands, i) {
  const h = hands[i];
  const board = h.board.map((b) => (b ? b.card : null));
  const missing = board.map((c, k) => (c ? null : k + 1)).filter(Boolean);
  const {net, estimated, why} = netOf(hands, i);
  const streets = [];
  for (let s = 0; s <= h.street; s++) {
    const did = heroAction(h, s);
    const adv = h.streets[s].advice;
    if (!did && !adv) continue;
    const differs = Boolean(did && adv && category(did) && category(adv.action) && category(did) !== category(adv.action));
    streets.push({street: STREETS[s], did, advised: adv ? adv.action : null, headline: adv ? adv.headline : null, differs});
  }
  const showdown = h.shown.length > 0 || (h.folded === null && h.street === 3 && h.boardSeen === 5);
  return {
    n: i + 1, hand: h.hand, t0: h.t0, hole: h.hole.card, holeSure: h.hole.n >= 2,
    board, boardSeen: h.boardSeen, incomplete: missing.length > 0, missing,
    position: h.position ? h.position.name : null, positionSure: Boolean(h.position && h.position.fromButton),
    unit: h.unit || 'BB', net, estimated: Boolean(estimated), netWhy: why, pot: h.pot,
    reached: STREETS[h.street], folded: h.folded === null ? null : STREETS[h.folded], allIn: h.allIn !== null && h.allIn !== undefined,
    showdown, shown: h.shown, streets, differs: streets.some((s) => s.differs),
    vpip: isVpip(h), pfr: Boolean(h.streets[0].raised),
  };
}

/** Put money in voluntarily before the flop: more than the posted blind, or saw the flop from outside the big blind. */
function isVpip(h) {
  const pos = h.position && h.position.name;
  if (h.streets[0].bet > (pos ? blindOf(pos) : 1)) return true;
  return h.folded !== 0 && h.street >= 1 && pos !== 'BB' && pos !== null && pos !== undefined;
}

const pct = (a, b) => (b ? Math.round((100 * a) / b) : null);

/** Session totals over reviewed hands. bb/100 only when every counted result is in big blinds. */
function summarize(reviewed) {
  const counted = reviewed.filter((r) => r.net !== null);
  const net = +counted.reduce((a, r) => a + r.net, 0).toFixed(2);
  const units = [...new Set(counted.map((r) => r.unit))];
  const inBB = units.length === 1 && units[0] === 'BB';
  const byPos = {};
  for (const r of reviewed) {
    const k = r.position || 'unknown';
    const p = byPos[k] || (byPos[k] = {hands: 0, vpip: 0, pfr: 0, net: 0, counted: 0});
    p.hands++; if (r.vpip) p.vpip++; if (r.pfr) p.pfr++;
    if (r.net !== null) { p.net = +(p.net + r.net).toFixed(2); p.counted++; }
  }
  for (const p of Object.values(byPos)) { p.vpipPct = pct(p.vpip, p.hands); p.pfrPct = pct(p.pfr, p.hands); }
  const sorted = [...counted].sort((a, b) => a.net - b.net);
  const t0 = reviewed.length ? reviewed[0].t0 : null;
  return {
    hands: reviewed.length, counted: counted.length, unit: units.length === 1 ? units[0] : units.length ? 'mixed' : 'BB',
    net, bb100: inBB && counted.length ? +((100 * net) / counted.length).toFixed(1) : null,
    vpipPct: pct(reviewed.filter((r) => r.vpip).length, reviewed.length), pfrPct: pct(reviewed.filter((r) => r.pfr).length, reviewed.length),
    won: counted.filter((r) => r.net > 0).length, lost: counted.filter((r) => r.net < 0).length,
    biggestWins: sorted.filter((r) => r.net > 0).slice(-3).reverse(), biggestLosses: sorted.filter((r) => r.net < 0).slice(0, 3),
    showdownLosses: reviewed.filter((r) => r.shown.length && r.net !== null && r.net < 0),
    differs: reviewed.filter((r) => r.differs),
    incomplete: reviewed.filter((r) => r.incomplete).length,
    byPosition: byPos, start: t0, end: reviewed.length ? reviewed[reviewed.length - 1].t0 : null,
  };
}

/** The whole review from the log's text. */
function reviewSession(text) {
  const {hands, skipped} = parseLog(text);
  const reviewed = hands.map((_, i) => reviewHand(hands, i));
  return {hands: reviewed, summary: summarize(reviewed), skipped};
}

module.exports = {parseLog, reviewHand, reviewSession, summarize, heroAction, netOf, category, STREETS};
