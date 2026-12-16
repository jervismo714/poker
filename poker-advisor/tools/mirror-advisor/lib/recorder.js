// Session log for review after play: one short JSON line per hand, written when the hand ends. It only watches what
// the analyzer already read and advised; it never changes a reading or the advice, and no picture is kept.
//
// Each frame adds votes: a board card that was read on any frame of the hand counts, so a flop the live advice missed
// (two matching frames in a row never came) can still be filled from the frames where it did read. A slot that never
// read stays empty and the review marks the hand incomplete.
const crypto = require('crypto');
const fs = require('fs');
const os = require('os');
const path = require('path');
const {readReveal: defaultReveal} = require('./showdown.js');

const REVEAL_TRIES = 30; // showdown frames tried per seat and hand before giving up on its cards

const full = (c) => Boolean(c && c.rank && c.suit);
const name = (c) => c.rank + c.suit;
/** 0 preflop, 1 flop, 2 turn, 3 river, from the number of board cards seen (a half-read flop is still the flop). */
const streetOf = (boardCount) => (boardCount >= 5 ? 3 : boardCount === 4 ? 2 : boardCount >= 1 ? 1 : 0);
const vote = (tally, key) => { tally[key] = (tally[key] || 0) + 1; };
/** `{card, n, of}`: the most-read value, its count and how many frames read the slot at all (null when none did). */
function top(tally) {
  const entries = Object.entries(tally).sort((a, b) => b[1] - a[1]);
  if (!entries.length) return null;
  return {card: entries[0][0], n: entries[0][1], of: entries.reduce((a, e) => a + e[1], 0)};
}

const GHOST_FRAMES = 3, STABLE_FRAMES = 3, UNPAID_FRAMES = 6, SETTLE_FRAMES = 12;
const has = (v) => v !== null && v !== undefined;
const defaultDir = () => path.join(os.homedir(), 'poker-sessions');
const stamp = (d) => {
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}`;
};

const keyOf = s => s.hero ? 'hero' : `${Math.round(s.x * 25)},${Math.round(s.y * 25)}`;
const digest = value => crypto.createHash('sha256').update(value).digest('hex').slice(0, 16);

function playerKey(dir) {
  let salt;
  return ({text, sig}) => {
    if (!text?.trim() || !sig || !dir) return null;
    if (!salt) {
      fs.mkdirSync(dir, {recursive: true, mode: 0o700});
      const file = path.join(dir, '.salt');
      try { fs.writeFileSync(file, crypto.randomBytes(32), {flag: 'wx', mode: 0o600}); }
      catch (err) { if (err.code !== 'EEXIST') throw err; }
      salt = fs.readFileSync(file);
    }
    if (salt.length !== 32) return null;
    // OCR alone can collide. Require the same fingerprint as well.
    return crypto.createHmac('sha256', salt).update(text.normalize('NFC').trim() + '\0' + sig).digest('hex').slice(0, 16);
  };
}

function trackSeat(h, s, street, profiler, identify) {
  const k = keyOf(s);
  const p = h.places[k] ??= {
    k, x: +s.x?.toFixed(2), y: +s.y?.toFixed(2), first: h.frames,
    cards: {firstCards: !!s.hasCards, ever: false}, bets: [[], [], [], []],
    gone: null, allin: null, sid: null, named: false, pid: null,
  };
  if (s.dealer) h.buttons.add(k);
  if (!s.hero && s.name?.sig && !p.ambiguous) {
    const seat = profiler?.find?.(s.x, s.y);
    if (seat?.swap || (p.sid && seat?.id !== p.sid)) {
      Object.assign(p, {ambiguous: true, named: false, sid: null, pid: null});
    } else if (seat?.sig) {
      p.sid = seat.id;
      p.named = true;
      try { p.pid ??= identify(seat); } catch { /* session-only on salt failure */ }
    }
  }
  const changes = p.bets[street], before = changes.at(-1)?.[0] ?? 0;
  const bet = s.bet || 0;
  if (bet !== before) changes.push([bet, h.frames]);
  if (s.lost || s.stack === 0) p.allin ??= [street, h.frames];
  if (s.hero) return;
  if (s.hasCards) {
    p.cards.ever = true;
    p.gone = null;
  } else if (p.cards.ever && !p.allin && bet <= before) p.gone ??= [street, h.frames];
}

class HandRecorder {
  /** `write(line)` stores one finished hand; `readReveal(img, seat, taken)` reads an opponent's face-up cards. */
  constructor({write, dir, log = 'session', now = Date.now, readReveal = defaultReveal} = {}) {
    this.write = write;
    this.log = log;
    this.session = crypto.randomBytes(8).toString('hex');
    this.identify = playerKey(dir);
    this.now = now;
    this.readReveal = readReveal;
    this.hand = null;
    this.pending = null;
    this.interrupted = false;
    this.prev = null; // {id, hole} of the last hand flushed
  }

  /** Looks at what the analyzer holds after one frame. Never throws into the caller. */
  frame(analyzer, img) {
    try { this.observe(analyzer, img); } catch { /* the log must never stop the advice */ }
  }

  observe(analyzer, img) {
    const read = analyzer.read;
    const id = analyzer.tracker ? analyzer.tracker.hands : 0;
    if (this.hand && this.now() - this.hand.t1 > 300000) this.interrupt();
    if (!read) {
      // A blank during settlement invalidates the opening balance too. Keep
      // frames of the same tracker hand together if its ID hasn't changed.
      if (this.pending && this.hand?.id === id) this.commit();
      else this.interrupt();
      return;
    }
    if (this.hand && this.hand.id !== id) this.flush(true, true);
    if (!this.hand) {
      this.hand = fresh(id, this.now());
      this.hand.startUncertain = this.interrupted || !!this.pending;
      this.interrupted = false;
    }
    const h = this.hand;
    if (!read?.amounts || !read.cards) { this.settle(null); return; }
    h.t1 = this.now();
    h.frames++;
    const {cards, amounts, seats = [], actions = [], folded} = read;
    if (cards.hole.length === 2 && cards.hole.every(full)) vote(h.hole, cards.hole.map(name).join(''));
    // Board slots by place: every card the scanner found keeps its slot, read or not, so an unread flop card stays a gap.
    const board = cards.board.slice(0, 5);
    board.forEach((c, i) => { if (full(c)) vote(h.board[i], name(c)); });
    h.boardSeen = Math.max(h.boardSeen, board.length);
    const street = streetOf(board.length);
    h.street = Math.max(h.street, street);

    const unit = amounts.hero?.unit;
    const wrongUnit = this.pending && unit && unit !== this.pending.line.unit;
    if (unit && h.unit && unit !== h.unit && !this.pending) h.startUncertain = true;
    if (unit) h.unit = unit;
    const hero = seats.find((s) => s.hero);
    const setBB = Number(analyzer.settings?.bb);
    if (setBB > 0) h.bb = setBB;
    if (h.frames === 1) h.fromDeal = street === 0 && !!hero && seats.every(s =>
      (s.hero || s.hasCards) && !s.lost && ((s.bet || 0) <= 1 || s.bet === 2));
    for (const s of seats) trackSeat(h, s, street, analyzer.profiler, this.identify);
    if (folded && h.places.hero) h.places.hero.gone ??= [street, h.frames];
    const heroBet = (hero && hero.bet) || 0;
    const balance = wrongUnit ? null : stackAfter(read);
    if (balance !== null) {
      if (h.startStack === null && street === 0) { h.startStack = balance; h.startAdded = heroBet; }
      h.lastStack = amounts.hero.value;
      if (amounts.hero.value === 0 && h.allIn === null) h.allIn = street;
    }
    this.settle(h.street === 0 ? balance : null, heroBet);
    if (!wrongUnit && amounts.pot && amounts.pot.unit === unit && Number.isFinite(amounts.pot.value)) h.pot = Math.max(h.pot, amounts.pot.value);
    const others = seats.filter((s) => !s.hero && !s.lost);
    h.players = Math.max(h.players, others.length + (hero ? 1 : 0));
    const oppTop = Math.max(0, ...others.map((s) => s.bet || 0));
    const st = h.streets[street];
    st.observed = true;
    if (!wrongUnit) {
      st.bet = Math.max(st.bet, heroBet);
      if (heroBet > oppTop && heroBet > (street === 0 ? 1 : 0)) st.raised = true;
      if (oppTop > heroBet) st.faced = Math.max(st.faced, oppTop);
    }
    // The hero cannot have chips in front after folding: a "fold" read while the cards were merely unread is withdrawn.
    if (heroBet > 0 && h.folded !== null && street > h.folded) h.folded = null;
    if (folded && h.folded === null) h.folded = street;

    const state = analyzer.state || {};
    if (state.status === 'ready' && state.position && state.street === 'preflop') h.position = {name: state.position.name, fromButton: Boolean(state.position.fromButton)};
    if (state.status === 'ready' && state.heroTurn && !folded) {
      const best = (state.ev || []).find((r) => r.best);
      st.advice = {action: state.action, headline: state.headline, best: best ? best.label : null};
    }

    const showdown = board.length >= 5 || actions.some((a) => a && a.action === 'allin');
    if (showdown && img) this.reveals(h, img, seats, [...cards.hole, ...cards.board].filter(full).map(name));
  }

  /** Reads the face-up cards above each opponent who no longer shows card backs (a few tries per seat). */
  reveals(h, img, seats, taken) {
    const opps = seats.filter((s) => !s.hero);
    opps.forEach((s, i) => {
      if (s.lost || !s.plate) return; // not gated on hasCards: face-up cards also read as backs
      const key = keyOf(s);
      const place = h.places[key];
      if (!place.cards.ever || place.ambiguous) return; // unnamed seats count too: most hands never read a name
      const prior = h.shown.find(r => r.key === key);
      if (prior?.confirmed || prior?.conflict) return;
      const tries = (h.tries[key] || 0) + 1;
      if (tries > REVEAL_TRIES) return;
      h.tries[key] = tries;
      const cards = this.readReveal(img, s, taken);
      if (cards === false) h.tries[key]--; // no card faces yet (backs, folded): the try is not spent
      if (!cards) return;
      if (prior) {
        prior.confirmed = prior.cards === cards;
        prior.conflict = !prior.confirmed;
      } else h.shown.push({key, seat: i + 1, cards});
    });
  }

  /** A capture break can split one deal into two tracker IDs. Trust neither side. */
  interrupt() {
    if (!this.hand && !this.pending) return;
    this.interrupted = true;
    this.flush(false, true);
    this.commit();
  }

  /** Writes the hand in progress (if any cards were ever read) and starts over. */
  flush(complete = false, awaitStack = false) {
    const h = this.hand;
    this.hand = null;
    // shortcut: the same cards with no stack ever read is a ghost however long it lasted (seen: 15 frames, fromDeal); upgrade if short real hands matter.
    // A reset while the old cards are still on screen opens a hand with the same cards for a few frames: not a deal.
    // It is dropped and the previous hand keeps waiting for its settled stack.
    // A tracker reset with no hole cards (board cleared while the pot is awarded) is no deal either: it must not
    // commit the previous hand unsettled, or its win is lost while folds (minus chips put in) stay known.
    // Only a quiet one: no hero chips in front, stack still the pre-award one, a few frames. A real deal whose hole cards never read moves the stack or posts a blind.
    const quiet = (p) => !!p && !Object.keys(h.hole).length && h.frames <= SETTLE_FRAMES && !h.streets[0].bet &&
      (h.startStack === null || [p.last, p.line.lastStack].some(v => v !== null && Math.abs(v - h.startStack) < 0.01));
    const ghost = h && complete && (this.maybeGhost(h, true) || (this.prev && quiet(this.pending)));
    if (ghost) { if (this.pending) { this.pending.gap++; if (!this.maybeGhost(h, true)) { this.pending.run = 0; this.pending.last = null; } } if (this.prev) this.prev.id = h.id; return; }
    this.commit();
    if (!h || !Object.keys(h.hole).length) return;
    this.prev = {id: h.id, hole: top(h.hole).card, deal: complete};
    const confirmed = h.shown.filter(r => r.confirmed);
    const used = [top(h.hole).card, ...h.board.map(slot => top(slot)?.card), ...confirmed.map(r => r.cards)]
      .filter(Boolean).join('').match(/../g) || [];
    const unique = r => /^([2-9TJQKA][cdhs]){2}$/.test(r.cards) &&
      r.cards.match(/../g).every(c => used.indexOf(c) === used.lastIndexOf(c));
    const line = {
      uid: digest(`${this.log}:${h.id}:${h.t0}`), session: this.session, complete,
      fromDeal: h.fromDeal, dealer: h.buttons.size === 1 ? [...h.buttons][0] : null,
      hero: h.places.hero, opp: Object.values(h.places).filter(p => p.k !== 'hero'),
      v: 1, hand: h.id, t0: h.t0, t1: h.t1, frames: h.frames,
      hole: top(h.hole), board: h.board.slice(0, h.boardSeen).map(top), boardSeen: h.boardSeen,
      street: h.street, unit: h.unit, startStack: h.startStack, lastStack: h.lastStack, endStack: null, startAdded: h.startAdded ?? null, bb: h.bb ?? null, pot: h.pot || null, players: h.players,
      position: h.position, folded: h.folded, allIn: h.allIn,
      ...(h.startUncertain ? {startUncertain: true} : {}),
      streets: h.streets.map((s) => ({observed: !!s.observed, bet: s.bet, raised: s.raised, faced: s.faced, advice: s.advice})),
      shown: confirmed.filter(unique).map(({key, seat, cards}) =>
        ({seat, cards, k: key, pid: h.places[key].pid, confirmed: true})),
    };
    // A hand ended by a new deal (awaitStack) waits for the payout to settle (see settle); any other end has no stack after it.
    if (awaitStack) this.pending = {line, last: null, run: 0, frames: 0, gap: 0};
    else this.emit(line);
  }

  maybeGhost(h, final = false) {
    return !!this.prev?.deal && h.id === this.prev.id + 1 && top(h.hole)?.card === this.prev.hole &&
      ((h.frames <= GHOST_FRAMES && !h.fromDeal) || (final && h.startStack === null));
  }

  emit(line) {
    try { this.write(JSON.stringify(line)); this.logged = true; }
    catch { this.writeFailed = true; } // Report the gap, never stop capture.
  }

  commit() {
    const p = this.pending;
    this.pending = null;
    if (p) {
      if (p.line.endStack === null) p.line.endUncertain = true;
      this.emit(p.line);
    }
  }

  /** One settled balance closes the previous hand and opens the new one. */
  settle(v, heroBet) {
    const p = this.pending;
    if (!p) return;
    if (this.hand.id !== p.line.hand + 1 + p.gap) return this.commit();
    if (this.maybeGhost(this.hand)) return; // do not settle on a stack a ghost may have shown
    p.frames++;
    p.run = v === null ? 0 : v === p.last ? p.run + 1 : 1;
    p.last = v;
    const stale = this.now() - p.line.t1 > 300000;
    // A stack equal to the last one seen in the hand is also what a slow pot award looks like: a loss must hold longer than the animation.
    const unpaid = v !== null && !has(p.line.folded) && p.line.pot > 0 && Math.abs(v - p.line.lastStack) < 0.01;
    const need = unpaid ? UNPAID_FRAMES : STABLE_FRAMES;
    if (p.run >= need && !stale) {
      p.line.endStack = v;
      p.line.endChecked = true;
      if (this.hand.startStack !== v) {
        this.hand.startStack = v;
        this.hand.startAdded = heroBet;
      }
      this.hand.startUncertain = false;
    }
    if (p.run >= need || p.frames >= SETTLE_FRAMES || stale) this.commit();
  }
}

/** Hero's stack on a frame, chips in front included, or null when it was not read. */
function stackAfter({amounts, seats = []}) {
  const v = amounts?.hero?.value;
  const hero = seats.find(s => s.hero), bet = hero?.bet ?? 0;
  if (!hero || !amounts?.hero?.unit || !Number.isFinite(v) || v < 0 || !Number.isFinite(bet) || bet < 0) return null;
  return +(v + bet).toFixed(2);
}

function fresh(id, t) {
  return {
    places: {}, buttons: new Set(), id, t0: t, t1: t, frames: 0, hole: {}, board: [{}, {}, {}, {}, {}], boardSeen: 0, street: 0, unit: null,
    startStack: null, lastStack: null, pot: 0, players: 0, position: null, folded: null, allIn: null,
    streets: [0, 1, 2, 3].map(() => ({bet: 0, raised: false, faced: 0, advice: null})), shown: [], tries: {},
  };
}

/**
 * Hooks a recorder onto a live analyzer: after each analysed frame the recorder looks at the result. Returns
 * `{file, recorder}`. The file is created only when the first hand is written.
 */
function attachRecorder(analyzer, {dir = defaultDir(), now = Date.now} = {}) {
  const file = path.join(dir, `session-${stamp(new Date(now()))}.jsonl`);
  const recorder = new HandRecorder({now, dir, log: path.basename(file), write: (line) => {
    fs.mkdirSync(dir, {recursive: true});
    fs.appendFileSync(file, line + '\n', {mode: 0o600});
  }});
  // Capture failures and BB changes can reset the tracker outside analyze().
  for (const method of ['pause', 'configure']) {
    if (typeof analyzer[method] !== 'function') continue;
    const original = analyzer[method].bind(analyzer);
    analyzer[method] = (...args) => {
      const id = analyzer.tracker.hands;
      const out = original(...args);
      if (analyzer.tracker.hands !== id) recorder.frame(analyzer);
      return out;
    };
  }
  const analyze = analyzer.analyze.bind(analyzer);
  analyzer.analyze = (img) => {
    const out = analyze(img);
    recorder.frame(analyzer, img);
    return out;
  };
  // A file isn't expected until the first write. After that, missing or unreadable is an error.
  const review = () => ({text: recorder.logged ? fs.readFileSync(file, 'utf8') : '', session: recorder.session,
    pending: Boolean(recorder.pending), writeFailed: Boolean(recorder.writeFailed)});
  return {file, recorder, review};
}

module.exports = {HandRecorder, attachRecorder, defaultDir, streetOf};
