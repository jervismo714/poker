// Live opponent profiler: counts what each opponent seat does, hand by hand, from the action tracker's readings.
// Pure bookkeeping (no screen reading, no EV code): feed it `observe` frames and read `stats`. Everything is kept in
// memory plus an optional store (a small JSON file), expires after `ttlHours`, and `wipe` forgets it all.
const C = require('../../../src/core.js');
const Seats = require('../../../src/seats.js');
const {sameName} = require('./names.js');

const SAME_SEAT = 0.06;      // seats closer than this (0..1 table units) are one seat across frames, as in the tracker
const LEFT_AFTER_MS = 90 * 1000; // a seat nobody is read at for this long has been vacated
const PARK_MS = 90 * 1000;   // a player replaced by a different name (an action label over the plate?) is kept this long in case the name comes back
const SWAP_FRAMES = 4;       // frames in a row showing a different name before the seat counts as a new player
const MAX_SHOWN = 30;        // showdown hands remembered per seat
const STREETS = ['pre', 'flop', 'turn', 'river'];
const streetOf = (boardCount) => STREETS[boardCount >= 5 ? 3 : boardCount >= 4 ? 2 : boardCount >= 3 ? 1 : 0];
const emptySeat = (id, x, y, now) => ({id, x, y, nickname: null, sig: null, text: null, firstSeen: now, lastSeen: now, hands: 0, vpip: 0, pfr: 0,
  threeBetOpp: 0, threeBet: 0, cbetOpp: 0, cbet: 0, aggr: 0, calls: 0, shown: []});

const FUZZY_MIN = 4; // a shorter popup name needs an exact match: two near-identical short names are common
/** Name as compared: case, spaces and punctuation dropped, and the look-alikes O/0 and l/1/I folded (OCR confuses them). Letters of any script are kept. */
const nameKey = (t) => String(t || '').toLowerCase().replace(/[^\p{L}\p{N}_]/gu, '').replace(/o/g, '0').replace(/[li]/g, '1');
/** True when the text holds at least two letters (any script): a name, not OCR noise or a lone mark. */
const plausibleName = (t) => /\p{L}.*\p{L}/su.test(String(t || ''));
/** True when `a` and `b` differ by at most `max` single-character edits. */
function editWithin(a, b, max) {
  let row = Array.from({length: b.length + 1}, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const next = [i];
    for (let j = 1; j <= b.length; j++) next[j] = Math.min(row[j] + 1, next[j - 1] + 1, row[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    row = next;
  }
  return row[b.length] <= max;
}
const SEAT_FRESH_MS = 10 * 60 * 1000;

class OpponentProfiler {
  /** `store`: {load(): data|null, save(data), clear()} (optional). `now` is injectable so tests control expiry. */
  constructor({ttlHours = 4, minHands = 20, store = null, now = Date.now} = {}) {
    this.ttlMs = ttlHours * 3600 * 1000;
    this.minHands = minHands;
    this.store = store;
    this.now = now;
    this.seats = [];
    this.parked = [];        // [{seat, until}]: players replaced by another name a moment ago
    this.nextId = 1;         // never reused, so nothing keyed by a seat id can meet a different player
    this.images = new Map(); // seat id -> the name picture last read there (memory only, never saved)
    this.cur = null;
    this.startedAt = now();
    const saved = store && store.load();
    if (saved && Array.isArray(saved.seats)) this.seats = saved.seats.map((s) => ({...emptySeat(s.id, s.x, s.y, 0), ...s}));
    this.nextId = this.seats.reduce((m, s) => Math.max(m, +s.id.slice(1)), 0) + 1;
    this.expire();
  }

  // --- seats ---------------------------------------------------------------

  /** The remembered seat at this place, made when new. */
  seatAt(x, y) {
    let seat = this.seats.find((s) => Math.hypot(s.x - x, s.y - y) <= SAME_SEAT);
    if (!seat) this.seats.push(seat = emptySeat(`s${this.nextId++}`, x, y, this.now()));
    return seat;
  }

  /**
   * The seat to count this player under. A name reading ({sig, image}) ties the seat to that player; when the name there
   * changes (SWAP_FRAMES frames in a row) somebody else has sat down, so the place starts a new profile. No name read
   * (unreadable, covered): the place alone decides, as before.
   */
  identify(seat, name) {
    if (!name) return seat;
    if (!seat.sig) { seat.sig = name.sig; this.images.set(seat.id, name.image); return seat; }
    if (sameName(seat.sig, name.sig)) { seat.swap = null; if (!this.images.has(seat.id)) this.images.set(seat.id, name.image); return seat; }
    seat.swap = seat.swap && sameName(seat.swap.sig, name.sig) ? {...seat.swap, n: seat.swap.n + 1} : {sig: name.sig, n: 1};
    if (seat.swap.n < SWAP_FRAMES) return seat;
    return this.replace(seat, name);
  }

  /** A new player at the seat's place: fresh counts, the old player's hand in progress dropped. */
  replace(old, name) {
    const now = this.now();
    this.parked = this.parked.filter((p) => p.until > now);
    const back = this.parked.find((p) => sameName(p.seat.sig, name.sig) && Math.hypot(p.seat.x - old.x, p.seat.y - old.y) <= SAME_SEAT);
    if (back) return this.restore(old, back); // the old name is back: whatever covered it was not a new player
    this.parked.push({seat: old, until: now + PARK_MS});
    const fresh = emptySeat(`s${this.nextId++}`, old.x, old.y, now);
    fresh.sig = name.sig;
    this.seats = this.seats.map((s) => (s === old ? fresh : s));
    this.images.set(fresh.id, name.image);
    if (this.cur) this.cur.seats.delete(old.id);
    this.save();
    return fresh;
  }

  /** Puts a parked player back in the seat of `current` (the stand-in is dropped with what it counted). */
  restore(current, {seat}) {
    this.parked = this.parked.filter((p) => p.seat !== seat);
    seat.lastSeen = this.now(); delete seat.missingSince; seat.swap = null;
    this.seats = this.seats.map((s) => (s === current ? seat : s));
    this.images.delete(current.id);
    if (this.cur) this.cur.seats.delete(current.id);
    this.save();
    return seat;
  }

  /** The letters OCR read for the player with this name picture (ignored when that player has gone). */
  setText(id, sig, text) {
    const seat = this.seats.find((s) => s.id === id);
    if (!seat || !text || !sameName(seat.sig, sig)) return false;
    seat.text = String(text).trim().slice(0, 24) || null;
    this.save();
    return true;
  }

  find(x, y) { return this.seats.find((s) => Math.hypot(s.x - x, s.y - y) <= SAME_SEAT) || null; }

  /** Drops seats nobody was seen at for longer than the time limit. */
  expire() {
    const limit = this.now() - this.ttlMs;
    const before = this.seats.length;
    this.seats = this.seats.filter((s) => s.lastSeen >= limit);
    const dropped = before - this.seats.length;
    if (dropped && this.store) { if (this.seats.length) this.store.save(this.toJSON()); else this.store.clear(); }
    return dropped;
  }

  /** Typed-in VPIP/PFR percent for the seat (null clears one, a missing key leaves it); advice and the overlay use it over the counted figure. */
  setOverride(x, y, patch) {
    const ok = (v) => v === undefined || v === null || (Number.isFinite(v) && v >= 0 && v <= 100);
    if (!ok(patch.vpip) || !ok(patch.pfr)) throw new Error('VPIP and PFR must be 0 to 100');
    const seat = this.seatAt(x, y);
    const next = {vpip: null, pfr: null, ...seat.override};
    for (const key of ['vpip', 'pfr']) if (patch[key] !== undefined) next[key] = patch[key];
    seat.override = next.vpip === null && next.pfr === null ? null : next;
    this.save();
  }

  /** Lifetime figures the app's profile sheet shows for the player called `name`. True when exactly one recently seen seat has that name (exact, else one OCR slip away: see sameNameKey); otherwise the reason it did not match, and nothing is stored. */
  setPopup(name, figures) {
    const want = nameKey(name);
    const fresh = this.now() - SEAT_FRESH_MS; // seats left over from an earlier table do not count
    const live = this.seats.filter((s) => s.lastSeen >= fresh);
    const keys = (s) => [s.nickname, s.text].map(nameKey).filter(Boolean);
    let hits = live.filter((s) => keys(s).includes(want));
    if (!hits.length && want.length >= FUZZY_MIN) hits = live.filter((s) => keys(s).some((k) => k.length >= FUZZY_MIN && editWithin(k, want, want.length >= 8 ? 2 : 1)));
    if (hits.length !== 1) return want.length < 3 ? 'name too short' : hits.length ? 'ambiguous' : 'name not seen at a seat';
    hits[0].popup = {...figures, at: this.now()};
    this.save();
    return true;
  }

  /** Recently seen seats and how many of them have a name read as letters (the diagnostic's proof that names are being read at all). */
  nameCount() {
    const fresh = this.now() - SEAT_FRESH_MS;
    const live = this.seats.filter((s) => s.lastSeen >= fresh);
    return {seen: live.length, named: live.filter((s) => plausibleName(s.text)).length};
  }

  setNickname(x, y, name) {
    const seat = this.seatAt(x, y);
    seat.nickname = name ? String(name).trim().slice(0, 24) || null : null;
    this.save();
  }

  // --- per-hand counting ---------------------------------------------------

  startHand(hand) {
    this.cur = {hand, seats: new Map(), preRaiser: null, raised: false, flopRaised: false};
  }

  rec(id) {
    if (!this.cur.seats.has(id)) this.cur.seats.set(id, {dealt: false, folded: false, vpip: false, pfr: false, facedRaise: false, threeBet: false,
      cbetOpp: false, cbet: false, aggrStreets: new Set(), callStreets: new Set(), shown: null, pending: null, pos: null, street: null});
    return this.cur.seats.get(id);
  }

  /**
   * One frame. `hand`: the tracker's hand counter. `seats` and `actions` are the tracker's (same order; the hero's action
   * is null). `boardCount`: board cards read. Only actions the tracker read (certainty 'read') are counted.
   */
  observe({hand, seats, actions, boardCount}) {
    if (!this.cur || this.cur.hand !== hand) { this.commit(); this.startHand(hand); }
    const street = streetOf(boardCount);
    const cur = this.cur;
    const hero = seats.find((s) => s.hero);
    const heroOpened = Boolean(hero && street === 'pre' && (hero.bet || 0) > Math.max(1, ...seats.filter((x) => !x.hero).map((x) => x.bet || 0))); // the hero's chips are the largest bet: nobody raised before
    const entries = [];
    seats.forEach((s, i) => {
      if (s.hero || s.x === undefined) return;
      const seat = this.identify(this.seatAt(s.x, s.y), s.name);
      seat.lastSeen = this.now();
      entries.push({s, seat, rec: this.rec(seat.id), a: actions[i]});
    });
    if (street === 'pre' && seats.size) for (const e of entries) e.rec.pos = e.rec.pos || positionOf(seats, e.s); // preflop only: the button and the ring are read then
    const blinds = street === 'pre' ? Seats.blindSeats(seats, seats.size) : [];
    for (const {s, rec, a} of entries) { // the tracker reads 1 BB preflop as a blind; from a seat that posted none it is a limp
      if (blinds.length && !cur.raised && a && a.action === 'in' && a.certainty === 'read' && Math.abs((s.bet || 0) - 1) < 0.01 && !blinds.includes(s)) rec.vpip = true;
    }
    for (const {s, rec, a} of entries) {
      if (s.hasCards || (a && ['call', 'raise', 'allin'].includes(a.action))) rec.dealt = true;
      if (a && a.action === 'fold') rec.folded = true;
    }
    if (heroOpened && !cur.raised) { markFacedRaise(entries, null); cur.raised = true; } // the hero's raise: every opponent in faces it
    else if (street === 'pre' && cur.raised && hero && (hero.bet || 0) > Math.max(1, ...seats.filter((x) => !x.hero).map((x) => x.bet || 0))) cur.preRaiser = null; // the hero re-raised: the opener is no longer the aggressor
    if (street === 'flop' && cur.preRaiser) { // the last preflop raiser sees a flop: a c-bet chance (before this frame's actions, so a bet seen at once still counts)
      const e = entries.find((x) => x.seat.id === cur.preRaiser);
      if (e && !e.rec.folded) e.rec.cbetOpp = true;
    }
    for (const {seat, rec, a} of entries) {
      if (!a || a.certainty !== 'read') continue;
      const put = ['call', 'raise', 'allin'].includes(a.action) && (a.amount || 0) > 0;
      if (street === 'pre') this.countPreflop(seat, rec, a, put, entries);
      else this.countPostflop(seat, rec, a, put, street);
    }
    this.dropLeft(entries);
  }

  /** A place with nobody read there for LEFT_AFTER_MS is a player who left: the next one to sit there starts from nothing. */
  dropLeft(entries) {
    if (!entries.length) return; // nothing read this frame: the table is not on screen, not a seat that emptied
    const now = this.now();
    const here = new Set(entries.filter((e) => !e.s.lost).map((e) => e.seat.id)); // a seat the tracker only remembers (its plate is gone) is not read
    for (const seat of this.seats) {
      if (here.has(seat.id)) { delete seat.missingSince; continue; }
      seat.missingSince = seat.missingSince || now;
    }
    const before = this.seats.length;
    this.seats = this.seats.filter((s) => !s.missingSince || now - s.missingSince < LEFT_AFTER_MS);
    if (this.seats.length !== before) this.save();
  }

  countPreflop(seat, rec, a, put, entries) {
    const cur = this.cur;
    if (put) rec.vpip = true;
    if (!(a.action === 'raise' || (a.action === 'allin' && put))) return;
    if (!cur.raised) { rec.pfr = true; markFacedRaise(entries, seat.id); } // the opening raise
    else if (cur.preRaiser !== seat.id) rec.threeBet = rec.pfr = true;     // a raise over somebody else's (the hero's counts)
    cur.raised = true;
    cur.preRaiser = seat.id;
  }

  countPostflop(seat, rec, a, put, street) {
    if (rec.aggrStreets.has(street)) return;
    if (a.action === 'raise' || a.action === 'allin') {
      rec.aggrStreets.add(street);
      if (street === 'flop' && rec.cbetOpp && !this.cur.flopRaised) rec.cbet = true;
      this.cur.flopRaised = this.cur.flopRaised || street === 'flop';
    } else if (a.action === 'call' && put) rec.callStreets.add(street); // a bettor that was raised later shows as a caller: not counted twice
  }

  /**
   * An opponent's revealed hole cards (`'AsKd'`): kept only after the same reading comes twice in a row, so one
   * misread never becomes a "showdown". `boardCount` says on which street they were shown.
   */
  reveal(x, y, cards, boardCount) {
    if (!this.cur) return false;
    const rec = this.rec(this.seatAt(x, y).id);
    if (rec.shown) return false;
    if (rec.pending !== cards) { rec.pending = cards; return false; }
    rec.shown = cards;
    if (boardCount !== undefined) rec.street = streetOf(boardCount);
    return true;
  }

  shownAlready(x, y) {
    const seat = this.find(x, y);
    return Boolean(seat && this.cur && this.cur.seats.has(seat.id) && this.cur.seats.get(seat.id).shown);
  }

  /** Closes the hand in progress: its counts go into the seats' totals. */
  commit() {
    const cur = this.cur;
    this.cur = null;
    if (!cur) return;
    let changed = false;
    for (const [id, r] of cur.seats) {
      if (!r.dealt) continue;
      const seat = this.seats.find((s) => s.id === id);
      if (!seat) continue;
      seat.hands++; changed = true;
      seat.vpip += r.vpip ? 1 : 0;
      seat.pfr += r.pfr ? 1 : 0;
      seat.threeBetOpp += r.facedRaise ? 1 : 0;
      seat.threeBet += r.threeBet ? 1 : 0;
      seat.cbetOpp += r.cbetOpp ? 1 : 0;
      seat.cbet += r.cbet ? 1 : 0;
      seat.aggr += r.aggrStreets.size;
      seat.calls += r.callStreets.size;
      if (r.shown) seat.shown = [...seat.shown, showdownEntry(r)].slice(-MAX_SHOWN);
    }
    if (changed) this.save();
  }

  // --- reading the numbers -------------------------------------------------

  /** Percent stats for one remembered seat; `reliable` once it has `minHands` hands. */
  stats(seat) {
    // the sheet's lifetime figures lapse with the seat memory, and never outrank a local count that has outgrown them
    const pop = seat.popup && this.now() - seat.popup.at < this.ttlMs && seat.hands <= seat.popup.hands ? seat.popup : null;
    const sure = Boolean(pop) && pop.hands >= this.minHands; // a 3-hand popup is shown, but as thin as a local sample: not reliable
    const pct = (n, d) => (d ? Math.round((100 * n) / d) : null);
    return {
      id: seat.id, nickname: seat.nickname, name: seat.nickname || seat.text || null, text: seat.text, named: Boolean(seat.sig), hands: seat.hands, reliable: seat.hands >= this.minHands || Boolean(seat.override) || sure, app: Boolean(pop),
      vpip: seat.override?.vpip ?? pop?.vpip ?? pct(seat.vpip, seat.hands), pfr: seat.override?.pfr ?? pop?.pfr ?? pct(seat.pfr, seat.hands), edited: Boolean(seat.override), threeBet: pct(seat.threeBet, seat.threeBetOpp),
      cbet: pct(seat.cbet, seat.cbetOpp), af: seat.calls ? +(seat.aggr / seat.calls).toFixed(1) : seat.aggr ? null : 0,
      manual: seat.override, pendingName: Boolean(seat.swap),
      raw: {vpip: seat.vpip, pfr: seat.pfr, threeBet: seat.threeBet, threeBetOpp: seat.threeBetOpp, aggr: seat.aggr, calls: seat.calls},
      shown: seat.shown.length, showdown: showdownSummary(seat.shown),
      lastSeen: seat.lastSeen, firstSeen: seat.firstSeen,
      counts: {hands: seat.hands, vpip: seat.vpip, pfr: seat.pfr, threeBet: seat.threeBet, threeBetOpp: seat.threeBetOpp, cbet: seat.cbet, cbetOpp: seat.cbetOpp, aggr: seat.aggr, calls: seat.calls},
    };
  }

  /** Stats of whoever sits at each place in `places` (`[{x, y}]`), null for a seat never counted. */
  statsAt(places) {
    this.expire();
    return places.map((p) => { const seat = p && p.x !== undefined ? this.find(p.x, p.y) : null; return seat ? this.stats(seat) : null; });
  }

  // --- forgetting ----------------------------------------------------------

  /** Forgets every opponent now (and the saved file). */
  wipe() {
    this.seats = [];
    this.images.clear();
    this.parked = [];
    this.cur = null;
    if (this.store) this.store.clear();
  }

  toJSON() {
    return {version: 1, savedAt: this.now(), seats: this.seats.map(({swap, ...s}) => s)};
  }

  save() {
    if (this.store) this.store.save(this.toJSON());
  }
}

/** Marks every dealt, not-folded opponent except `except` as having faced a preflop raise. */
function markFacedRaise(entries, except) {
  for (const e of entries) if (e.seat.id !== except && e.rec.dealt && !e.rec.folded) e.rec.facedRaise = true;
}

/** Where the preflop action put this hand: raised over a raise, opened, entered by calling (limps are not read, so they count here), or saw a free flop. */
const lineOf = (r) => (r.threeBet ? '3bet' : r.pfr ? 'open' : r.vpip ? 'call' : 'free');

/** The position name (`'BTN'`, `'CO'` ...) of opponent seat `s` from the dealer button, or null while the button is not read. */
function positionOf(seats, s) {
  const idx = Seats.heroPositionIndex(seats.map((x) => ({...x, hero: x === s})), seats.size);
  return idx === null ? null : C.positionNames(seats.length)[idx] || null;
}

/** One shown hand with what matters for reading a range: preflop line, position, street shown. */
function showdownEntry(r) {
  const cls = C.classOf([C.parseCard(r.shown.slice(0, 2)), C.parseCard(r.shown.slice(2, 4))]);
  return {cards: r.shown, hand: cls.label, pct: cls.pct, voluntary: Boolean(r.vpip), line: lineOf(r), pos: r.pos, street: r.street};
}

/**
 * Shown hands as a summary: how many, the average preflop strength percentile (0 = best; lower = tighter), the same for
 * hands the player chose to play (`vol`: the free big-blind hands say nothing about a range), and the latest ones with their context.
 */
function showdownSummary(shown) {
  const avg = (xs) => Math.round(xs.reduce((a, b) => a + b, 0) / xs.length);
  const pcts = shown.map((s) => s.pct).filter((p) => Number.isFinite(p));
  const vol = shown.filter((s) => s.voluntary).map((s) => s.pct).filter((p) => Number.isFinite(p));
  return pcts.length ? {n: pcts.length, avgPct: avg(pcts), volN: vol.length, volAvgPct: vol.length ? avg(vol) : null,
    hands: shown.slice(-5).map((s) => s.hand || s.cards), recent: shown.slice(-8).map(({hand, cards, line, pos, street}) => ({hand: hand || cards, line, pos, street}))} : null;
}

module.exports = {OpponentProfiler, plausibleName, SAME_SEAT, streetOf};
