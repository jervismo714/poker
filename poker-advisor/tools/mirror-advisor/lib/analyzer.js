// Scans frames and keeps the advice steady: a reading must repeat on two frames in a row before it is
// advised on (cards flip and chips slide for a moment), and an unchanged reading is not advised twice.
const {scan} = require('../../../src/scanner.js');
const amountsReader = require('../../../src/amounts.js');
const seatsReader = require('../../../src/seats.js');
const {ActionTracker} = require('../../../src/actions.js');
const hudReader = require('../../../src/hud.js');
const vpipReader = require('../../../src/vpip.js');
const {rangeView} = require('./range-view.js');
const {buildSpot, buildFoldedSpot, foldedEquity, advise, summarize, POSITIONS, PROFILES} = require('./advice.js');
const {diagnose} = require('./diagnose.js');
const {warnings} = require('./warnings.js');
const {isBlank} = require('./frame.js');
const {readReveal} = require('./showdown.js');
const {readName} = require('./names.js');
const {encodePng} = require('./pngenc.js');
const {profileForSpot} = require('./villain.js');
const {sheetOpen, parsePopup, isProfile} = require('./popup.js');
const {plausibleName} = require('./profiler.js');
const {botView} = require('./bot-panel.js');

const WAITING = {status: 'waiting', message: 'Looking for the table…'};
const REVEAL_TRIES = 30; // face-up reads tried per seat and hand (a pair of card faces that never reads is not retried for ever)
const SHEET_TRIES = 3, SHEET_PARSE_TRIES = 40, NAME_TRIES = 4, NAME_RETRY_MS = 3000, SHEET_RETRY_MS = 1500, PENDING_MS = 60000; // profile-sheet OCR attempts per opening, spacing, and how long a read waits for its seat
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
  constructor(settings = {}, {profiler = null, ocr = null, ocrLines = null, onNames = null, bot = null} = {}) {
    this.ocrLines = ocrLines; // async (frame) -> [{text, x, y}] or null: reads the app's player-profile sheet
    this.sheetOcr = {busy: false, tries: 0, at: 0, confirmed: false, done: false}; // reading state of the profile sheet, reset when it closes
    this.revealTries = {hand: null, n: new Map()}; // showdown reads spent per seat in this hand
    this.pendingPopup = null; // {shown, until}: figures read from the sheet, waiting for their seat's name
    this.bot = bot;           // {blueprint, abstraction, ...} from lib/bot.js, or null: no trained-bot side panel
    this.profiler = profiler; // an OpponentProfiler, or null for no opponent tracking
    this.ocr = ocr;           // async (name picture) -> the name's letters or null; null = show the picture only
    this.onNames = onNames;   // called after OCR learned a name, so the overlay can be refreshed
    this.ocrAsked = new Map(); // seat id -> {n, at, busy}: name OCR is retried until letters come back, NAME_TRIES at most
    this.nameImages = new Map(); // seat id -> data URL of the name picture shown in the overlay
    this.settings = {iterations: 5000, position: 'BTN', profile: 'normal', ...settings};
    for (const key of Object.keys(CHOICES)) this.settings[key] = checkSetting(key, this.settings[key]);
    this.state = WAITING;
    this.read = null;
    this.candidate = null;
    this.stableKey = null;
    this.held = null; // the hero's last fully read hand {hole, key, boardCount}: kept to show a folded hand
    this.tracker = new ActionTracker();
    this.vpipLatch = new Map(); // seat place -> {value, cand, n}: see latchVpip, cleared at each new hand
    this.overrides = []; // [{x, y, action, amount}]: seats the person set by hand, found again by place (this hand only)
    this.cardEdits = {hole: [], board: []}; // cards the person picked by hand over what was read ({rank, suit}), this hand only
  }

  /**
   * False while a new reading waits for its confirming second look. The caller must keep feeding frames (even an
   * unchanged one) until it is true, or the screen's final state is never advised once it stops moving.
   */
  get settled() { return this.candidate === this.stableKey; }

  /**
   * A seat's VPIP badge, steadied: a value is taken after two identical reads in a row and then held for the rest of the
   * hand (the badge only changes between hands), so one odd frame never flips an opponent's class. Null until then.
   */
  latchVpip(seat, read) {
    const key = `${Math.round(seat.x * 25)},${Math.round(seat.y * 25)}`;
    const st = this.vpipLatch.get(key) || {value: null, cand: null, n: 0};
    this.vpipLatch.set(key, st);
    if (st.value !== null) return st.value;
    st.n = read !== null && read === st.cand ? st.n + 1 : 1;
    st.cand = read;
    if (read !== null && st.n >= 2) st.value = read;
    return st.value;
  }

  /**
   * True while the app's player-profile sheet covers the table. The colour gate alone is not enough (any grey dialog
   * passes): OCR must find the sheet's title before the table scan is suspended. One OCR at a time, a few tries per
   * opening, and the read figures are matched to a seat for as long as the match is pending.
   */
  watchSheet(img) {
    const open = sheetOpen(img);
    if (!open) { this.sheetOcr = {busy: false, tries: 0, at: 0, confirmed: false, done: false}; return false; }
    const st = this.sheetOcr;
    const cap = st.confirmed ? SHEET_PARSE_TRIES : SHEET_TRIES; // a confirmed title with unreadable figures is retried for the whole opening
    if (!st.done && !st.busy && st.tries < cap && Date.now() - st.at >= SHEET_RETRY_MS) {
      st.busy = true; st.tries++; st.at = Date.now();
      Promise.resolve(this.ocrLines(img)).then((lines) => {
        if (lines && isProfile(lines)) st.confirmed = true; // stays true until the sheet closes: one failed read must not let the scan read the covered table
        else if (!st.confirmed) return this.diag(lines ? 'no title' : 'OCR failed');
        else return undefined;
        if (lines.some((l) => /總金額/.test(l.text))) { st.done = true; return this.diag('own sheet skipped'); }
        const shown = parsePopup(lines);
        if (!shown) return this.diag('parse failed');
        st.done = true;
        this.pendingPopup = {shown, until: Date.now() + PENDING_MS};
        this.diag('read', shown);
      }).catch(() => this.diag('OCR failed')).finally(() => { st.busy = false; });
    }
    return st.confirmed;
  }

  /** Last popup read, for the Advisor UI's one-line diagnostic: what was read and why it did or did not reach a seat. */
  diag(reason, shown = this.popupDiag && this.popupDiag.shown) {
    const d = this.popupDiag;
    if (d && d.reason === reason && d.shown === shown) return;
    this.popupDiag = {at: Date.now(), reason, shown: shown || null};
    if (this.onNames) this.onNames();
  }

  /** Keeps trying to give a read sheet to its seat; the wait restarts while the sheet is open (the table scan, which reads names, is off then) and runs on after it closes. */
  matchPopup() {
    const p = this.pendingPopup;
    if (!p) return;
    if (this.sheetOcr.confirmed) p.until = Date.now() + PENDING_MS;
    if (Date.now() > p.until) { this.pendingPopup = null; return this.diag('gave up: name never matched', p.shown); }
    const miss = this.profiler.setPopup(p.shown.name, p.shown);
    if (miss === true) { this.pendingPopup = null; this.diag('matched a seat', p.shown); }
    else { const {seen, named} = this.profiler.nameCount(); this.diag(`waiting: ${miss} (${named} of ${seen} seats have a name)`, p.shown); }
  }

  /** Reads one frame; returns the new summary when the advice changed, else null. */
  analyze(img) {
    if (isBlank(img)) return this.pause('The mirror picture is black: unlock the phone, or restart the recording (QuickTime: stop and start the Movie Recording).');
    if (img.width < MIN_WIDTH) return this.pause(`Window too small (${img.width}px wide): enlarge the mirror window to at least ${MIN_WIDTH}px (about half the screen height on a Retina Mac).`);
    if (this.profiler && this.ocrLines) {
      const covered = this.watchSheet(img);
      this.matchPopup();
      if (covered) return null; // a confirmed profile sheet hides the table: nothing to read from it
    }
    const raw = scan(img);
    let amounts = amountsReader.read(img, raw);
    const chipTable = Boolean(amounts.chips);
    const bb = this.settings.bb;
    if (chipTable && bb) amounts = toBigBlinds(amountsReader.read(img, raw, {chipStacks: true}), bb);
    const seen = seatsReader.readSeats(img, raw, {chips: chipTable && Boolean(bb)});
    if (chipTable && bb) scaleSeats(seen, bb);
    for (const s of seen) s.vpip = s.hero ? null : this.latchVpip(s, vpipReader.readVpip(img, s)); // the table app's own VPIP badge, null when unclear
    const badge = hudReader.mergeHole(raw.hole, hudReader.readHandBadge(img), raw.board.filter((c) => c.rank && c.suit));
    const boardCount = raw.board.filter((c) => c.rank || c.suit).length;
    let cards = {...raw, hole: this.fillCovered(badge.hole, boardCount)};
    const folded = this.holdFolded(cards, boardCount, amounts);
    if (folded) cards = {...cards, hole: this.held.hole};
    const bars = hudReader.readTimeBars(img, seen);
    const heroIndex = seen.findIndex((s) => s.hero);
    const heroTurn = heroIndex >= 0 ? bars[heroIndex] : hudReader.readHeroBarByCards(img, raw.hole);
    const before = this.tracker.hands;
    const {seats, actions} = this.tracker.observe({seats: seen, boardCount, handKey: folded ? null : handKey(cards.hole)});
    if (this.tracker.hands !== before) { this.vpipLatch.clear(); this.overrides = []; this.cardEdits = {hole: [], board: []}; } // a new hand: hand-set seats and cards no longer apply
    if (this.profiler) this.track(img, seats, actions, cards);
    const rawCards = cards;
    cards = this.applyCardEdits(cards);
    return this.advance({rawCards, cards, amounts, seats, actions, heroTurn, folded, notes: badge.notes, size: {width: img.width, height: img.height}});
  }

  /**
   * A hole card that is covered for a few frames (the win-streak flame over a pip) keeps its held value while the
   * other card still reads as the held one and the covered slot's visible part agrees. Same hand only: the board has
   * not shrunk, and one card must be a full match, so a fresh deal is never filled from the old hand.
   */
  fillCovered(hole, boardCount) {
    const held = this.held;
    if (!held || held.gone || hole.length !== 2 || handKey(hole) || boardCount < held.boardCount) return hole;
    const full = (c) => c.rank && c.suit;
    const same = (c, h) => c.rank === h.rank && c.suit === h.suit;
    const agrees = (c, h) => (!c.rank || c.rank === h.rank) && (!c.suit || c.suit === h.suit);
    const anchored = hole.some((c, i) => full(c) && same(c, held.hole[i]));
    if (!anchored || !hole.every((c, i) => full(c) ? same(c, held.hole[i]) : agrees(c, held.hole[i]))) return hole;
    return hole.map((c, i) => (full(c) ? c : {rank: held.hole[i].rank, suit: held.hole[i].suit, fromHeld: true}));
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
    this.held.gone = true; // the hand left the screen: never fill a later deal from it
    this.held.boardCount = boardCount;
    return true;
  }

  /** Feeds the opponent profiler this frame: what each seat did, and any hole cards turned face up. */
  track(img, seats, actions, cards) {
    const profiler = this.profiler;
    for (const s of seats) s.name = s.hero || s.lost || !s.plate ? null : readName(img, s); // who sits where, by the name on the plate
    const boardCount = cards.board.filter((c) => c.rank || c.suit).length;
    profiler.observe({hand: this.tracker.hands, seats, actions, boardCount});
    this.readNames(seats);
    const showdown = boardCount >= 5 || actions.some((a) => a && a.action === 'allin'); // hands are shown after the river or an all-in: no reading before
    if (!showdown) return;
    const taken = [...cards.hole, ...cards.board].filter((c) => c.rank && c.suit).map((c) => c.rank + c.suit);
    if (this.revealTries.hand !== this.tracker.hands) this.revealTries = {hand: this.tracker.hands, n: new Map()};
    seats.forEach((s, i) => {
      if (s.hero || !s.plate || (actions[i] && actions[i].action === 'fold') || profiler.shownAlready(s.x, s.y)) return; // nothing to read: folded, or already read
      const key = `${Math.round(s.x * 50)},${Math.round(s.y * 50)}`, tries = this.revealTries.n.get(key) || 0;
      if (tries >= REVEAL_TRIES) return;
      const shown = readReveal(img, s, taken);
      if (shown === false) return; // nothing read at all (card backs, not turned yet): the try is not spent
      this.revealTries.n.set(key, tries + 1);
      if (shown) profiler.reveal(s.x, s.y, shown, boardCount);
    });
  }

  /** Asks OCR for the letters of every seat whose name has not read as a plausible name yet (NAME_TRIES tries, NAME_RETRY_MS apart, in the background). */
  readNames(seats) {
    if (!this.ocr) return;
    for (const s of seats) {
      const seat = s.name && this.profiler.find(s.x, s.y);
      if (!seat || plausibleName(seat.text)) continue;
      const ask = this.ocrAsked.get(seat.id) || {n: 0, at: 0, busy: false};
      if (ask.busy || ask.n >= NAME_TRIES || Date.now() - ask.at < NAME_RETRY_MS) continue;
      Object.assign(ask, {n: ask.n + 1, at: Date.now(), busy: true});
      this.ocrAsked.set(seat.id, ask);
      const {id, sig} = seat;
      Promise.resolve(this.ocr(s.name.image)).then((text) => {
        if (text && this.profiler.setText(id, sig, text) && this.onNames) this.onNames();
      }).catch(() => {}).finally(() => { ask.busy = false; });
    }
  }

  /** `cards` with the person's picks on top (a pick fills an unread slot too); the read cards themselves are not touched. */
  applyCardEdits(cards) {
    const {hole: eh, board: eb} = this.cardEdits;
    const blank = () => ({rank: null, suit: null});
    const hole = eh.some(Boolean) ? [0, 1].map((i) => eh[i] || cards.hole[i] || blank()) : cards.hole;
    const board = eb.some(Boolean) ? Array.from({length: Math.max(cards.board.length, eb.length)}, (_, i) => eb[i] || cards.board[i] || blank()) : cards.board;
    return hole === cards.hole && board === cards.board ? cards : {...cards, hole, board};
  }

  /** The person picks a card for a slot (`zone` hole or board, index `i`), or `card` null to go back to what was read. Re-advises. */
  setCard(zone, i, card) {
    if (!this.read) throw new Error('no table has been read yet');
    const max = zone === 'hole' ? 2 : 5;
    if (!['hole', 'board'].includes(zone) || !Number.isInteger(i) || i < 0 || i >= max) throw new Error(`no ${zone} card ${i}`);
    if (card !== null && !(card && /^[2-9TJQKA]$/.test(card.rank) && /^[cdhs]$/.test(card.suit))) throw new Error('a card is a rank 2-9 T J Q K A and a suit c d h s');
    const edits = {hole: [...this.cardEdits.hole], board: [...this.cardEdits.board]};
    edits[zone][i] = card ? {rank: card.rank, suit: card.suit} : null;
    const had = this.cardEdits;
    this.cardEdits = edits;
    const shown = this.applyCardEdits(this.read.rawCards);
    const keys = [...shown.hole, ...shown.board].filter((c) => c.rank && c.suit).map((c) => c.rank + c.suit);
    if (new Set(keys).size !== keys.length) { this.cardEdits = had; throw new Error('that card is already on the table'); }
    this.read = {...this.read, cards: shown};
    return this.publish(this.spotFor(this.read));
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
    const {profile, notes: readNotes, reads} = this.opponentRead(seats, acts);
    if (folded) return buildFoldedSpot(cards, amounts, seats, {...this.settings, profile, profileNotes: readNotes}, acts, size);
    const spot = buildSpot(cards, amounts, seats, {...this.settings, profile, profileNotes: readNotes, heroTurn, notes, handSet: this.overrides.length > 0}, acts, size);
    if (spot.status === 'ready') { spot.reads = reads; spot.ranges = this.rangesFor(seats, acts); }
    return spot;
  }

  /** The profile to advise against: a read of the opponents still in the hand when they have enough hands counted, else the setting. */
  opponentRead(seats, actions) {
    if (!actions || (!this.profiler && !seats.some((s) => s.vpip != null))) return {profile: this.settings.profile, notes: [], reads: []};
    const stats = this.profiler ? this.profiler.statsAt(seats.filter((s) => !s.hero)) : [];
    const villains = seats.filter((s) => !s.hero).map((s, n) => ({n: n + 1, s, stats: stats[n] || null}));
    const live = villains.filter(({s}) => { const a = actions[seats.indexOf(s)]; return a && a.action !== 'fold'; });
    const spot = profileForSpot(live.map((v) => ({stats: v.stats, badge: v.s.vpip, label: v.stats?.name || `Player ${v.n}`})), this.settings.profile);
    const reads = live.map(({s, stats}) => ({stats, badge: s.vpip, action: actions[seats.indexOf(s)].action, amount: actions[seats.indexOf(s)].amount || 0}));
    return {...spot, reads};
  }

  /** For the overlay only: the range assumed for each opponent still in the hand, and its basis (never read by the advice). */
  rangesFor(seats, actions) {
    if (!actions) return [];
    const stats = this.profiler ? this.profiler.statsAt(seats.filter((s) => !s.hero)) : [];
    return seats.filter((s) => !s.hero).map((s, i) => ({n: i + 1, s, stats: stats[i] || null}))
      .filter(({s}) => { const a = actions[seats.indexOf(s)]; return a && a.action !== 'fold'; })
      .map((v) => rangeView({n: v.n, stats: v.stats, badge: v.s.vpip, label: v.stats?.name || `Player ${v.n}`}, this.settings.profile, this.profiler ? this.profiler.minHands : 20));
  }

  /** What the overlay shows about each opponent (left to right, like "Player n"): counted habits, or null for a new seat. */
  profilingView() {
    if (!this.profiler || !this.read) return [];
    return this.profiler.statsAt(this.read.seats.filter((s) => !s.hero)).map((st, i) => st && {
      n: i + 1, nickname: st.nickname, name: st.name, nameImage: st.name ? null : this.nameImage(st.id), hands: st.hands, reliable: st.reliable, vpip: st.vpip, pfr: st.pfr, threeBet: st.threeBet,
      manual: st.manual, app: st.app, pendingName: st.pendingName,
      cbet: st.cbet, af: st.af, showdown: st.showdown, id: st.id, raw: st.counts, edited: st.edited, lastSeen: st.lastSeen, firstSeen: st.firstSeen,
    });
  }

  /** The name picture of a remembered seat as a data URL (encoded once per player), or null. */
  nameImage(id) {
    const img = this.profiler.images.get(id);
    if (!img) return null;
    if (!this.nameImages.has(id)) this.nameImages.set(id, `data:image/png;base64,${encodePng(img).toString('base64')}`);
    return this.nameImages.get(id);
  }

  /** Re-publishes the overlay state (used when OCR has read a name). */
  refreshNames() {
    return this.read ? this.publish(this.spotFor(this.read)) : this.state;
  }

  /** Names opponent `n` (a nickname that overrides the name read from the screen). */
  setNickname(n, name) {
    const seat = this.profiler && this.read && this.read.seats.filter((s) => !s.hero)[n - 1];
    if (!seat) throw new Error(`no opponent ${n} to name`);
    this.profiler.setNickname(seat.x, seat.y, name);
    return this.read ? this.publish(this.spotFor(this.read)) : this.state;
  }

  /** Sets opponent `n`'s VPIP/PFR by hand (percent, null to go back to the counted figure; a field left out is unchanged). */
  setStats(n, patch) {
    const seat = this.profiler && this.read && this.read.seats.filter((s) => !s.hero)[n - 1];
    if (!seat) throw new Error(`no opponent ${n} to edit`);
    this.profiler.setOverride(seat.x, seat.y, patch);
    return this.read ? this.publish(this.spotFor(this.read)) : this.state;
  }

  /** Forgets everything counted about the opponents, now. */
  wipeProfiles() {
    if (!this.profiler) throw new Error('opponent tracking is off');
    this.profiler.wipe();
    this.ocrAsked.clear();
    this.nameImages.clear();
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
    this.tracker.reset(); this.vpipLatch.clear(); this.overrides = []; this.cardEdits = {hole: [], board: []};
    if (this.state.status === 'waiting' && this.state.message === message) return null;
    return (this.state = {status: 'waiting', message, shown: null, problems: [], at: Date.now()});
  }

  publish(spot) {
    const advice = spot.status === 'ready' ? advise(spot, this.settings) : spot.status === 'folded' && spot.inp ? foldedEquity(spot.inp, this.settings) : null;
    const live = spot.status === 'ready' && spot.live ? foldedEquity(spot.live, {...this.settings, iterations: Math.min(this.settings.iterations || 5000, 3000)}) : null;
    const summary = summarize(spot, advice, live);
    this.state = {...summary, bot: spot.status === 'ready' ? botView(this.bot, spot) : null, profiling: this.profilingView(), ranges: spot.status === 'ready' ? spot.ranges || [] : [], canPick: Boolean(this.read), picked: {hole: [0, 1].map((i) => Boolean(this.cardEdits.hole[i])), board: [0, 1, 2, 3, 4].map((i) => Boolean(this.cardEdits.board[i]))}, problems: this.read ? diagnose(this.read) : [], warnings: this.read ? warnings(this.read, summary) : [], hand: this.tracker.hands || 0, at: Date.now()};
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
    if (unitChanged) { this.read = this.candidate = this.stableKey = this.held = null; this.tracker.reset(); this.overrides = []; this.cardEdits = {hole: [], board: []}; return this.state; } // the old reading is in other units: the next frame is read afresh
    return this.read ? this.publish(this.spotFor(this.read)) : this.state;
  }
}

module.exports = {Analyzer, checkSetting, MIN_WIDTH};
