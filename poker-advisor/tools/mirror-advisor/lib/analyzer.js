// Scans frames and keeps the advice steady: a reading must repeat on two frames in a row before it is
// advised on (cards flip and chips slide for a moment), and an unchanged reading is not advised twice.
const {scan} = require('../../../src/scanner.js');
const amountsReader = require('../../../src/amounts.js');
const seatsReader = require('../../../src/seats.js');
const {ActionTracker} = require('../../../src/actions.js');
const hudReader = require('../../../src/hud.js');
const {buildSpot, buildFoldedSpot, foldedEquity, advise, summarize, POSITIONS, PROFILES} = require('./advice.js');
const {diagnose} = require('./diagnose.js');
const {isBlank} = require('./frame.js');
const {readReveal} = require('./showdown.js');
const {profileForSpot} = require('./villain.js');

const WAITING = {status: 'waiting', message: 'Looking for the table…'};
const MIN_WIDTH = 850; // below this the scanner stops reading hole cards (SCANNER.md probes)
const CHOICES = {position: POSITIONS, profile: PROFILES};

/** Known setting values, normalised (`loose` / `Loose`, `btn`); throws on anything else so bad input never gets stored. */
function checkSetting(key, value) {
  const found = CHOICES[key].find((c) => c.toLowerCase() === String(value).toLowerCase());
  if (!found) throw new Error(`${key} must be one of ${CHOICES[key].join(', ')} (got "${value}")`);
  return found;
}

/** Chips-mode amounts in big blinds: every figure divided by the chips in one big blind (`chips` flag dropped, so advice runs). */
function toBigBlinds({chips, ...amounts}, bb) {
  const conv = (a) => (a ? {value: +(a.value / bb).toFixed(2), unit: 'BB'} : a);
  return {...amounts, pot: conv(amounts.pot), toCall: conv(amounts.toCall), hero: conv(amounts.hero), others: amounts.others.map(conv)};
}

/** Seats and chip labels read in chips, converted in place to big blinds (the tracker keeps the labels and seats the same objects). */
function scaleSeats(seats, bb) {
  for (const s of seats) { s.stack = +(s.stack / bb).toFixed(2); s.unit = 'BB'; if (s.bet !== null && s.bet !== undefined) s.bet = +(s.bet / bb).toFixed(2); }
  for (const l of seats.labels || []) l.value = +(l.value / bb).toFixed(2);
}

/** The hero's two hole cards as a key, or null while they are not fully read (so a misread never looks like a new hand). */
const handKey = (hole) => (hole.length === 2 && hole.every((c) => c.rank && c.suit) ? hole.map((c) => c.rank + c.suit).join('') : null);

class Analyzer {
  /** `settings`: {position, profile, players, iterations}; position and profile can change live via `configure`. */
  constructor(settings = {}, {profiler = null} = {}) {
    this.profiler = profiler; // an OpponentProfiler, or null for no opponent tracking
    this.settings = {iterations: 5000, position: 'BTN', profile: 'normal', ...settings};
    for (const key of Object.keys(CHOICES)) this.settings[key] = checkSetting(key, this.settings[key]);
    this.state = WAITING;
    this.read = null;
    this.candidate = null;
    this.stableKey = null;
    this.held = null; // the hero's last fully read hand {hole, key, boardCount}: kept to show a folded hand
    this.tracker = new ActionTracker();
    this.overrides = []; // [{x, y, action, amount}]: seats the person set by hand, found again by place (this hand only)
  }

  /**
   * False while a new reading waits for its confirming second look. The caller must keep feeding frames (even an
   * unchanged one) until it is true, or the screen's final state is never advised once it stops moving.
   */
  get settled() { return this.candidate === this.stableKey; }

  /** Reads one frame; returns the new summary when the advice changed, else null. */
  analyze(img) {
    if (isBlank(img)) return this.pause('The mirror picture is black: unlock the phone, or restart the recording (QuickTime: stop and start the Movie Recording).');
    if (img.width < MIN_WIDTH) return this.pause(`Window too small (${img.width}px wide): enlarge the mirror window to at least ${MIN_WIDTH}px (about half the screen height on a Retina Mac).`);
    const raw = scan(img);
    let amounts = amountsReader.read(img, raw);
    const chipTable = Boolean(amounts.chips);
    const bb = this.settings.bb;
    if (chipTable && bb) amounts = toBigBlinds(amountsReader.read(img, raw, {chipStacks: true}), bb);
    const seen = seatsReader.readSeats(img, raw, {chips: chipTable && Boolean(bb)});
    if (chipTable && bb) scaleSeats(seen, bb);
    const badge = hudReader.mergeHole(raw.hole, hudReader.readHandBadge(img), raw.board.filter((c) => c.rank && c.suit));
    let cards = {...raw, hole: badge.hole};
    const boardCount = cards.board.filter((c) => c.rank || c.suit).length;
    const folded = this.holdFolded(cards, boardCount, amounts);
    if (folded) cards = {...cards, hole: this.held.hole};
    const bars = hudReader.readTimeBars(img, seen);
    const heroIndex = seen.findIndex((s) => s.hero);
    const heroTurn = heroIndex >= 0 ? bars[heroIndex] : hudReader.readHeroBarByCards(img, raw.hole);
    const before = this.tracker.hands;
    const {seats, actions} = this.tracker.observe({seats: seen, boardCount, handKey: folded ? null : handKey(cards.hole)});
    if (this.tracker.hands !== before) this.overrides = []; // a new hand: hand-set seats no longer apply
    if (this.profiler) this.track(img, seats, actions, cards);
    return this.advance({cards, amounts, seats, actions, heroTurn, folded, notes: badge.notes, size: {width: img.width, height: img.height}});
  }

  /**
   * Remembers the hero's hand while it is on screen. True when the hand is gone but its board is not: the hero
   * folded (an all-in keeps the cards on screen), so the held hand is shown until new cards are dealt. A board
   * that shrinks means the hand is over and nothing is held.
   */
  holdFolded(cards, boardCount, amounts) {
    const key = handKey(cards.hole);
    if (key) { this.held = {hole: cards.hole, key, boardCount, allIn: amounts.hero && amounts.hero.value === 0}; return false; }
    if (cards.hole.length > 0 || !this.held) return false; // a partly read or covered hand is not a fold
    if (boardCount < this.held.boardCount || this.held.allIn) { this.held = null; return false; }
    this.held.boardCount = boardCount;
    return true;
  }

  /** Feeds the opponent profiler this frame: what each seat did, and any hole cards turned face up. */
  track(img, seats, actions, cards) {
    const profiler = this.profiler;
    const boardCount = cards.board.filter((c) => c.rank || c.suit).length;
    profiler.observe({hand: this.tracker.hands, seats, actions, boardCount});
    const showdown = boardCount >= 5 || actions.some((a) => a && a.action === 'allin'); // hands are shown after the river or an all-in: no reading before
    if (!showdown) return;
    const taken = [...cards.hole, ...cards.board].filter((c) => c.rank && c.suit).map((c) => c.rank + c.suit);
    for (const s of seats) {
      if (s.hero || s.hasCards || !s.plate || profiler.shownAlready(s.x, s.y)) continue; // face-down cards or none: nothing to read
      const shown = readReveal(img, s, taken);
      if (shown) profiler.reveal(s.x, s.y, shown);
    }
  }

  /** Debounces one reading of the table (cards, amounts, seats): advises once it has been seen twice in a row. */
  advance(read) {
    this.read = read;
    const spot = this.spotFor(read);
    const key = JSON.stringify([spot.status, spot.shown, spot.reason, spot.inp, spot.assumptions, spot.opponents, Boolean(spot.heroTurn)]); // all of it: any change in the spot (a raise arriving) is re-advised
    if (key !== this.candidate) { this.candidate = key; return null; } // wait for a second matching frame
    if (key === this.stableKey) return null;
    this.stableKey = key;
    return this.publish(spot);
  }

  spotFor({cards, amounts, seats, actions, heroTurn, notes, size, folded}) {
    const acts = actions && this.applyOverrides(seats, actions);
    const {profile, notes: readNotes} = this.opponentRead(seats, acts);
    if (folded) return buildFoldedSpot(cards, amounts, seats, {...this.settings, profile, profileNotes: readNotes}, acts, size);
    return buildSpot(cards, amounts, seats, {...this.settings, profile, profileNotes: readNotes, heroTurn, notes, handSet: this.overrides.length > 0}, acts, size);
  }

  /** The profile to advise against: a read of the opponents still in the hand when they have enough hands counted, else the setting. */
  opponentRead(seats, actions) {
    if (!this.profiler || !actions) return {profile: this.settings.profile, notes: []};
    const stats = this.profiler.statsAt(seats.filter((s) => !s.hero));
    const villains = seats.filter((s) => !s.hero).map((s, n) => ({n: n + 1, s, stats: stats[n]}));
    const live = villains.filter(({s}) => { const a = actions[seats.indexOf(s)]; return a && a.action !== 'fold'; });
    return profileForSpot(live.map((v) => ({stats: v.stats, label: this.profiler.find(v.s.x, v.s.y)?.nickname || `Player ${v.n}`})), this.settings.profile);
  }

  /** What the overlay shows about each opponent (left to right, like "Player n"): counted habits, or null for a new seat. */
  profilingView() {
    if (!this.profiler || !this.read) return [];
    return this.profiler.statsAt(this.read.seats.filter((s) => !s.hero)).map((st, i) => st && {
      n: i + 1, nickname: st.nickname, hands: st.hands, reliable: st.reliable, vpip: st.vpip, pfr: st.pfr, threeBet: st.threeBet,
      cbet: st.cbet, af: st.af, showdown: st.showdown,
    });
  }

  /** Names opponent `n` (a nickname shown instead of "Player n"; the screen's names are not read). */
  setNickname(n, name) {
    const seat = this.profiler && this.read && this.read.seats.filter((s) => !s.hero)[n - 1];
    if (!seat) throw new Error(`no opponent ${n} to name`);
    this.profiler.setNickname(seat.x, seat.y, name);
    return this.read ? this.publish(this.spotFor(this.read)) : this.state;
  }

  /** Forgets everything counted about the opponents, now. */
  wipeProfiles() {
    if (!this.profiler) throw new Error('opponent tracking is off');
    this.profiler.wipe();
    return this.read ? this.publish(this.spotFor(this.read)) : this.state;
  }

  /** The tracker's actions with the person's hand-set seats on top (opponent n = n-th non-hero seat). */
  applyOverrides(seats, actions) {
    return actions.map((a, i) => {
      const s = seats[i];
      const set = !s.hero && this.overrides.find((o) => Math.hypot(o.x - s.x, o.y - s.y) <= 0.06);
      return set ? {action: set.action, amount: set.amount, certainty: 'read'} : a;
    });
  }

  /** The person says what opponent `n` did (`in`, `fold` or `allin`); re-advises. Throws on anything else. */
  setOpponent(n, action) {
    if (!['in', 'fold', 'allin'].includes(action)) throw new Error(`action must be in, fold or allin (got "${action}")`);
    if (!Number.isInteger(n) || n < 1) throw new Error('opponent must be a number from 1');
    const last = this.read && this.read.seats.filter((s) => !s.hero)[n - 1];
    if (!last) throw new Error(`no opponent ${n} on the table`);
    const rest = this.overrides.filter((o) => Math.hypot(o.x - last.x, o.y - last.y) > 0.06);
    this.overrides = [...rest, {x: last.x, y: last.y, action, amount: action === 'allin' ? last.stackBefore || last.stack + (last.bet || 0) || 0 : 0}];
    return this.read ? this.publish(this.spotFor(this.read)) : this.state;
  }

  /**
   * Nothing current can be read (no window, capture failed, window too small): drop the last advice and show
   * `message` instead, and forget the reading so the same hand is advised again once frames return.
   * Returns the new state, or null when it is already showing that message.
   */
  pause(message) {
    this.read = this.candidate = this.stableKey = this.held = null;
    this.tracker.reset(); this.overrides = [];
    if (this.state.status === 'waiting' && this.state.message === message) return null;
    return (this.state = {status: 'waiting', message, shown: null, problems: [], at: Date.now()});
  }

  publish(spot) {
    const advice = spot.status === 'ready' ? advise(spot, this.settings) : spot.status === 'folded' && spot.inp ? foldedEquity(spot.inp, this.settings) : null;
    this.state = {...summarize(spot, advice), profiling: this.profilingView(), problems: this.read ? diagnose(this.read) : [], at: Date.now()};
    return this.state;
  }

  /** Applies new position/profile/bb to the last reading and re-advises. Throws, changing nothing, on an unknown value. */
  configure(patch) {
    const next = {...this.settings};
    if ('bb' in patch) {
      const bb = patch.bb === '' || patch.bb === null ? null : Number(patch.bb);
      if (bb !== null && !(Number.isFinite(bb) && bb > 0)) throw new Error(`bb must be a positive number of chips (got "${patch.bb}")`);
      next.bb = bb;
    }
    for (const key of Object.keys(CHOICES)) if (key in patch) next[key] = checkSetting(key, patch[key]);
    const unitChanged = next.bb !== this.settings.bb;
    this.settings = next;
    if (unitChanged) { this.read = this.candidate = this.stableKey = this.held = null; this.tracker.reset(); this.overrides = []; return this.state; } // the old reading is in other units: the next frame is read afresh
    return this.read ? this.publish(this.spotFor(this.read)) : this.state;
  }
}

module.exports = {Analyzer, checkSetting, MIN_WIDTH};
