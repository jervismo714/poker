/*
 * Screenshot scanner: finds the hole and board cards on a poker-table
 * screenshot and reads each card's rank and suit from its top-left corner.
 *
 * Input is an RGBA image `{width, height, data}` (canvas ImageData or any
 * object of that shape). Each card comes back as `{box, rank, suit}`, where
 * rank is one of 'AKQJT98765432' and suit one of 'cdhs', or null when that
 * part could not be read with confidence.
 *
 * Ranks are matched against glyph templates (src/scan-templates.js).
 * Suits use colour first (four-colour decks: green clubs, blue diamonds) and
 * the corner pip's shape to split red and black suits on two-colour decks.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./scan-templates.js'));
  else root.PokerScanner = factory(root.PokerScanTemplates);
})(typeof self !== 'undefined' ? self : this, function (TEMPLATES) {
  'use strict';

  // A rank is accepted on a strong match, or on a weaker match far ahead of every other rank (a
  // typeface unlike the templates, such as ClubGG's slanted "10": score 0.63, lead 0.35, 46 px tall).
  // The weak rule only applies to large, solid glyphs: on small glyphs (low-res or downscaled
  // screenshots) and hairline or fragment glyphs, wrong matches led by up to 0.4 in a 27-font probe.
  // Below 8 px nothing is read. Thresholds and probe: SCANNER.md.
  const RANK_ACCEPT = [
    {score: 0.75, margin: 0.08, minPx: 8, minAspect: 0, minFill: 0},
    {score: 0.5, margin: 0.2, minPx: 20, minAspect: 0.3, minFill: 0.25},
  ];
  const SUIT_MIN_SCORE = 0.75;
  const SUIT_MIN_MARGIN = 0.06;
  // A read that passed the gates above but not these is "shaky": kept, and shown amber so it gets a glance.
  const SOLID_RANK = {score: 0.85, margin: 0.1};
  const SOLID_SUIT = {score: 0.85, margin: 0.07};
  // Suits each ink colour can be. Shape must agree, so a skin with navy spades or teal clubs reads
  // as unknown rather than as the wrong suit.
  const COLOUR_SUITS = {green: ['c'], blue: ['d'], red: ['h', 'd'], black: ['s', 'c']};

  // Card face vs ink. Anti-aliased edge pixels fall in neither class, which keeps glyphs from
  // touching the card edge and stops felt from bleeding into glyph components.
  const isWhite = (d, i) => d[i] > 190 && d[i + 1] > 190 && d[i + 2] > 190;

  function isInk(d, i) {
    const r = d[i], g = d[i + 1], b = d[i + 2];
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b);
    return mx - mn > 60 || 0.299 * r + 0.587 * g + 0.114 * b < 140;
  }

  // --- Card location -------------------------------------------------------

  /**
   * White runs on row y. A run cut by a hairline of ink (the tip of a big pip grazing the row) is
   * joined back up. The light grey shadow edge of an overlapping card, and the felt between cards,
   * are not ink of that kind, so those still split runs.
   */
  function whiteRuns(data, w, y) {
    const maxGap = Math.max(2, Math.round(w * 0.003));
    const pipInk = (x) => {
      const i = (y * w + x) * 4, r = data[i], g = data[i + 1], b = data[i + 2];
      return Math.max(r, g, b) - Math.min(r, g, b) > 40 || 0.299 * r + 0.587 * g + 0.114 * b < 110;
    };
    const runs = [];
    let start = -1;
    for (let x = 0; x <= w; x++) {
      const lit = x < w && isWhite(data, (y * w + x) * 4);
      if (lit && start < 0) start = x;
      if (!lit && start >= 0) {
        const prev = runs[runs.length - 1];
        const gapStart = prev ? prev.x + prev.w : 0;
        let hairline = false;
        if (prev && start - gapStart <= maxGap) for (let gx = gapStart; gx < start; gx++) hairline ||= pipInk(gx);
        if (hairline) prev.w = x - prev.x;
        else runs.push({x: start, w: x - start, y});
        start = -1;
      }
    }
    return runs;
  }

  /**
   * White card-width runs on one row in [fromFrac, toFrac) of the height: minN..maxN runs of similar
   * width, each starting within one card width of the previous. Rows through the cards' big centre pips
   * split a card in two, so the run count is chosen by vote: the count most rows agree on wins (ties go
   * to the fewer runs).
   */
  function findCardRuns(img, fromFrac, toFrac, minN, maxN) {
    const {width: w, height: h, data} = img;
    const step = Math.max(1, Math.round(h / 400));
    const byCount = new Map(); // run count -> {rows, best, bestWhite}
    for (let y = Math.round(h * fromFrac); y < h * toFrac; y += step) {
      const runs = whiteRuns(data, w, y).filter((r) => r.w > w * 0.03 && r.w < w * 0.14);
      if (runs.length < minN || runs.length > maxN) continue;
      const avg = runs.reduce((a, r) => a + r.w, 0) / runs.length;
      if (!runs.every((r) => Math.abs(r.w - avg) < avg * 0.35)) continue;
      if (!runs.every((r, i) => i === 0 || r.x - (runs[i - 1].x + runs[i - 1].w) < avg)) continue;
      const white = runs.reduce((a, r) => a + r.w, 0);
      const slot = byCount.get(runs.length) || {rows: 0, best: [], bestWhite: 0};
      slot.rows++;
      // On the board, moving below a centre pip can block cardBox's climb to the top.
      // Keep the earlier board row if it has at least 95% as much white.
      const threshold = runs.length >= 3 ? 0.95 : 1;
      if (white * threshold > slot.bestWhite) { slot.best = runs; slot.bestWhite = white; }
      byCount.set(runs.length, slot);
    }
    const winner = [...byCount.entries()].sort((a, b) => b[1].rows - a[1].rows || a[0] - b[0])[0];
    return winner ? winner[1].best : [];
  }

  /**
   * Card top and left edge for a run. The top is found by climbing the run's middle column through
   * white, skipping gaps shorter than a fifth of the card width (glyphs, pips), so white UI further
   * up is not joined on. The left edge is the start of the white span just under the top edge, where
   * no glyph interrupts it; it may not pass the previous card's run (overlapping hole cards).
   */
  function cardBox(img, run, leftLimit) {
    const {width: w, data} = img;
    const white = (x, y) => isWhite(data, (y * w + x) * 4);
    const cx = run.x + (run.w >> 1);
    const maxGap = Math.max(2, Math.round(run.w * 0.2));
    let top = run.y;
    for (let y = run.y - 1, gap = 0; y >= 0 && gap <= maxGap; y--) {
      if (white(cx, y)) { top = y; gap = 0; } else gap++;
    }
    let left = run.x;
    // Two probe rows: on a tilted card the lower one can hit the top of the rank glyph and stop short.
    for (const f of [0.03, 0.06]) {
      const probeY = Math.min(img.height - 1, top + Math.max(1, Math.round(run.w * f)));
      if (!white(cx, probeY)) continue;
      let x = cx;
      while (x - 1 > leftLimit && white(x - 1, probeY)) x--;
      left = Math.min(left, x);
    }
    return {x: left, y: top, w: run.x + run.w - left};
  }

  // --- Glyph segmentation --------------------------------------------------

  /**
   * Connected ink components inside a crop. Components touching the crop border are dropped:
   * felt, card edges and the big centre pip.
   */
  function inkComponents(img, x0, y0, x1, y1) {
    const {width: w, data} = img;
    const cw = x1 - x0, ch = y1 - y0;
    const label = new Int32Array(cw * ch).fill(-1);
    const comps = [];
    const stack = [];
    for (let sy = 0; sy < ch; sy++) {
      for (let sx = 0; sx < cw; sx++) {
        const s = sy * cw + sx;
        if (label[s] !== -1) continue;
        if (!isInk(data, ((y0 + sy) * w + x0 + sx) * 4)) { label[s] = -2; continue; }
        const comp = {id: comps.length, x0: sx, y0: sy, x1: sx, y1: sy, n: 0, edge: false, pixels: []};
        comps.push(comp);
        label[s] = comp.id;
        stack.push(s);
        while (stack.length) {
          const p = stack.pop();
          const px = p % cw, py = (p - px) / cw;
          comp.pixels.push(p);
          comp.n++;
          if (px < comp.x0) comp.x0 = px; if (px > comp.x1) comp.x1 = px;
          if (py < comp.y0) comp.y0 = py; if (py > comp.y1) comp.y1 = py;
          if (px === 0 || py === 0 || px === cw - 1 || py === ch - 1) comp.edge = true;
          for (const [nx, ny] of [[px - 1, py], [px + 1, py], [px, py - 1], [px, py + 1]]) {
            if (nx < 0 || ny < 0 || nx >= cw || ny >= ch) continue;
            const q = ny * cw + nx;
            if (label[q] !== -1) continue;
            if (isInk(data, ((y0 + ny) * w + x0 + nx) * 4)) { label[q] = comp.id; stack.push(q); }
            else label[q] = -2;
          }
        }
      }
    }
    return {comps: comps.filter((c) => !c.edge), cw, ch};
  }

  const overlap = (a0, a1, b0, b1) => Math.max(0, Math.min(a1, b1) - Math.max(a0, b0) + 1);

  function mergeGlyph(parts) {
    return {
      x0: Math.min(...parts.map((c) => c.x0)), y0: Math.min(...parts.map((c) => c.y0)),
      x1: Math.max(...parts.map((c) => c.x1)), y1: Math.max(...parts.map((c) => c.y1)),
      pixels: parts.flatMap((c) => c.pixels),
    };
  }

  /**
   * Splits the corner into the rank glyph (topmost, plus side-by-side parts such as the "1" of
   * "10") and the suit pip under it.
   */
  function cornerGlyphs(comps, cardW) {
    const minPixels = Math.max(6, (cardW * 0.025) ** 2);
    const big = comps.filter((c) => c.n >= minPixels).sort((a, b) => a.y0 - b.y0);
    if (!big.length) return null;
    const head = big[0];
    const headH = head.y1 - head.y0 + 1;
    const rankParts = big.filter((c) =>
      overlap(c.y0, c.y1, head.y0, head.y1) >= 0.5 * Math.min(headH, c.y1 - c.y0 + 1) &&
      Math.max(0, c.x0 - head.x1, head.x0 - c.x1) < cardW * 0.15);
    const rank = mergeGlyph(rankParts);
    const pip = big.find((c) => !rankParts.includes(c) && c.y0 > rank.y1 - 2 &&
      overlap(c.x0, c.x1, rank.x0 - cardW * 0.05, rank.x1 + cardW * 0.05) > 0);
    if (!pip) return {rank, pip: null};
    // A thin club stem can come apart from the pip after anti-aliasing: take back any small piece
    // that sits inside the pip's columns and touches or nearly touches it from below.
    const stems = comps.filter((c) => c !== pip && !rankParts.includes(c) && c.n < pip.n &&
      c.x0 >= pip.x0 && c.x1 <= pip.x1 && c.y0 >= pip.y0 && c.y0 - pip.y1 <= cardW * 0.04);
    return {rank, pip: stems.length ? mergeGlyph([pip, ...stems]) : pip};
  }

  // --- Classification ------------------------------------------------------

  /**
   * Glyph mask cropped to its bounding box and area-averaged onto the template grid
   * (see tools/make_scan_templates.py).
   */
  function normalizeGlyph(glyph, cw, dims = {gridW: TEMPLATES.gridW, gridH: TEMPLATES.gridH}) {
    const {gridW: GW, gridH: GH} = dims;
    const gw = glyph.x1 - glyph.x0 + 1, gh = glyph.y1 - glyph.y0 + 1;
    const grid = new Float64Array(GW * GH);
    for (const p of glyph.pixels) {
      const px = p % cw - glyph.x0, py = Math.floor(p / cw) - glyph.y0;
      // Spread each pixel over the grid cells it overlaps.
      const gx0 = px * GW / gw, gx1 = (px + 1) * GW / gw;
      const gy0 = py * GH / gh, gy1 = (py + 1) * GH / gh;
      for (let gy = Math.floor(gy0); gy < Math.min(GH, Math.ceil(gy1)); gy++) {
        const fy = Math.min(gy + 1, gy1) - Math.max(gy, gy0);
        for (let gx = Math.floor(gx0); gx < Math.min(GW, Math.ceil(gx1)); gx++) {
          grid[gy * GW + gx] += fy * (Math.min(gx + 1, gx1) - Math.max(gx, gx0));
        }
      }
    }
    return grid;
  }

  function correlation(a, b) {
    const n = a.length;
    let ma = 0, mb = 0;
    for (let i = 0; i < n; i++) { ma += a[i]; mb += b[i]; }
    ma /= n; mb /= n;
    let sab = 0, saa = 0, sbb = 0;
    for (let i = 0; i < n; i++) {
      const da = a[i] - ma, db = b[i] - mb;
      sab += da * db; saa += da * da; sbb += db * db;
    }
    return saa && sbb ? sab / Math.sqrt(saa * sbb) : 0;
  }

  const decoded = new Map();
  function templateGrids(kind) {
    if (!decoded.has(kind)) {
      decoded.set(kind, TEMPLATES[kind].map(([label, hex]) =>
        [label, Float64Array.from(hex, (ch) => parseInt(ch, 16) / 15)]));
    }
    return decoded.get(kind);
  }

  /** Best score per label, sorted descending: [[label, score], ...]. */
  function matchGlyph(grid, kind, allowed) {
    const best = {};
    for (const [label, tpl] of templateGrids(kind)) {
      if (allowed && !allowed.includes(label)) continue;
      const s = correlation(grid, tpl);
      if (!(label in best) || s > best[label]) best[label] = s;
    }
    return Object.entries(best).sort((a, b) => b[1] - a[1]);
  }

  function readRank(glyph, cw) {
    const [[label, score], [, second] = [null, 0]] = matchGlyph(normalizeGlyph(glyph, cw), 'ranks');
    const height = glyph.y1 - glyph.y0 + 1, width = glyph.x1 - glyph.x0 + 1;
    const fill = glyph.pixels.length / (height * width);
    const ok = (t) => score >= t.score && score - second >= t.margin &&
      height >= t.minPx && width >= t.minAspect * height && fill >= t.minFill;
    if (!RANK_ACCEPT.some(ok)) return null;
    return {label, shaky: score < SOLID_RANK.score || score - second < SOLID_RANK.margin};
  }

  /** Dominant ink colour of the corner glyphs: 'green' | 'blue' | 'red' | 'black'. */
  function inkColour(img, x0, y0, cw, glyphs) {
    const {width: w, data} = img;
    const counts = {green: 0, blue: 0, red: 0, black: 0};
    for (const g of glyphs) {
      for (const p of g.pixels) {
        const i = ((y0 + Math.floor(p / cw)) * w + x0 + p % cw) * 4;
        const r = data[i], gr = data[i + 1], b = data[i + 2];
        const mx = Math.max(r, gr, b);
        if (mx - Math.min(r, gr, b) < 0.35 * mx || mx < 100) counts.black++;
        else if (r === mx) counts.red++;
        else if (gr === mx) counts.green++;
        else counts.blue++;
      }
    }
    return Object.entries(counts).sort((a, b) => b[1] - a[1])[0][0];
  }

  /** Corner-pip shape decides the suit; the ink colour only says which suits are possible. */
  function readSuit(colour, pip, cw) {
    if (!pip) return null;
    const ranked = matchGlyph(normalizeGlyph(pip, cw), 'suits');
    const [best, score] = ranked[0];
    const allowed = COLOUR_SUITS[colour];
    if (!allowed.includes(best) || score < SUIT_MIN_SCORE) return null;
    const rival = ranked.find(([label]) => label !== best && allowed.includes(label));
    if (rival && score - rival[1] < SUIT_MIN_MARGIN) return null;
    return {label: best, shaky: score < SOLID_SUIT.score || (rival && score - rival[1] < SOLID_SUIT.margin)};
  }

  function readCard(img, box) {
    const x0 = Math.max(0, box.x - 1);
    const y0 = Math.max(0, box.y - Math.round(box.w * 0.05));
    const x1 = Math.min(img.width, box.x + Math.round(box.w * 0.7));
    const y1 = Math.min(img.height, box.y + Math.round(box.w * 1.25));
    const {comps, cw} = inkComponents(img, x0, y0, x1, y1);
    const glyphs = cornerGlyphs(comps, box.w);
    if (!glyphs) return {box, rank: null, suit: null};
    const colour = inkColour(img, x0, y0, cw, [glyphs.rank, glyphs.pip].filter(Boolean));
    const rank = readRank(glyphs.rank, cw), suit = readSuit(colour, glyphs.pip, cw);
    return {box, rank: rank && rank.label, suit: suit && suit.label, shaky: Boolean((rank && rank.shaky) || (suit && suit.shaky))};
  }

  // --- Entry point ---------------------------------------------------------

  function readCards(img, fromFrac, toFrac, minN, maxN) {
    return findCardRuns(img, fromFrac, toFrac, minN, maxN)
      .map((run, i, runs) => readCard(img, cardBox(img, run, i ? runs[i - 1].x + runs[i - 1].w : -1)));
  }

  /** Two cards read as the same card cannot both be right: mark both unread and flag them. */
  function flagDuplicates(cards) {
    const seen = new Map();
    for (const card of cards) {
      if (!card.rank || !card.suit) continue;
      const key = card.rank + card.suit;
      if (seen.has(key)) for (const c of [seen.get(key), card]) c.duplicate = true;
      else seen.set(key, card);
    }
    for (const card of cards) if (card.duplicate) card.rank = card.suit = null;
    return cards;
  }

  /**
   * Reads `{hole, board}` card lists from a table screenshot. Assumes a portrait mobile layout:
   * board in the middle of the screen, the hero's hand lower down.
   */
  function scan(img) {
    const hole = readCards(img, 0.65, 0.9, 2, 2);
    const board = readCards(img, 0.3, 0.65, 3, 5);
    flagDuplicates([...hole, ...board]);
    return {hole, board};
  }

  const normalizeWord = (glyph, cw) =>
    normalizeGlyph(glyph, cw, {gridW: TEMPLATES.wordGridW, gridH: TEMPLATES.wordGridH});

  return {scan, readCard, readCards, flagDuplicates, normalizeGlyph, normalizeWord, matchGlyph};
});
