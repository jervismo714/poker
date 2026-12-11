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
  // Softer, smaller mirror frames score the right digit 0.73-0.80; accept that only with a clearly wider
  // margin over the runner-up and on glyphs tall enough to be trusted.
  const DIGIT_SOFT_MIN_SCORE = 0.7;
  const DIGIT_SOFT_MIN_MARGIN = 0.1;
  const DIGIT_SOFT_MIN_HEIGHT = 14; // px; on smaller glyphs it misread ClubGG 100.5 as 1005 (PR #32 review)
  const WORD_MIN_SCORE = 0.65;
  const WORD_MIN_MARGIN = 0.15; // words differ a lot, so a wide margin is cheap
  const MAX_DIGITS = 7;

  const gold = (r, g, b) => r > 200 && g > 150 && b < 140 && r - b > 90;
  const white = (r, g, b) => r > 200 && g > 200 && b > 200;
  const cyan = (r, g, b) => b > 170 && g > 150 && r < 150 && b - r > 80;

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

  /** `{label, score}`; label is null when the match is not confident enough. */
  function readDigit(comp, cw) {
    const [[label, score], [, second] = [null, 0]] =
      Scanner.matchGlyph(Scanner.normalizeGlyph(comp, cw), 'digits');
    const margin = score - second;
    const sure = (score >= DIGIT_MIN_SCORE && margin >= DIGIT_MIN_MARGIN) ||
      (score >= DIGIT_SOFT_MIN_SCORE && margin >= DIGIT_SOFT_MIN_MARGIN && height(comp) >= DIGIT_SOFT_MIN_HEIGHT);
    return {label: sure ? label : null, score};
  }

  /** Cuts a blob into k parts at the thinnest ink columns near equal spacing. */
  function cutInto(comp, cw, k, digitWidth) {
    const w = width(comp);
    const cols = new Array(w).fill(0);
    for (const p of comp.pixels) cols[(p % cw) - comp.x0]++;
    const slack = Math.max(1, Math.round(digitWidth * 0.25));
    const cuts = [0];
    for (let i = 1; i < k; i++) {
      const mid = Math.round((i * w) / k);
      let best = mid;
      for (let x = Math.max(1, mid - slack); x <= Math.min(w - 1, mid + slack); x++) if (cols[x] < cols[best]) best = x;
      cuts.push(best);
    }
    cuts.push(w);
    return cuts.slice(1).map((end, i) => {
      const pixels = comp.pixels.filter((p) => { const x = (p % cw) - comp.x0; return x >= cuts[i] && x < end; });
      const ys = pixels.map((p) => Math.floor(p / cw));
      return {x0: comp.x0 + cuts[i], x1: comp.x0 + end - 1, y0: Math.min(...ys), y1: Math.max(...ys), pixels};
    });
  }

  /**
   * Splits a blob of touching digits ("00" in a blurry "100"). The digit count is not guessed from the
   * width: every plausible count is tried and the cut whose parts all match digit templates best wins.
   */
  function splitTouching(comp, cw, tall) {
    const w = width(comp);
    let best = null;
    for (let k = Math.max(2, Math.round(w / (0.8 * tall))); k <= Math.min(MAX_DIGITS, Math.round(w / (0.4 * tall))); k++) {
      const parts = cutInto(comp, cw, k, w / k);
      const reads = parts.map((c) => readDigit(c, cw));
      if (reads.some((r) => r.label === null)) continue;
      const score = reads.reduce((sum, r) => sum + r.score, 0) / k;
      if (!best || score > best.score) best = {parts, score};
    }
    return best && best.parts;
  }

  /** Digit components left to right, touching digits cut apart; null when a wide blob cannot be cut. */
  function digitComponents(comps, cw, tall) {
    const out = [];
    for (const c of comps.filter((c) => height(c) >= 0.88 * tall).sort((a, b) => a.x0 - b.x0)) {
      if (width(c) <= 0.9 * tall) { out.push(c); continue; }
      const parts = splitTouching(c, cw, tall);
      if (!parts) return null;
      out.push(...parts);
    }
    return out;
  }

  /**
   * Digits and separators -> number. A "." or "," followed by exactly three digits after a non-zero integer
   * part is a thousands separator ("1.000" is a thousand, never one); followed by one or two digits (or
   * after a leading zero) it is a decimal point. Anything else is unsure: null.
   */
  function parseAmount(groups) {
    if (groups.length === 1) return Number(groups[0]);
    const [head, ...tail] = groups;
    const grouped = tail.every((g) => g.length === 3);
    if (grouped && head !== '0' && head.length <= 3) return Number(groups.join(''));
    if (tail.length === 1 && tail[0].length <= 2) return Number(`${head}.${tail[0]}`);
    if (tail.length === 1 && head === '0' && tail[0].length <= 4) return Number(`${head}.${tail[0]}`);
    return null;
  }

  /** True when the glyph is a clear "B" (the unit's letter) and not a digit. */
  function isUnitB(comp, cw) {
    const [[label, score], [, second] = [null, 0]] = Scanner.matchGlyph(Scanner.normalizeGlyph(comp, cw), 'label');
    return label === 'B' && score >= 0.7 && score - second >= 0.08;
  }

  /**
   * Reads one line of coloured text such as "6.5 BB" from its glyph components. Returns
   * `{value, unit}` or null when there are no digits or one of them is unsure.
   */
  function readNumber(comps, cw) {
    const tall = Math.max(...comps.map(height));
    const digits = digitComponents(comps, cw, tall);
    if (!digits || !digits.length || digits.length > MAX_DIGITS || tall < 8) return null;
    // The "BB" unit is a size or two shorter than the digits; on a small mirror frame it can reach the digit height cut.
    const units = [];
    while (digits.length > 1 && units.length < 2 && isUnitB(digits[digits.length - 1], cw)) units.unshift(digits.pop());
    if (isUnitB(digits[digits.length - 1], cw)) return null; // only the unit's letters are left: no number
    const baseline = Math.max(...digits.map((c) => c.y1));
    const rest = [...comps.filter((c) => height(c) < 0.88 * tall), ...units];
    const rightEdge = digits[digits.length - 1].x1;
    // Between two digits there is nothing, or exactly one separator: a small mark sitting on the baseline
    // (a comma's tail may hang below it). Any other mark means the line is not understood: never join around it.
    const isSeparator = (c) => height(c) < 0.55 * tall && width(c) < 0.35 * tall &&
      c.y1 >= baseline - 0.1 * tall && c.y1 <= baseline + 0.3 * tall;
    const gapMarks = (a, b) => rest.filter((c) => c.x0 >= a.x1 - 1 && c.x1 <= b.x0 + 1);
    const groups = [''];
    for (let i = 0; i < digits.length; i++) {
      const d = readDigit(digits[i], cw).label;
      if (d === null) return null;
      const marks = i ? gapMarks(digits[i - 1], digits[i]) : [];
      if (marks.length > 1 || (marks.length === 1 && !isSeparator(marks[0]))) return null;
      if (marks.length) groups.push('');
      groups[groups.length - 1] += d;
    }
    const value = parseAmount(groups);
    if (value === null) return null;
    const unit = rest.some((c) => c.x0 > rightEdge && height(c) >= 0.45 * tall) ? 'BB' : 'chips';
    return {value, unit};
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

  /** The white label on the call button, matched against action words: 'Check', 'Call', ... or null. */
  function readButtonWord(img, box) {
    const {comps, cw} = colourComponents(img, box, white);
    const glyphs = comps.filter((c) => c.pixels.length >= 4);
    if (glyphs.length < 3) return null;
    const word = {
      x0: Math.min(...glyphs.map((c) => c.x0)), x1: Math.max(...glyphs.map((c) => c.x1)),
      y0: Math.min(...glyphs.map((c) => c.y0)), y1: Math.max(...glyphs.map((c) => c.y1)),
      pixels: glyphs.flatMap((c) => c.pixels),
    };
    const aspect = width(word) / height(word);
    if (aspect < 2 || aspect > 8 || height(word) < img.height * 0.008) return null;
    const [[label, score], [, second] = [null, 0]] =
      Scanner.matchGlyph(Scanner.normalizeWord(word, cw), 'words');
    return score >= WORD_MIN_SCORE && score - second >= WORD_MIN_MARGIN ? label : null;
  }

  /**
   * Call button: the gold figure in the middle of the bottom action row. "No bet" needs a positive
   * signal, the word "Check" on the button; a missing figure alone (not your turn, an unfamiliar layout)
   * leaves the amount unknown.
   */
  function readToCall(img) {
    const {width: w, height: h} = img;
    const box = clampBox(img, w * 0.34, h * 0.885, w * 0.64, h * 0.975);
    const {comps} = colourComponents(img, box, gold);
    // A sliver cut off by the box's left edge is the table rail, not a figure (a call amount is centred).
    const anyGold = comps.some((c) => c.pixels.length >= 4 && c.x0 > 0);
    return {read: readRegion(img, box, gold), isCheck: !anyGold && readButtonWord(img, box) === 'Check'};
  }

  /** Test for a stack line {x, y} sitting under the hero's hole cards (one card width of slack on each side). */
  function heroTest(hole) {
    if (!hole || hole.length < 2) return () => false;
    const first = hole[0].box, last = hole[hole.length - 1].box;
    const left = first.x - first.w, right = last.x + last.w + last.w;
    return (s) => s.x >= left && s.x <= right && s.y > first.y;
  }

  /** Glyphs of one colour grouped into text lines by proximity: `{lines: [{parts, x0, x1, y0, y1}], cw, box}` (crop coordinates). */
  function textLines(img, box, inkColour, maxHeight = Infinity) {
    const {comps, cw} = colourComponents(img, box, inkColour);
    const glyphs = comps.filter((c) => c.pixels.length >= 4 && height(c) <= maxHeight).sort((a, b) => a.x0 - b.x0);
    const lines = [];
    for (const g of glyphs) {
      const line = lines.find((l) => Math.abs((l.y0 + l.y1) / 2 - (g.y0 + g.y1) / 2) < 0.6 * (l.y1 - l.y0 + 1) &&
        g.x0 - l.x1 < 1.2 * (l.y1 - l.y0 + 1));
      if (line) {
        line.parts.push(g);
        line.x1 = Math.max(line.x1, g.x1); line.y0 = Math.min(line.y0, g.y0); line.y1 = Math.max(line.y1, g.y1);
      } else lines.push({parts: [g], x0: g.x0, x1: g.x1, y0: g.y0, y1: g.y1});
    }
    return {lines, cw, box};
  }

  /**
   * Every cyan "<digits> BB" figure on the table, left to right: `{amount, box}` with the figure's box in image
   * pixels. Groups that do not read as a stack (avatars, rings) are ignored.
   */
  function stackLines(img, top = 0.25, {chips = false} = {}) {
    const {lines, cw, box} = textLines(img, clampBox(img, 0, img.height * top, img.width, img.height), cyan);
    return lines.map((l) => ({amount: readNumber(l.parts, cw), box: {x0: box.x0 + l.x0, y0: box.y0 + l.y0, x1: box.x0 + l.x1, y1: box.y0 + l.y1}}))
      // "0 BB" is a real stack (an all-in player); a bare 0 in chips mode is noise.
      .filter((s) => s.amount && ((s.amount.unit === 'BB' && s.amount.value >= 0) || (chips && s.amount.value > 0)));
  }

  /**
   * Stacks: the hero's is the one under the hero's cards; if the hero's own figure is unreadable
   * it stays null rather than borrowing an opponent's.
   */
  function readStacks(img, hole, chips = false) {
    const stacks = stackLines(img, 0.25, {chips}).map((s) => ({amount: s.amount, y: s.box.y1, x: s.box.x0}));
    const isHero = heroTest(hole);
    return {hero: (stacks.find(isHero) || {}).amount || null,
            others: stacks.filter((s) => !isHero(s)).map((s) => s.amount)};
  }

  /**
   * `{pot, toCall, hero, others}` from a table screenshot and the scanner's `{hole, board}` card lists
   * (the board's first card locates the pot, the hole cards locate the hero's stack). `toCall` is 0 only when the call button is positively labelled "Check".
   */
  function read(img, {hole, board} = {}, {chipStacks = false} = {}) {
    const pot = readPot(img, board && board[0] ? board[0].box : null);
    const call = readToCall(img);
    const stacks = readStacks(img, hole, chipStacks); // chipStacks: the caller knows the table counts in chips and will convert
    // Chip-denominated table ("196" instead of "98 BB"): nothing can be put in big blinds without the blinds.
    const chips = [pot, call.read].some((a) => a && a.unit === 'chips') ||
      (!stacks.hero && !stacks.others.length && stackLines(img, 0.25, {chips: true}).length > 0);
    return {
      ...(chips ? {chips} : {}),
      pot,
      toCall: call.read || (call.isCheck ? {value: 0, unit: pot ? pot.unit : 'BB'} : null),
      hero: stacks.hero,
      others: stacks.others,
    };
  }

  return {read, readRegion, readDigit, gold, cyan, white, textLines, stackLines, colourComponents, clampBox};
});
