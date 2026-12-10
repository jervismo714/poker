/*
 * Reads two small things the table app draws around the cards, both used as a second opinion or a trigger:
 *
 *  - `readHandBadge`: the pill at the top left that prints the hero's hole cards in white (suit pip over a rank
 *    letter, "K T" with a spade and a club). It is the same two cards as the big ones, drawn in a flat font
 *    with no overlap, so it backs up the card-image read.
 *  - `readTimeBars`: the thin shrinking time bar under the name plate of whoever has to act. A bar under the
 *    hero's plate means it is the hero's turn.
 *
 * Like the other readers: right or unknown, never wrong. A glyph that is not a clear match reads as null.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./scanner.js'));
  else root.PokerHud = factory(root.PokerScanner);
})(typeof self !== 'undefined' ? self : this, function (Scanner) {
  'use strict';

  const BADGE_AREA = {x1: 0.5, y0: 0.03, y1: 0.16}; // shares of the image where the pill can be
  const MIN_RANK_SCORE = 0.75, MIN_RANK_MARGIN = 0.08, MIN_SUIT_SCORE = 0.75, MIN_SUIT_MARGIN = 0.06;
  const MIN_GLYPH_PX = 8;

  // The pill is bright green on your turn and a dim teal (green barely above blue) otherwise.
  const isGreen = (d, i, overBlue) => d[i + 1] > d[i] + 18 && d[i + 1] > d[i + 2] + overBlue && d[i + 1] > 30 && d[i + 1] < 200;
  const isBright = (d, i) => Math.min(d[i], d[i + 1], d[i + 2]) > 120 && Math.max(d[i], d[i + 1], d[i + 2]) - Math.min(d[i], d[i + 1], d[i + 2]) < 60;

  /** Bounding box of the biggest block of pill-green pixels in the area, or null. */
  function findPill(img, {overBlue, gap}) {
    const {width: w, height: h, data} = img;
    const x1 = Math.floor(w * BADGE_AREA.x1), y0 = Math.floor(h * BADGE_AREA.y0), y1 = Math.floor(h * BADGE_AREA.y1);
    const rowCount = new Int32Array(y1 - y0), colCount = new Int32Array(x1);
    for (let y = y0; y < y1; y++) for (let x = 0; x < x1; x++) if (isGreen(data, (y * w + x) * 4, overBlue)) { rowCount[y - y0]++; colCount[x]++; }
    // `gap`: breaks this narrow are bridged (the white pips and letters leave little green in their columns).
    const span = (counts, offset, min, gap = 0) => {
      const runs = [];
      for (let i = 0; i < counts.length; i++) {
        if (counts[i] < min) continue;
        const last = runs[runs.length - 1];
        if (last && i - last[1] <= gap) last[1] = i + 1; else runs.push([i, i + 1]);
      }
      const best = runs.sort((a, b) => b[1] - b[0] - (a[1] - a[0]))[0];
      return best && [best[0] + offset, best[1] + offset];
    };
    const cols = span(colCount, 0, h * 0.01, w * gap);
    const rows = cols && span(rowCount, y0, (cols[1] - cols[0]) * 0.25);
    if (!rows) return null;
    const box = {x0: cols[0], x1: cols[1], y0: rows[0], y1: rows[1]};
    const bw = box.x1 - box.x0, bh = box.y1 - box.y0;
    return bw >= w * 0.05 && bh >= w * 0.025 && bw / bh >= 1 && bw / bh <= 6 ? box : null;
  }

  /** Connected bright components inside the box (the white pips and letters), as scanner-style glyphs. */
  function brightComponents(img, box) {
    const {width: w, data} = img;
    const cw = box.x1 - box.x0, ch = box.y1 - box.y0;
    const label = new Int8Array(cw * ch);
    const comps = [];
    for (let s = 0; s < cw * ch; s++) {
      if (label[s] || !isBright(data, ((box.y0 + Math.floor(s / cw)) * w + box.x0 + s % cw) * 4)) continue;
      const comp = {x0: cw, y0: ch, x1: 0, y1: 0, pixels: [], n: 0};
      const stack = [s]; label[s] = 1;
      while (stack.length) {
        const p = stack.pop(), px = p % cw, py = (p - px) / cw;
        comp.pixels.push(p); comp.n++;
        comp.x0 = Math.min(comp.x0, px); comp.x1 = Math.max(comp.x1, px); comp.y0 = Math.min(comp.y0, py); comp.y1 = Math.max(comp.y1, py);
        for (const [nx, ny] of [[px - 1, py], [px + 1, py], [px, py - 1], [px, py + 1]]) {
          if (nx < 0 || ny < 0 || nx >= cw || ny >= ch) continue;
          const q = ny * cw + nx;
          if (!label[q] && isBright(data, ((box.y0 + ny) * w + box.x0 + nx) * 4)) { label[q] = 1; stack.push(q); }
        }
      }
      comps.push(comp);
    }
    return {comps, cw};
  }

  function pick(ranked, minScore, minMargin) {
    const [best, score] = ranked[0];
    const second = ranked[1] ? ranked[1][1] : 0;
    return score >= minScore && score - second >= minMargin ? best : null;
  }

  /**
   * The badge's cards, left to right: `[{rank, suit}]` (each null when not a clear match), or null when there is
   * no badge. A badge with a card per column (a pip above a letter) is read; any other shape is null.
   */
  function readHandBadge(img) {
    const bright = readPill(img, {overBlue: 12, gap: 0});
    if (bright && bright.every((c) => c.rank && c.suit)) return bright;
    const dim = readPill(img, {overBlue: 2, gap: 0.035});
    return dim && dim.every((c) => c.rank && c.suit) ? dim : bright || dim;
  }

  function readPill(img, tune) {
    const box = findPill(img, tune);
    if (!box) return null;
    const {comps, cw} = brightComponents(img, box);
    const bh = box.y1 - box.y0;
    const glyphs = comps.filter((c) => c.y1 - c.y0 + 1 >= MIN_GLYPH_PX && c.y1 - c.y0 + 1 <= bh * 0.6 && c.n >= 12).sort((a, b) => a.x0 - b.x0);
    // One column per card: glyphs whose x ranges overlap belong together (a "10" is two side-by-side parts).
    const columns = [];
    for (const g of glyphs) {
      const col = columns.find((c) => g.x0 <= c.x1 + 1 && g.x1 >= c.x0 - 1);
      if (col) { col.parts.push(g); col.x0 = Math.min(col.x0, g.x0); col.x1 = Math.max(col.x1, g.x1); } else columns.push({x0: g.x0, x1: g.x1, parts: [g]});
    }
    if (columns.length !== 2) return null;
    return columns.map(({parts}) => {
      const pip = parts.reduce((a, b) => (b.y0 < a.y0 ? b : a));
      const letters = parts.filter((p) => p !== pip);
      if (!pip || !letters.length) return {rank: null, suit: null};
      const rank = {x0: Math.min(...letters.map((l) => l.x0)), x1: Math.max(...letters.map((l) => l.x1)), y0: Math.min(...letters.map((l) => l.y0)), y1: Math.max(...letters.map((l) => l.y1)), pixels: letters.flatMap((l) => l.pixels)};
      return {
        rank: pick(Scanner.matchGlyph(Scanner.normalizeGlyph(rank, cw), 'ranks'), MIN_RANK_SCORE, MIN_RANK_MARGIN),
        suit: pick(Scanner.matchGlyph(Scanner.normalizeGlyph(pip, cw), 'suits'), MIN_SUIT_SCORE, MIN_SUIT_MARGIN),
      };
    });
  }

  // --- Time bars -----------------------------------------------------------

  // The bar is a bright saturated stripe (green, yellow, orange or red as time runs out) under the plate.
  const isBar = (d, i) => {
    const mx = Math.max(d[i], d[i + 1], d[i + 2]), mn = Math.min(d[i], d[i + 1], d[i + 2]);
    return mx >= 190 && mn <= 0.55 * mx;
  };
  const BAR_MIN_SHARE = 0.18; // of the plate's width, a row at least this long is a bar

  /**
   * Whether a time bar sits under the plate: scans the thin band under the plate's bottom edge for a row of
   * bright saturated pixels. `plate` is a seat's box in pixels, `stackHeight` the stack figure's height.
   */
  function hasTimeBar(img, plate, stackHeight) {
    const {width: w, data} = img;
    const y0 = Math.round(plate.y1 - 0.3 * stackHeight), y1 = Math.min(img.height, Math.round(plate.y1 + 1.6 * stackHeight));
    const x0 = Math.max(0, plate.x0), x1 = Math.min(w, plate.x1), need = (x1 - x0) * BAR_MIN_SHARE;
    for (let y = Math.max(0, y0); y < y1; y++) {
      let run = 0, best = 0;
      for (let x = x0; x < x1; x++) { run = isBar(data, (y * w + x) * 4) ? run + 1 : 0; if (run > best) best = run; }
      if (best >= need) return true;
    }
    return false;
  }

  /** One flag per seat (same order as `seats`): true when a time bar is under that seat's plate. */
  function readTimeBars(img, seats) {
    return seats.map((s) => Boolean(s.plate) && hasTimeBar(img, s.plate, Math.max(8, (s.plate.y1 - s.plate.y0) / 3.3)));
  }

  /**
   * Time bar under the hero when no seat was found for the hero (a table whose stack figure is not readable):
   * looks in the band below the hole cards, where the plate and its bar sit.
   */
  function readHeroBarByCards(img, hole) {
    const box = hole && hole[0] && hole[0].box;
    if (!box) return false;
    const {width: w, data} = img, need = box.w * 1.1;
    const x0 = Math.max(0, Math.round(box.x - 0.3 * box.w)), x1 = Math.min(w, Math.round(box.x + 2.6 * box.w));
    for (let y = Math.round(box.y + 1.5 * box.w); y < Math.min(img.height, box.y + 3.4 * box.w); y++) {
      let run = 0;
      for (let x = x0; x < x1; x++) { run = isBar(data, (y * w + x) * 4) ? run + 1 : 0; if (run >= need) return true; }
    }
    return false;
  }

  /**
   * Fills the hero's cards from the badge and cross-checks them. Per card, a rank or suit the card image left
   * unread is taken from the badge; where both read and differ, both are dropped (never a wrong card). With no
   * hole cards found at all, a fully read badge stands in. Returns `{hole, notes}`; `hole` is a new array.
   */
  function mergeHole(hole, badge, board = []) {
    if (!badge) return {hole, notes: []};
    const notes = [];
    const full = (c) => c && c.rank && c.suit;
    if (hole.length !== 2) {
      if (!badge.every(full)) return {hole, notes};
      return {hole: badge.map((c) => ({rank: c.rank, suit: c.suit, fromBadge: true})), notes: ['hand read from the top-left badge']};
    }
    // The badge may list the cards in the other order: pair them crosswise when only that pairing agrees.
    const agree = (c, b) => (!c.rank || !b.rank || c.rank === b.rank) && (!c.suit || !b.suit || c.suit === b.suit);
    const evidence = (c) => Number(Boolean(c.rank)) + Number(Boolean(c.suit));
    const straight = agree(hole[0], badge[0]) && agree(hole[1], badge[1]);
    const crossed = agree(hole[0], badge[1]) && agree(hole[1], badge[0]) && evidence(hole[0]) + evidence(hole[1]) > 0;
    const pairs = !straight && crossed ? [badge[1], badge[0]] : badge;
    const merged = hole.map((card, i) => {
      const b = pairs[i], out = {...card};
      for (const key of ['rank', 'suit']) {
        if (!b[key]) continue;
        if (!card[key]) { out[key] = b[key]; out.fromBadge = true; }
        else if (card[key] !== b[key]) { out.rank = out.suit = null; out.conflict = true; notes.push('card image and top-left badge disagree: card left unread'); break; }
      }
      return out;
    });
    const clash = (c) => full(c) && board.some((b) => b.rank === c.rank && b.suit === c.suit);
    for (const c of merged) if (clash(c) || merged.filter((o) => full(o) && o.rank === c.rank && o.suit === c.suit).length > 1) { c.rank = c.suit = null; c.duplicate = true; }
    if (merged.some((c) => c.fromBadge && full(c))) notes.push('hand filled in from the top-left badge');
    return {hole: merged, notes: [...new Set(notes)]};
  }

  return {readHandBadge, readTimeBars, readHeroBarByCards, mergeHole, findPill, hasTimeBar};
});
