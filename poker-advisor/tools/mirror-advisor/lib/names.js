// Name reader: the player's name is the small light text just above the stack figure on each seat plate. Two jobs:
//  - `readName`: a crop of that text and a size-independent fingerprint of its shape, so the same player is recognised
//    across frames and window sizes, and a different player in the same seat is noticed;
//  - `sameName`: whether two fingerprints are the same name.
// Fingerprints never claim to be text. Reading the letters is the optional OCR step (ocr.js) on top of the crop.

const GRID_W = 32;     // fingerprint grid: columns across the text's own width
const GRID_H = 6;      // rows across the text's own height
const SAME_BELOW = 0.4; // 1 - correlation below this (same name seen at other sizes: up to 0.21; different names: at least 0.56) is the same name
const MIN_INK = 24;    // fewer light pixels than this: no name read
const BRIGHT = 150;    // text pixels are light with a strong red channel: names are white or gold, the stack figure is cyan (low red)
const PLATE_PER_T = 7.4; // plate width in digit heights (seats.js builds the plate as 2 * 3.7 * digit height)

/** The strip of the frame where a seat's name sits, from its plate (pixels), or null. */
function nameBox(img, plate) {
  const t = (plate.x1 - plate.x0) / PLATE_PER_T;        // digit height of the stack figure
  const stackTop = plate.y1 - 1.5 * t;                  // the plate ends half a digit below the figure
  const box = {x0: Math.round(plate.x0 - 1.2 * t), x1: Math.round(plate.x1 + 1.2 * t), y0: Math.round(stackTop - 1.95 * t), y1: Math.round(stackTop - 0.25 * t)};
  box.x0 = Math.max(0, box.x0); box.y0 = Math.max(0, box.y0); box.x1 = Math.min(img.width, box.x1); box.y1 = Math.min(img.height, box.y1);
  return box.x1 - box.x0 >= 16 && box.y1 - box.y0 >= 6 ? box : null;
}

const isInk = (d, i) => d[i] >= BRIGHT && d[i + 1] >= BRIGHT - 20 && d[i + 2] >= 100;

/** Tight box around the light pixels of `box`, or null with too few. Stray single pixels (avatar edges) are ignored by row/column counts. */
function inkBounds(img, box) {
  const d = img.data;
  const cols = new Array(box.x1 - box.x0).fill(0), rows = new Array(box.y1 - box.y0).fill(0);
  let ink = 0;
  for (let y = box.y0; y < box.y1; y++) {
    for (let x = box.x0; x < box.x1; x++) {
      if (isInk(d, (y * img.width + x) * 4)) { cols[x - box.x0]++; rows[y - box.y0]++; ink++; }
    }
  }
  if (ink < MIN_INK) return null;
  const first = (a) => a.findIndex((n) => n > 0), last = (a) => a.length - 1 - [...a].reverse().findIndex((n) => n > 0);
  return {x0: box.x0 + first(cols), x1: box.x0 + last(cols) + 1, y0: box.y0 + first(rows), y1: box.y0 + last(rows) + 1};
}

/** Ink strength 0..1 of a pixel: how light it is against the dark plate (soft, so resizing the window barely changes it). */
const inkWeight = (d, i) => Math.min(1, Math.max(0, (Math.max(d[i], d[i + 1]) - 70) / 110)) * (d[i] >= 110 ? 1 : 0);

/** Mean ink strength over a GRID_W x GRID_H grid laid on the tight box: the name's shape at any size, as numbers. */
function fingerprint(img, b) {
  const d = img.data, w = b.x1 - b.x0, h = b.y1 - b.y0;
  const cells = [];
  for (let gy = 0; gy < GRID_H; gy++) {
    for (let gx = 0; gx < GRID_W; gx++) {
      const x0 = b.x0 + (gx * w) / GRID_W, x1 = b.x0 + ((gx + 1) * w) / GRID_W, y0 = b.y0 + (gy * h) / GRID_H, y1 = b.y0 + ((gy + 1) * h) / GRID_H;
      let sum = 0, area = 0;
      for (let y = Math.floor(y0); y < Math.ceil(y1) && y < b.y1; y++) {
        for (let x = Math.floor(x0); x < Math.ceil(x1) && x < b.x1; x++) {
          const cover = (Math.min(x + 1, x1) - Math.max(x, x0)) * (Math.min(y + 1, y1) - Math.max(y, y0)); // share of this pixel inside the cell
          sum += cover * inkWeight(d, (y * img.width + x) * 4); area += cover;
        }
      }
      cells.push(area ? sum / area : 0);
    }
  }
  return cells.map((v) => Math.round(v * 99).toString().padStart(2, '0')).join('');
}

/** A copy of the name's pixels with a small margin (for showing it, and for the OCR step). */
function crop(img, b, margin = 3) {
  const x0 = Math.max(0, b.x0 - margin), x1 = Math.min(img.width, b.x1 + margin), y0 = Math.max(0, b.y0 - margin), y1 = Math.min(img.height, b.y1 + margin);
  const data = new Uint8ClampedArray((x1 - x0) * (y1 - y0) * 4);
  for (let y = y0; y < y1; y++) data.set(img.data.subarray((y * img.width + x0) * 4, (y * img.width + x1) * 4), (y - y0) * (x1 - x0) * 4);
  return {width: x1 - x0, height: y1 - y0, data};
}

/** `{sig, image}` for the name above this seat's stack, or null when no name text is found (hidden, covered, an empty seat). */
function readName(img, seat) {
  if (!seat.plate) return null;
  const box = nameBox(img, seat.plate);
  const b = box && inkBounds(img, box);
  if (!b || b.x1 - b.x0 < 12 || b.y1 - b.y0 < 4) return null;
  return {sig: fingerprint(img, b), image: crop(img, b)};
}

const values = (sig) => { const v = []; for (let i = 0; i < sig.length; i += 2) v.push(+sig.slice(i, i + 2)); return v; };

/** 1 - correlation of two fingerprints (0 = same shape, about 1 = unrelated; 1 when either is missing). */
function distance(a, b) {
  if (!a || !b || a.length !== b.length) return 1;
  const x = values(a), y = values(b), n = x.length;
  const mx = x.reduce((s, v) => s + v, 0) / n, my = y.reduce((s, v) => s + v, 0) / n;
  let sxy = 0, sxx = 0, syy = 0;
  for (let i = 0; i < n; i++) { sxy += (x[i] - mx) * (y[i] - my); sxx += (x[i] - mx) ** 2; syy += (y[i] - my) ** 2; }
  return sxx && syy ? Math.max(0, 1 - sxy / Math.sqrt(sxx * syy)) : 1;
}

const sameName = (a, b) => distance(a, b) < SAME_BELOW;

module.exports = {readName, sameName, distance, nameBox, SAME_BELOW};
