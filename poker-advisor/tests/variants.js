// Pixel-level variants of a fixture screenshot, to check the scanner reads the right card or nothing.

function mapPixels(img, fn) {
  const data = new Uint8ClampedArray(img.data);
  for (let i = 0; i < data.length; i += 4) {
    const [r, g, b] = fn(data[i], data[i + 1], data[i + 2]);
    data[i] = r; data[i + 1] = g; data[i + 2] = b;
  }
  return {width: img.width, height: img.height, data};
}

/** Blend each pixel towards `to` by how much it is of the `from` hue family (`test` returns 0..1). */
const recolour = (img, test, to) => mapPixels(img, (r, g, b) => {
  const k = test(r, g, b);
  if (!k) return [r, g, b];
  const lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  return [
    Math.round(r * (1 - k) + to[0] * (1 - lum * 0.3) * k),
    Math.round(g * (1 - k) + to[1] * (1 - lum * 0.3) * k),
    Math.round(b * (1 - k) + to[2] * (1 - lum * 0.3) * k),
  ];
});

const sat = (r, g, b) => Math.max(r, g, b) - Math.min(r, g, b);
const isBlack = (r, g, b) => (sat(r, g, b) < 30 && Math.max(r, g, b) < 120 ? 1 : 0);
const isGreen = (r, g, b) => (g > r + 40 && g > b + 40 && r + b < 260 ? 1 : 0);
const isBlue = (r, g, b) => (b > r + 60 && b > g + 30 ? 1 : 0);

/** Box-filter downscale by `f` (0 < f < 1). */
function downscale(img, f) {
  const width = Math.round(img.width * f), height = Math.round(img.height * f);
  const data = new Uint8ClampedArray(width * height * 4);
  for (let y = 0; y < height; y++) {
    const sy0 = Math.floor(y / f), sy1 = Math.max(sy0 + 1, Math.floor((y + 1) / f));
    for (let x = 0; x < width; x++) {
      const sx0 = Math.floor(x / f), sx1 = Math.max(sx0 + 1, Math.floor((x + 1) / f));
      const acc = [0, 0, 0];
      for (let sy = sy0; sy < sy1; sy++) {
        for (let sx = sx0; sx < sx1; sx++) {
          const i = (sy * img.width + sx) * 4;
          acc[0] += img.data[i]; acc[1] += img.data[i + 1]; acc[2] += img.data[i + 2];
        }
      }
      const n = (sy1 - sy0) * (sx1 - sx0), o = (y * width + x) * 4;
      data[o] = acc[0] / n; data[o + 1] = acc[1] / n; data[o + 2] = acc[2] / n; data[o + 3] = 255;
    }
  }
  return {width, height, data};
}

/** Copies a w x h block from (sx, sy) to (dx, dy). */
function copyBlock(img, sx, sy, w, h, dx, dy) {
  const data = new Uint8ClampedArray(img.data);
  for (let y = 0; y < h; y++) {
    const s = ((sy + y) * img.width + sx) * 4, d = ((dy + y) * img.width + dx) * 4;
    data.set(img.data.subarray(s, s + w * 4), d);
  }
  return {width: img.width, height: img.height, data};
}

module.exports = {
  navySpades: (img) => recolour(img, isBlack, [25, 35, 80]),
  twoColour: (img) => recolour(recolour(img, isGreen, [20, 20, 20]), isBlue, [210, 30, 30]),
  dim: (img, f) => mapPixels(img, (r, g, b) => [r * f, g * f, b * f]),
  downscale,
  copyBlock,
};
