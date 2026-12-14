// The app's native player-profile sheet (tap an opponent): a flat dark-grey panel over the lower table with the player's
// name and two sections (總金額 lifetime, 當前牌桌狀態 this table) of figures: hands, VPIP, PFR, win%, C-Bet, 3-bet, WT, WSD. `sheetOpen` is the cheap per-frame check; the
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

const TOTAL = /總金額/, TABLE = /當前牌桌狀態/; // the sheet's two sections: lifetime figures, and this table's
const isProfile = (lines) => lines.some((l) => TOTAL.test(l.text) || TABLE.test(l.text)); // the sheet's own titles: a plain grey dialog has none
const digits = (t) => t.replace(/\s/g, '').replace(/[Oo]/g, '0').replace(/[lI]/g, '1'); // common OCR confusions, only used on figure cells
const pctOf = (t) => { const m = /^(\d{1,3}(?:[.,]\d+)?)%$/.exec(digits(t)); const v = m && +m[1].replace(',', '.'); return m && v <= 100 ? v : null; };
const handsOf = (t) => { const d = digits(t); return /^(\d{1,3}(,\d{3})+|\d+)$/.test(d) ? +d.replace(/,/g, '') : null; };
const EXTRA = [['cbet', /^C-?Bet$/i], ['threeBet', /^3\s*(個下注|-?bet)$/i], ['wt', /^WT$/i], ['wsd', /^WSD$/i]]; // second row of the grid; optional

/** `{hands, vpip, pfr, win, cbet, threeBet, wt, wsd}` from the OCR lines of one section (extras null when unread), or null when hands/VPIP/PFR/win are not all read. */
function parseSection(lines) {
  const find = (re) => lines.find((l) => re.test(l.text));
  const vpipL = find(/^VPIP$/i), pfrL = find(/^PFR$/i);
  if (!vpipL || !pfrL) return null;
  const under = (label, gap = 0.08) => lines.filter((l) => l.y < label.y && label.y - l.y < gap && Math.abs(l.x - label.x) < 0.1 && pctOf(l.text) !== null) // the figure sits just under its label
    .sort((a, b) => Math.abs(a.x - label.x) - Math.abs(b.x - label.x))[0];
  const row = lines.filter((l) => l.y < vpipL.y && vpipL.y - l.y < 0.08);
  const vpip = under(vpipL), pfr = under(pfrL);
  const hands = row.filter((l) => handsOf(l.text) !== null && l.x < vpipL.x).sort((a, b) => a.x - b.x)[0];
  const win = row.filter((l) => pctOf(l.text) !== null && l.x > pfrL.x).sort((a, b) => b.x - a.x)[0];
  if (!vpip || !pfr || !hands || !win || win === pfr) return null;
  if (pctOf(pfr.text) > pctOf(vpip.text)) return null; // PFR is a part of VPIP: a misread digit
  const out = {hands: handsOf(hands.text), vpip: pctOf(vpip.text), pfr: pctOf(pfr.text), win: pctOf(win.text)};
  for (const [key, re] of EXTRA) { const l = find(re), f = l && under(l); out[key] = f ? pctOf(f.text) : null; }
  return out;
}

/**
 * `{name, hands, vpip, pfr, win, cbet, threeBet, wt, wsd, table}` from OCR lines of the sheet, or null when no section is a complete
 * profile (never a partial guess). The top-level figures are the lifetime 總金額 section, else the current-table one;
 * `table` is the 當前牌桌狀態 section when it was read as well (a second, narrower sample of the same player).
 */
function parsePopup(lines) {
  const heads = lines.filter((l) => TOTAL.test(l.text) || TABLE.test(l.text)).sort((a, b) => b.y - a.y);
  if (!heads.length) return null;
  const sections = {};
  heads.forEach((h, i) => {
    const below = heads[i + 1] ? heads[i + 1].y : -1;
    sections[TOTAL.test(h.text) ? 'total' : 'table'] = parseSection(lines.filter((l) => l.y < h.y && l.y > below));
  });
  const main = sections.total || sections.table;
  const nameL = lines.filter((l) => l.y > heads[0].y && l.y - heads[0].y < 0.15 && /[A-Za-z]/.test(l.text)).sort((a, b) => b.text.length - a.text.length)[0];
  if (!main || !nameL) return null;
  const name = nameL.text.replace(/\s+\S$/, '').trim(); // the copy icon beside the name reads as a lone letter
  return {name, ...main, table: sections.total && sections.table ? sections.table : null};
}

module.exports = {sheetOpen, parsePopup, isProfile};
