// Minimal PNG decoder (Node only, not inlined into the page): 8-bit RGB/RGBA, non-interlaced. Used by the mirror helper and the tests.
const zlib = require('zlib');

const paeth = (a, b, c) => {
  const p = a + b - c, pa = Math.abs(p - a), pb = Math.abs(p - b), pc = Math.abs(p - c);
  return pa <= pb && pa <= pc ? a : pb <= pc ? b : c;
};

function decodePngBuffer(buf) {
  let width = 0, height = 0, colorType = 0;
  const idat = [];
  for (let off = 8; off < buf.length;) {
    const len = buf.readUInt32BE(off);
    const type = buf.toString('ascii', off + 4, off + 8);
    const body = buf.subarray(off + 8, off + 8 + len);
    if (type === 'IHDR') {
      width = body.readUInt32BE(0); height = body.readUInt32BE(4); colorType = body[9];
      if (body[8] !== 8 || body[12] !== 0 || (colorType !== 2 && colorType !== 6)) throw new Error('unsupported PNG (need 8-bit RGB/RGBA, not interlaced)');
    } else if (type === 'IDAT') idat.push(body);
    off += 12 + len;
  }
  if (!width || !idat.length) throw new Error('not a PNG');
  const bpp = colorType === 6 ? 4 : 3;
  const raw = zlib.inflateSync(Buffer.concat(idat));
  const stride = width * bpp;
  if (raw.length !== (stride + 1) * height) throw new Error('invalid PNG scanline length');
  const px = Buffer.alloc(stride * height);
  for (let y = 0; y < height; y++) {
    const row = y * stride, start = row + y;
    const f = raw[start];
    if (f > 4) throw new Error('invalid PNG filter');
    if (f === 0) { raw.copy(px, row, start + 1, start + 1 + stride); continue; }
    // Only evaluate the filter actually used on this row; Paeth is the expensive one.
    for (let x = 0; x < stride; x++) {
      const i = row + x;
      const a = x >= bpp ? px[i - bpp] : 0;
      const b = y ? px[i - stride] : 0;
      const prediction = f === 1 ? a : f === 2 ? b : f === 3 ? (a + b) >> 1
        : paeth(a, b, x >= bpp && y ? px[i - stride - bpp] : 0);
      px[i] = raw[start + 1 + x] + prediction;
    }
  }
  if (bpp === 4) return {width, height, data: new Uint8ClampedArray(px.buffer, px.byteOffset, px.length)};
  const data = new Uint8ClampedArray(width * height * 4);
  for (let i = 0, j = 0; i < width * height; i++, j += bpp) {
    data[i * 4] = px[j]; data[i * 4 + 1] = px[j + 1]; data[i * 4 + 2] = px[j + 2];
    data[i * 4 + 3] = 255;
  }
  return {width, height, data};
}

module.exports = {decodePngBuffer};
