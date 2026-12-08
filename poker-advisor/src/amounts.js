/*
 * Chip-amount reader: pulls the pot, the amount to call and the players' stacks off a table
 * screenshot, the same way the card scanner reads corners.
 *
 * The numbers on these tables are drawn in one ink colour each (gold for the pot and the call
 * button, cyan for stacks). A colour mask isolates the glyphs, the tallest ones are the digits, a
 * small dot between two digits is the decimal point, and shorter letters to the right ("BB") are
 * the unit. Digits are matched against the glyph templates in src/scan-templates.js.
 *
 * Amounts come back as `{value, unit}` with unit 'BB' or 'chips', or null when a number could not
 * be read with confidence. A wrong number is worse than none, so every digit must match well.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./scanner.js'));
  else root.PokerAmounts = factory(root.PokerScanner);
})(typeof self !== 'undefined' ? self : this, function (Scanner) {
  'use strict';

  const DIGIT_MIN_SCORE = 0.8;
  const DIGIT_MIN_MARGIN = 0.05;
  const MAX_DIGITS = 7;

  const gold = (r, g, b) => r > 200 && g > 150 && b < 140 && r - b > 90;
  const cyan = (r, g, b) => b > 170 && g > 150 && r < 120 && b - r > 80;

  // --- Glyph segmentation --------------------------------------------------

  /** Connected components (4-neighbour) of the pixels in the box that satisfy `inkColour`. */
  function colourComponents(img, box, inkColour) {
    const {width: w, data} = img;
    const cw = box.x1 - box.x0, ch = box.y1 - box.y0;
    const seen = new Uint8Array(cw * ch);
    const isInk = (p) => {
      const i = ((box.y0 + Math.floor(p / cw)) * w + box.x0 + p % cw) * 4;
      return inkColour(data[i], data[i + 1], data[i + 2]);
    };
    const comps = [];
    for (let start = 0; start < cw * ch; start++) {
      if (seen[start]) continue;
      seen[start] = 1;
      if (!isInk(start)) continue;
      const comp = {x0: cw, y0: ch, x1: 0, y1: 0, pixels: []};
      const stack = [start];
      while (stack.length) {
        const p = stack.pop();
        const px = p % cw, py = (p - px) / cw;
        comp.pixels.push(p);
        comp.x0 = Math.min(comp.x0, px); comp.x1 = Math.max(comp.x1, px);
        comp.y0 = Math.min(comp.y0, py); comp.y1 = Math.max(comp.y1, py);
        for (const [nx, ny] of [[px - 1, py], [px + 1, py], [px, py - 1], [px, py + 1]]) {
          if (nx < 0 || ny < 0 || nx >= cw || ny >= ch) continue;
          const q = ny * cw + nx;
          if (seen[q]) continue;
          seen[q] = 1;
          if (isInk(q)) stack.push(q);
        }
      }
      comps.push(comp);
    }
    return {comps, cw};
  }

  const height = (c) => c.y1 - c.y0 + 1;
  const width = (c) => c.x1 - c.x0 + 1;

  // --- Reading one number --------------------------------------------------

  function readDigit(comp, cw) {
    const [[label, score], [, second] = [null, 0]] =
      Scanner.matchGlyph(Scanner.normalizeGlyph(comp, cw), 'digits');
    return score >= DIGIT_MIN_SCORE && score - second >= DIGIT_MIN_MARGIN ? label : null;
  }

  /**
   * Reads one line of coloured text such as "6.5 BB" from its glyph components. Returns
   * `{value, unit}` or null when there are no digits or one of them is unsure.
   */
  function readNumber(comps, cw) {
    const tall = Math.max(...comps.map(height));
    const digits = comps.filter((c) => height(c) >= 0.88 * tall && width(c) <= 1.1 * tall)
      .sort((a, b) => a.x0 - b.x0);
    if (!digits.length || digits.length > MAX_DIGITS || tall < 8) return null;
    const baseline = Math.max(...digits.map((c) => c.y1));
    const rest = comps.filter((c) => !digits.includes(c));
    const rightEdge = digits[digits.length - 1].x1;
    const dotBetween = (a, b) => rest.some((c) => height(c) < 0.3 * tall && width(c) < 0.3 * tall &&
      c.y1 >= baseline - 0.1 * tall && c.x0 >= a.x1 - 1 && c.x1 <= b.x0 + 1);
    let text = '';
    for (let i = 0; i < digits.length; i++) {
      const d = readDigit(digits[i], cw);
      if (d === null) return null;
      if (i && dotBetween(digits[i - 1], digits[i])) text += '.';
      text += d;
    }
    const unit = rest.some((c) => c.x0 > rightEdge && height(c) >= 0.45 * tall && height(c) <= 0.9 * tall) ? 'BB' : 'chips';
    return {value: Number(text), unit};
  }

  const clampBox = (img, x0, y0, x1, y1) => ({
    x0: Math.max(0, Math.round(x0)), y0: Math.max(0, Math.round(y0)),
    x1: Math.min(img.width, Math.round(x1)), y1: Math.min(img.height, Math.round(y1)),
  });

  /** The number drawn in `inkColour` inside a box, or null (also null when nothing is drawn there). */
  function readRegion(img, box, inkColour) {
    const {comps, cw} = colourComponents(img, box, inkColour);
    const glyphs = comps.filter((c) => c.pixels.length >= 4);
    return glyphs.length ? readNumber(glyphs, cw) : null;
  }

  // --- Where the numbers are -----------------------------------------------

  /**
   * Pot: gold figure in the pill just above the board (or, with no board yet, around the table's
   * upper middle).
   */
  function readPot(img, boardBox) {
    const {width: w, height: h} = img;
    const [y0, y1] = boardBox
      ? [boardBox.y - boardBox.w * 1.25, boardBox.y - boardBox.w * 0.02]
      : [h * 0.36, h * 0.48];
    return readRegion(img, clampBox(img, w * 0.25, y0, w * 0.75, y1), gold);
  }

  /** Call button: the gold figure in the middle of the bottom action row. */
  function readToCall(img) {
    const {width: w, height: h} = img;
    const box = clampBox(img, w * 0.34, h * 0.885, w * 0.64, h * 0.975);
    const {comps} = colourComponents(img, box, gold);
    return {read: readRegion(img, box, gold), anyInk: comps.some((c) => c.pixels.length >= 4)};
  }

  /** Test for a stack line {x, y} sitting under the hero's hole cards (one card width of slack on each side). */
  function heroTest(hole) {
    if (!hole || hole.length < 2) return () => false;
    const first = hole[0].box, last = hole[hole.length - 1].box;
    const left = first.x - first.w, right = last.x + last.w + last.w;
    return (s) => s.x >= left && s.x <= right && s.y > first.y;
  }

  /**
   * Stacks: every cyan figure on the table. Glyphs on one text line are grouped by proximity and each
   * group is read as a number; groups that do not read as "<digits> BB" (avatars, rings) are ignored.
   * The hero's stack is the one under the hero's cards; if the hero's own figure is unreadable
   * it stays null rather than borrowing an opponent's.
   */
  function readStacks(img, hole) {
    const box = clampBox(img, 0, img.height * 0.25, img.width, img.height);
    const {comps, cw} = colourComponents(img, box, cyan);
    const glyphs = comps.filter((c) => c.pixels.length >= 4).sort((a, b) => a.x0 - b.x0);
    const lines = [];
    for (const g of glyphs) {
      const line = lines.find((l) => Math.abs((l.y0 + l.y1) / 2 - (g.y0 + g.y1) / 2) < 0.6 * (l.y1 - l.y0 + 1) &&
        g.x0 - l.x1 < 1.2 * (l.y1 - l.y0 + 1));
      if (line) {
        line.parts.push(g);
        line.x1 = Math.max(line.x1, g.x1); line.y0 = Math.min(line.y0, g.y0); line.y1 = Math.max(line.y1, g.y1);
      } else lines.push({parts: [g], x0: g.x0, x1: g.x1, y0: g.y0, y1: g.y1});
    }
    const stacks = lines.map((l) => ({amount: readNumber(l.parts, cw), y: box.y0 + l.y1, x: box.x0 + l.x0}))
      .filter((s) => s.amount && s.amount.unit === 'BB' && s.amount.value > 0)
      .sort((a, b) => a.x - b.x);
    const isHero = heroTest(hole);
    return {hero: (stacks.find(isHero) || {}).amount || null,
            others: stacks.filter((s) => !isHero(s)).map((s) => s.amount)};
  }

  /**
   * `{pot, toCall, hero, others}` from a table screenshot and the scanner's `{hole, board}` card lists
   * (the board's first card locates the pot, the hole cards locate the hero's stack). `toCall` is 0 when the call button shows no figure at all but the pot was read (a "Check" button).
   */
  function read(img, {hole, board} = {}) {
    const pot = readPot(img, board && board[0] ? board[0].box : null);
    const call = readToCall(img);
    const stacks = readStacks(img, hole);
    return {
      pot,
      toCall: call.read || (pot && !call.anyInk ? {value: 0, unit: pot.unit} : null),
      hero: stacks.hero,
      others: stacks.others,
    };
  }

  return {read, readRegion, gold, cyan};
});
