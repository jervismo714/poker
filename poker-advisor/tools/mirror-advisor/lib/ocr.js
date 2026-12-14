// Optional name OCR through macOS's built-in Vision framework (JavaScript for Automation, no installs). Only called for a
// name picture the helper has not read before; any failure answers null and the overlay shows the picture instead.
const {execFile} = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const {encodePng} = require('./pngenc.js');

const SCALE = 3;     // the name text is only ~10px tall; Vision reads it far better enlarged
const PAD = 8;       // dark margin around the picture, in pixels
const TIMEOUT_MS = 8000;
const SCRIPT = `
ObjC.import('Vision'); ObjC.import('Foundation');
function run(argv) {
  const request = $.VNRecognizeTextRequest.alloc.init;
  request.usesLanguageCorrection = false;
  const handler = $.VNImageRequestHandler.alloc.initWithURLOptions($.NSURL.fileURLWithPath(argv[0]), $.NSDictionary.dictionary);
  if (!handler.performRequestsError($([request]), null)) return '';
  const out = [];
  for (let i = 0; i < request.results.count; i++) out.push(ObjC.unwrap(request.results.objectAtIndex(i).topCandidates(1).objectAtIndex(0).string));
  return out.join(' ');
}`;

/** The name picture enlarged SCALE times (nearest pixel) on a dark margin. */
function enlarge(img) {
  const w = img.width * SCALE + 2 * PAD, h = img.height * SCALE + 2 * PAD;
  const data = new Uint8ClampedArray(w * h * 4);
  for (let i = 0; i < data.length; i += 4) { data[i] = data[i + 1] = data[i + 2] = 20; data[i + 3] = 255; }
  for (let y = 0; y < img.height * SCALE; y++) {
    for (let x = 0; x < img.width * SCALE; x++) {
      const from = (Math.floor(y / SCALE) * img.width + Math.floor(x / SCALE)) * 4, to = ((y + PAD) * w + x + PAD) * 4;
      data[to] = img.data[from]; data[to + 1] = img.data[from + 1]; data[to + 2] = img.data[from + 2];
    }
  }
  return {width: w, height: h, data};
}

const LANGS = "request.recognitionLanguages = $(['zh-Hant', 'en-US']);"; // names mix Latin letters, digits and Chinese
const NAME_SCRIPT = SCRIPT.replace('request.usesLanguageCorrection = false;', `request.usesLanguageCorrection = false; ${LANGS}`);
const LINES_SCRIPT = NAME_SCRIPT
  .replace("out.push(ObjC.unwrap(request.results.objectAtIndex(i).topCandidates(1).objectAtIndex(0).string));",
    "{ const r = request.results.objectAtIndex(i), b = r.boundingBox; out.push({text: ObjC.unwrap(r.topCandidates(1).objectAtIndex(0).string), x: b.origin.x, y: b.origin.y}); }")
  .replace("return out.join(' ');", "return JSON.stringify(out);");

/** Reads every text line of a whole picture (Traditional Chinese and English) as `[{text, x, y}]` (fractions, y up); null on any failure. */
function recognizeLines(img, {run = execFile} = {}) {
  if (process.platform !== 'darwin') return Promise.resolve(null);
  return new Promise((resolve) => {
    let dir;
    try {
      dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mirror-sheet-'));
      const file = path.join(dir, 'sheet.png');
      fs.writeFileSync(file, encodePng(img), {mode: 0o600});
      run('osascript', ['-l', 'JavaScript', '-e', LINES_SCRIPT, file], {timeout: TIMEOUT_MS}, (err, out) => {
        fs.rmSync(dir, {recursive: true, force: true});
        try { resolve(err ? null : JSON.parse(String(out))); } catch { resolve(null); }
      });
    } catch { if (dir) fs.rmSync(dir, {recursive: true, force: true}); resolve(null); }
  });
}

/** Reads the text of one name picture; resolves a trimmed string, or null (not macOS, nothing read, failure). */
function recognizeName(img, {run = execFile} = {}) {
  if (process.platform !== 'darwin') return Promise.resolve(null);
  return new Promise((resolve) => {
    let dir;
    try {
      dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mirror-name-'));
      const file = path.join(dir, 'name.png');
      fs.writeFileSync(file, encodePng(enlarge(img)), {mode: 0o600});
      run('osascript', ['-l', 'JavaScript', '-e', NAME_SCRIPT, file], {timeout: TIMEOUT_MS}, (err, out) => {
        fs.rmSync(dir, {recursive: true, force: true});
        const text = err ? '' : String(out).replace(/\s+/g, ' ').trim().slice(0, 24);
        resolve(text || null);
      });
    } catch { if (dir) fs.rmSync(dir, {recursive: true, force: true}); resolve(null); }
  });
}

module.exports = {recognizeName, recognizeLines, enlarge, LINES_SCRIPT};
