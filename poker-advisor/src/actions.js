/*
 * Action tracker: turns a stream of table readings (PokerSeats.readSeats, one per mirrored frame) into what
 * each opponent has done this hand: fold, still in (no bet), call, bet/raise to N, or all-in.
 *
 * One frame shows only the chips in front of each seat right now. Over several frames the tracker can say more:
 *  - a fold is remembered even if the card backs flicker, and "seen holding cards, now gone" is a firm
 *    fold while "never seen with cards" stays a guess;
 *  - who raised and who called: the seat that first put the street's largest bet in front is the bettor,
 *    seats that match or fall short of it called;
 *  - a seat whose stack figure vanishes (the app prints "All-in" there) with a big chip label near its old
 *    place is all-in; with no chips it is `unknown`, which the page/helper shows as a seat to set by hand.
 *
 * Every action carries `certainty`: 'read' (seen on screen), 'guess' (inferred from a missing sign) or
 * 'unknown' (cannot be told; counted as still in). A check is `in` with `checked: true`: seen as a seat whose
 * stack figure is covered by the action banner while nothing is bet this street (a guess, never firmer).
 *
 * Deterministic; state lives in the tracker instance and nothing here touches the screen.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.PokerActions = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const SAME_SEAT = 0.06;       // seats closer than this (0..1 table units) are the same seat across frames
  const LOST_AFTER = 2;         // frames a seat must stay missing before it counts as lost
  const ALLIN_NEAR = 0.12;      // chips within this share of the image width of a lost seat are its all-in
  const ALLIN_MIN_SHARE = 0.8;  // ...and must be at least this share of the stack it last showed

  const sameSeat = (a, b) => a.x !== undefined && b.x !== undefined && Math.hypot(a.x - b.x, a.y - b.y) <= SAME_SEAT;
  const certain = (action, amount, certainty, extra) => ({action, amount, certainty, ...extra});

  class ActionTracker {
    constructor() { this.reset(); }

    /** Forget the hand: a new deal, or the table changed. */
    reset() {
      this.hands = (this.hands || 0) + 1; // lets a caller notice a new hand
      this.boardCount = null;
      this.handKey = null;
      this.memory = []; // {index, x, y, stack, sawCards, folded, missing, bet}
      this.top = 0;     // largest bet in front this street
      this.bettor = null; // the seat that first reached it, null when two seats reached it together
    }

    /** The remembered seat for one reading: by place, else by index when the reading has no positions. */
    find(seat, index) {
      return this.memory.find((m) => (seat.x === undefined ? m.index === index : sameSeat(m, seat)));
    }

    /**
     * Feed one frame. `seats` is readSeats output (it carries `labels` and `size`), `boardCount` the number
     * of board cards read. Returns `{seats, actions}`: the reading's seats plus one for each opponent who
     * has gone missing, and an action per seat (null for the hero), each `{action, amount, certainty}`.
     */
    observe({seats, boardCount, handKey = null}) {
      const hero = seats.find((s) => s.hero);
      const revived = seats.some((s, i) => { const m = this.find(s, i); return m && m.folded && !s.hero && s.hasCards; });
      // A new hand: the board got shorter, a folded seat holds cards again, or the hero's cards changed
      // (a hand that ended preflop leaves the board at 0 and nobody folded).
      // One frame with other cards may be a misread: it takes two in a row.
      const differs = handKey !== null && this.handKey !== null && handKey !== this.handKey;
      const dealt = differs && this.pendingKey === handKey;
      this.pendingKey = differs ? handKey : null;
      if ((this.boardCount !== null && boardCount < this.boardCount) || revived || dealt) this.reset();
      if (handKey !== null && !differs) this.handKey = handKey;
      if (dealt) this.handKey = handKey; // the reset cleared it
      if (this.boardCount !== boardCount) { // a new street: last street's chips are in the pot
        this.top = 0; this.bettor = null;
        for (const m of this.memory) m.bet = 0;
      }
      this.boardCount = boardCount;
      const postflop = boardCount >= 3;
      const live = (s) => (postflop || (s.bet || 0) > 1 ? s.bet || 0 : 0); // preflop, 1 BB or less is a blind

      const mems = seats.map((s, i) => {
        let m = this.find(s, i);
        if (!m) this.memory.push(m = {index: i, sawCards: false, folded: false});
        Object.assign(m, {x: s.x, y: s.y, stack: s.stack, missing: 0, bet: live(s)});
        if (!s.hero && s.hasCards) m.sawCards = true;
        return m;
      });

      // The first seat to reach a new largest bet is its owner (two seats arriving together: nobody).
      const top = Math.max(0, ...mems.map((m) => m.bet));
      if (top > this.top) {
        const leaders = mems.filter((m) => m.bet === top);
        this.top = top;
        this.bettor = leaders.length === 1 ? leaders[0] : null;
      }

      const actions = seats.map((s, i) => {
        const m = mems[i];
        if (s.hero) return null;
        if (m.folded) return certain('fold', 0, 'read');
        if (!s.hasCards && !s.bet && !s.backsUnclear) {
          m.folded = true;
          return certain('fold', 0, m.sawCards ? 'read' : 'guess');
        }
        if (!m.bet) return certain('in', 0, s.backsUnclear && !s.hasCards ? 'unknown' : 'read');
        if (s.unit === 'BB' && s.stack === 0) return certain('allin', m.bet, 'read');
        return certain(m === this.bettor ? 'raise' : 'call', m.bet, 'read');
      });

      const out = {seats: [...seats], actions};
      out.seats.size = seats.size; // the profiler orders seats round the table with it
      const {width = 0, height = 0} = seats.size || {};
      for (const m of this.memory) {
        if (mems.includes(m)) continue;
        m.missing = (m.missing || 0) + 1;
        if (m.folded || m.missing < LOST_AFTER || !hero) continue;
        const chip = (seats.labels || []).find((l) => !l.taken && width && m.x !== undefined
          && Math.hypot(l.x - m.x * width, l.y - m.y * height) <= ALLIN_NEAR * width && l.value >= ALLIN_MIN_SHARE * (m.stack || 0));
        out.seats.push({hero: false, hasCards: true, backsUnclear: false, bet: chip ? chip.value : null, stack: 0, stackBefore: m.stack, unit: 'BB', x: m.x, y: m.y, lost: true});
        // No chips anywhere and nothing bet this street: the plate's stack figure was replaced by the action
        // banner and nothing was put in, so the player checked. A bet in front of someone else means it cannot be told.
        const checked = !chip && postflop && this.top === 0;
        out.actions.push(chip ? certain('allin', chip.value, 'guess') : checked ? certain('in', 0, 'guess', {checked: true}) : certain('in', 0, 'unknown'));
      }
      return out;
    }
  }

  return {ActionTracker};
});
