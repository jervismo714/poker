/*
 * Seat reader: finds every player's seat on a table screenshot and what can be seen of their hand so far.
 *
 * A seat is located by its cyan stack figure ("97 BB", see amounts.js). From that figure the reader
 * derives the name plate (the box to crop for a picture of the player), whether card backs are showing
 * above the plate (a player who has folded shows none), and the chip label ("2BB") nearest the seat,
 * which is the bet in front of that player on the current street.
 *
 * Everything is reported in image pixels plus 0..1 table coordinates. Nothing is guessed to be
 * certain: `hasCards` and `bet` are readings for the page to show as defaults, and the page lets the
 * user correct every seat.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./scanner.js'), require('./amounts.js'));
  else root.PokerSeats = factory(root.PokerScanner, root.PokerAmounts);
})(typeof self !== 'undefined' ? self : this, function (Scanner, Amounts) {
  'use strict';

  const LABEL_MIN_SCORE = 0.75;
  const LABEL_MIN_MARGIN = 0.05;
  // Mirror frames (about 900px wide) blur the glyphs: "B" scores 0.70 there. A soft read is accepted only on large
  // glyphs with a clear lead, and the whole label must still spell digits + "BB".
  const SOFT_MIN_SCORE = 0.65;
  const SOFT_MIN_MARGIN = 0.08;
  const SOFT_MIN_HEIGHT = 14;
  const CARD_BACK_MIN_SHARE = 0.25;
  const HERO_BAND_TOP = 0.75; // the hero's plate sits low on every phone layout seen (0.82); opponents at 0.64
  // A player still in always has cards in front of the avatar. On real frames a seat without them reaches 0.13
  // grey (ClubGG's "sitting out" overlay) and one with them is at least 0.30.
  const BACKS_GONE_BELOW = 0.2;
  const MAX_LABEL_HEIGHT = 0.09; // of the image width: a taller white blob (a card face) is never a chip label glyph
  const SEAT_SEARCH_TOP = 0.08; // seats of a full ring sit well above the 25% line the amounts reader uses
  const BET_MAX_DISTANCE = 0.28; // of the image width: farther chips are the pot pile, not a bet

  // --- Chip labels ---------------------------------------------------------

  const height = (c) => c.y1 - c.y0 + 1;

  /** `{label, ok}` for one glyph of a chip label. */
  function readLabelGlyph(comp, cw) {
    const [[label, score], [, second] = [null, 0]] = Scanner.matchGlyph(Scanner.normalizeGlyph(comp, cw), 'label');
    if (score >= LABEL_MIN_SCORE && score - second >= LABEL_MIN_MARGIN) return label;
    return score >= SOFT_MIN_SCORE && score - second >= SOFT_MIN_MARGIN && height(comp) >= SOFT_MIN_HEIGHT ? label : null;
  }

  /**
   * "2BB" / "6.5BB": digits, an optional decimal point, then exactly two Bs, all glyphs one height.
   * Anything else (names, badges, "Total Pot") is not a chip label: null.
   */
  function readChipLabel(parts, cw) {
    const tall = Math.max(...parts.map(height));
    const big = parts.filter((c) => height(c) >= 0.8 * tall).sort((a, b) => a.x0 - b.x0);
    // Chip art (the white dots of the chip drawn just above the text) lies wholly above the glyph row: not part of the label.
    const top = Math.min(...big.map((c) => c.y0));
    const small = parts.filter((c) => !big.includes(c) && c.y1 >= top);
    // A fragment outside the glyph run (a split digit) must not be dropped silently: "2.5BB" would read as "5".
    if (small.some((c) => c.x1 < big[0].x0 || c.x0 > big[big.length - 1].x1)) return null;
    if (big.length < 3 || big.length > 9 || tall < 8) return null;
    const baseline = Math.max(...big.map((c) => c.y1));
    let text = '';
    for (let i = 0; i < big.length; i++) {
      const label = readLabelGlyph(big[i], cw);
      if (label === null) return null;
      const dot = i && small.filter((c) => c.x0 >= big[i - 1].x1 - 1 && c.x1 <= big[i].x0 + 1);
      if (dot && dot.length > 1) return null;
      if (dot && dot.length === 1) {
        if (height(dot[0]) >= 0.35 * tall || dot[0].y1 < baseline - 0.1 * tall) return null;
        text += '.';
      }
      text += label;
    }
    const match = /^((?:0|[1-9]\d*)(?:\.\d+)?)BB$/.exec(text); // "05BB" is "0.5BB" with its point lost
    return match ? Number(match[1]) : null;
  }

  /** Every "<n>BB" chip label on the table: `{value, x, y}` with the label's centre in image pixels. */
  function chipLabels(img) {
    const {lines, cw, box} = Amounts.textLines(img, Amounts.clampBox(img, 0, img.height * 0.25, img.width, img.height * 0.88), Amounts.white, MAX_LABEL_HEIGHT * img.width);
    const out = [];
    for (const line of lines) {
      const value = readChipLabel(line.parts, cw);
      if (value !== null && value > 0) out.push({value, x: box.x0 + (line.x0 + line.x1) / 2, y: box.y0 + (line.y0 + line.y1) / 2});
    }
    return out;
  }

  // --- Dealer button -------------------------------------------------------

  // The button is a tan disc with a dark "D", about 4% of the screen width, beside the dealer's seat.
  const tan = (r, g, b) => r >= 170 && g >= 120 && b <= 150 && r - b >= 55 && r >= g;
  const DEALER_SIZE = [0.025, 0.075]; // of the image width
  const DEALER_MAX_DISTANCE = 0.3; // of the image width, from the dealer's plate centre
  const TABLE_CENTRE_Y = 0.52;

  /** Centre `{x, y}` (image pixels) of the dealer button, or null. Needs a round tan disc with a dark mark inside, which pot digits and chips lack. */
  function readDealerButton(img) {
    const {width: w, height: h, data} = img;
    const box = Amounts.clampBox(img, 0, h * 0.25, w, h * 0.9);
    const {comps, cw} = Amounts.colourComponents(img, box, tan);
    const found = comps.filter((c) => {
      const cwid = c.x1 - c.x0 + 1, chei = c.y1 - c.y0 + 1;
      if (cwid < DEALER_SIZE[0] * w || cwid > DEALER_SIZE[1] * w || Math.abs(cwid / chei - 1) > 0.25) return false;
      if (c.pixels.length < 0.35 * cwid * chei) return false;
      let dark = 0;
      for (let y = c.y0; y <= c.y1; y++) {
        for (let x = c.x0; x <= c.x1; x++) {
          const i = ((box.y0 + y) * w + box.x0 + x) * 4;
          if (data[i] + data[i + 1] + data[i + 2] < 240) dark++;
        }
      }
      return dark >= 0.08 * cwid * chei;
    });
    if (found.length !== 1) return null; // none, or ambiguous: never guess
    const c = found[0];
    return {x: box.x0 + (c.x0 + c.x1) / 2, y: box.y0 + (c.y0 + c.y1) / 2};
  }

  /** Marks the seat nearest the dealer button `dealer: true` (none when the button is far from every seat). */
  function markDealer(img, seats) {
    for (const seat of seats) seat.dealer = false;
    const button = readDealerButton(img);
    if (!button) return;
    let best = null;
    for (const seat of seats) {
      const d = Math.hypot(button.x - (seat.plate.x0 + seat.plate.x1) / 2, button.y - (seat.plate.y0 + seat.plate.y1) / 2);
      if (!best || d < best.d) best = {seat, d};
    }
    if (best && best.d <= DEALER_MAX_DISTANCE * img.width) best.seat.dealer = true;
  }

  /**
   * The hero's position index in `C.positionNames(seats.length)` from the dealer button: seats are taken clockwise
   * around the table centre. Null when the hero or the button is not among the seats.
   */
  function heroPositionIndex(seats, {width, height}) {
    const n = seats.length;
    const dealerSeat = seats.find((s) => s.dealer), hero = seats.find((s) => s.hero);
    if (n < 2 || !dealerSeat || !hero) return null;
    if (n === 2) return dealerSeat === hero ? 0 : 1;
    const angle = (s) => Math.atan2((s.y - TABLE_CENTRE_Y) * height, (s.x - 0.5) * width); // screen y points down: increasing = clockwise
    const ring = [...seats].sort((a, b) => angle(a) - angle(b));
    const steps = (ring.indexOf(hero) - ring.indexOf(dealerSeat) + n) % n; // 0 = BTN, 1 = SB, 2 = BB, 3 = UTG ...
    return (n - 3 + steps) % n;
  }

  /** The seats posting a blind (SB, BB) from the dealer button; an empty list when no seat holds the button. */
  function blindSeats(seats, {width = 1, height = 1} = {}) {
    const n = seats.length, dealerSeat = seats.find((s) => s.dealer);
    if (n < 2 || !dealerSeat) return [];
    const angle = (s) => Math.atan2((s.y - TABLE_CENTRE_Y) * height, (s.x - 0.5) * width);
    const ring = [...seats].sort((a, b) => angle(a) - angle(b)), d = ring.indexOf(dealerSeat);
    return n === 2 ? ring : [ring[(d + 1) % n], ring[(d + 2) % n]]; // heads-up: the button is the small blind
  }

  // --- Seats ---------------------------------------------------------------

  /** Share of near-grey pixels in a box: the grey card backs above an active player's plate. */
  function cardBackShare(img, x0, y0, x1, y1) {
    const {width: w, data} = img;
    let grey = 0, total = 0;
    for (let y = Math.max(0, Math.round(y0)); y < Math.min(img.height, y1); y++) {
      for (let x = Math.max(0, Math.round(x0)); x < Math.min(w, x1); x++) {
        const i = (y * w + x) * 4, r = data[i], g = data[i + 1], b = data[i + 2];
        total++;
        if (Math.abs(r - g) < 14 && Math.abs(g - b) < 14 && r > 110 && r < 235) grey++;
      }
    }
    return total ? grey / total : 0;
  }

  /**
   * Seats from the stack figures. `hole` (the scanner's hero cards) says which one is the hero; with
   * no hole cards the lowest seat (clearly below the others) is taken as the hero. Returns `[{x, y, stack, hero, hasCards, bet, plate}]`
   * left to right; x and y are the plate's centre as 0..1 shares of the image, `plate` is its box in pixels.
   */
  function readSeats(img, {hole} = {}, {chips = false} = {}) {
    const stacks = Amounts.stackLines(img, SEAT_SEARCH_TOP, {chips});
    const labels = chipLabels(img);
    const heroBox = hole && hole.length >= 2 ? hole[0].box : null;
    const seats = stacks.map(({amount, box}) => {
      const t = Math.max(box.y1 - box.y0 + 1, 8);
      const cx = (box.x0 + box.x1) / 2;
      const plate = {x0: Math.max(0, Math.round(cx - 3.7 * t)), y0: Math.max(0, Math.round(box.y0 - 2.3 * t)),
                     x1: Math.min(img.width, Math.round(cx + 3.7 * t)), y1: Math.min(img.height, Math.round(box.y1 + 0.5 * t))};
      const hero = Boolean(heroBox) && cx >= heroBox.x - heroBox.w && cx <= heroBox.x + 3 * heroBox.w && box.y0 > heroBox.y;
      const backShare = cardBackShare(img, cx - 3.2 * t, box.y0 - 7 * t, cx + 3.2 * t, box.y0 - 2.4 * t);
      return {
        x: (plate.x0 + plate.x1) / 2 / img.width, y: (plate.y0 + plate.y1) / 2 / img.height,
        stack: amount.value, unit: amount.unit, hero, hasCards: backShare >= CARD_BACK_MIN_SHARE,
        // Between "clearly no backs" and "clearly backs" the picture is ambiguous: callers should not guess a fold.
        backsUnclear: backShare >= BACKS_GONE_BELOW && backShare < CARD_BACK_MIN_SHARE,
        bet: null, plate,
      };
    });
    // Hole cards unread: the hero is still the lowest seat on the screen, never an opponent.
    if (!heroBox) {
      const [low, next] = [...seats].sort((a, b) => b.y - a.y);
      if (low && low.y > HERO_BAND_TOP && (!next || low.y - next.y > 0.03)) low.hero = true;
    }
    // Each chip label is the bet of the nearest seat, unless it is too far from every seat (the pot pile).
    for (const label of labels) {
      let best = null;
      for (const seat of seats) {
        const d = Math.hypot(label.x - (seat.plate.x0 + seat.plate.x1) / 2, label.y - (seat.plate.y0 + seat.plate.y1) / 2);
        if (!best || d < best.d) best = {seat, d};
      }
      if (best && best.d <= BET_MAX_DISTANCE * img.width && best.seat.bet === null) { best.seat.bet = label.value; label.taken = true; }
    }
    markDealer(img, seats);
    // Callers that follow a table over time (the action tracker) also need the labels and the image size.
    seats.labels = labels;
    seats.size = {width: img.width, height: img.height};
    return seats;
  }

  return {readSeats, chipLabels, readChipLabel, readDealerButton, heroPositionIndex, blindSeats};
});
