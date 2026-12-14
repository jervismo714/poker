// The app's native player-profile sheet (tap an opponent): a flat dark-grey panel over the lower table with the player's
// name and, under 當前牌桌狀態, four figures: hands, VPIP, PFR, win%. `sheetOpen` is the cheap per-frame check; the
// letters come from OCR lines ({text, x, y}, x/y as fractions, y up, as Vision gives them) read once per opening.

const PANEL = (r, g, b) => r >= 28 && r <= 70 && g - r >= 2 && g - r <= 6 && b - r >= 6 && b - r <= 12; // the panel's blue-grey (36,39,44 / 47,50,56)

/** True when the bottom of the frame is the flat sheet panel (the table never is: cards, buttons and felt vary). Samples the side margins only: the sheet's rows of figures cross the middle. */
function sheetOpen(img) {
  let hit = 0, n = 0;
  for (const fy of [0.88, 0.91, 0.94, 0.97]) {
    for (const fx of [0.015, 0.025, 0.975, 0.985]) {
      n++;
      const i = (Math.floor(fy * img.height) * img.width + Math.floor(fx * img.width)) * 4;
      if (PANEL(img.data[i], img.data[i + 1], img.data[i + 2])) hit++;
    }
  }
  return hit >= 0.9 * n;
}

const TOTAL = /總金額/, HEADER = /當前牌桌狀態/; // 總金額 is the hero's own sheet only (extra rows, not read)
const isProfile = (lines) => lines.some((l) => TOTAL.test(l.text) || HEADER.test(l.text)); // the sheet's own titles: a plain grey dialog has none
const digits = (t) => t.replace(/\s/g, '').replace(/[Oo]/g, '0').replace(/[lI]/g, '1'); // common OCR confusions, only used on figure cells
const pctOf = (t) => { const m = /^(\d{1,3}(?:[.,]\d+)?)%$/.exec(digits(t)); const v = m && +m[1].replace(',', '.'); return m && v <= 100 ? v : null; };
const handsOf = (t) => { const d = digits(t); return /^(\d{1,3}(,\d{3})+|\d+)$/.test(d) ? +d.replace(/,/g, '') : null; };

/** `{name, hands, vpip, pfr, win}` from OCR lines of the sheet, or null when it is not a complete profile (never a partial guess). */
function parsePopup(lines) {
  const find = (re) => lines.find((l) => re.test(l.text));
  if (lines.some((l) => TOTAL.test(l.text))) return null; // the hero's own sheet: not an opponent's figures
  const header = find(HEADER), vpipL = find(/^VPIP$/i), pfrL = find(/^PFR$/i);
  if (!header || !vpipL || !pfrL) return null;
  const row = lines.filter((l) => l.y < vpipL.y && vpipL.y - l.y < 0.08); // the figures sit just under their labels
  const nearest = (label, test) => row.filter((l) => test(l.text) && Math.abs(l.x - label.x) < 0.1).sort((a, b) => Math.abs(a.x - label.x) - Math.abs(b.x - label.x))[0];
  const vpip = nearest(vpipL, (t) => pctOf(t) !== null), pfr = nearest(pfrL, (t) => pctOf(t) !== null);
  const hands = row.filter((l) => handsOf(l.text) !== null && l.x < vpipL.x).sort((a, b) => a.x - b.x)[0];
  const win = row.filter((l) => pctOf(l.text) !== null && l.x > pfrL.x).sort((a, b) => b.x - a.x)[0];
  const nameL = lines.filter((l) => l.y > header.y && l.y - header.y < 0.15 && /[A-Za-z]/.test(l.text)).sort((a, b) => b.text.length - a.text.length)[0];
  if (!vpip || !pfr || !hands || !win || win === pfr || !nameL) return null;
  if (pctOf(pfr.text) > pctOf(vpip.text)) return null; // PFR is a part of VPIP: a misread digit
  const name = nameL.text.replace(/\s+\S$/, '').trim(); // the copy icon beside the name reads as a lone letter
  return {name, hands: handsOf(hands.text), vpip: pctOf(vpip.text), pfr: pctOf(pfr.text), win: pctOf(win.text)};
}

module.exports = {sheetOpen, parsePopup, isProfile};
