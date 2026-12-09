// Frame preparation: cut the window chrome and mirror letterbox bars off a captured window, so the
// scanner (which works in fractions of the screen height) sees only the phone screen.

const crop = (img, {x, y, w, h}) => {
  const data = new Uint8ClampedArray(w * h * 4);
  for (let row = 0; row < h; row++) {
    const from = ((y + row) * img.width + x) * 4;
    data.set(img.data.subarray(from, from + w * 4), row * w * 4);
  }
  return {width: w, height: h, data};
};

/**
 * A line is a bar when almost all of its pixels are pure black (the mirror's letterbox). Only pure black:
 * the poker app's own dark header (about RGB 6-15) must stay, or the scanner's screen fractions shift.
 */
function isBar(img, line, horizontal) {
  const n = horizontal ? img.width : img.height;
  const at = (k) => (horizontal ? line * img.width + k : k * img.width + line) * 4;
  const d = img.data;
  const mid = at(n >> 1); // the line's middle pixel stands for its colour (a corner may be window chrome)
  if (Math.max(d[mid], d[mid + 1], d[mid + 2]) > 3) return false;
  let same = 0;
  for (let k = 0; k < n; k += 2) {
    const i = at(k);
    if (Math.max(d[i], d[i + 1], d[i + 2]) <= 3) same++;
  }
  return same >= 0.97 * Math.ceil(n / 2);
}

/** Extent of the content between uniform bars (black letterbox or a flat title bar) on one axis. */
function contentRange(img, horizontal) {
  const n = horizontal ? img.height : img.width;
  let lo = 0, hi = n;
  while (lo < hi && isBar(img, lo, horizontal)) lo++;
  while (hi > lo && isBar(img, hi - 1, horizontal)) hi--;
  return [lo, hi];
}

/**
 * Crops black bars off all four sides, then `trimTop` more pixels from the top (the title bar, which is
 * not black). Returns the original image when nothing sensible is left.
 */
function prepareFrame(img, {trimTop = 0} = {}) {
  const [y0, y1] = contentRange(img, true);
  const [x0, x1] = contentRange(img, false);
  const top = Math.min(y0 + trimTop, y1 - 1);
  const box = {x: x0, y: top, w: x1 - x0, h: y1 - top};
  if (box.w < img.width * 0.2 || box.h < img.height * 0.2) return img;
  return box.x === 0 && box.y === 0 && box.w === img.width && box.h === img.height ? img : crop(img, box);
}

/** Cheap fingerprint of a frame (sampled pixels) so unchanged frames are not re-scanned. */
function fingerprint(img) {
  let h = 2166136261;
  const step = Math.max(1, Math.floor(img.data.length / 4 / 20000)) * 4;
  for (let i = 0; i < img.data.length; i += step) {
    h = Math.imul(h ^ (img.data[i] >> 2), 16777619);
    h = Math.imul(h ^ (img.data[i + 1] >> 2), 16777619);
    h = Math.imul(h ^ (img.data[i + 2] >> 2), 16777619);
  }
  return `${img.width}x${img.height}:${h >>> 0}`;
}

module.exports = {prepareFrame, fingerprint, crop};
