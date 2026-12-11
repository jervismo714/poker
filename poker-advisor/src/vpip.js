/*
 * Reads the VPIP badge ClubGG draws at the top-left corner of every name plate: a small tile (flame-framed when
 * the number is high enough) holding the player's VPIP percent as one to three white digits.
 *
 * Like the other readers: right or null, never wrong. A badge whose digits are dim, cut by the card art, or not
 * a clear match reads as null.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./amounts.js'));
  else root.PokerVpip = factory(root.PokerAmounts);
})(typeof self !== 'undefined' ? self : this, function (Amounts) {
  'use strict';

  const MIN_DIGIT_HEIGHT = 0.35, MAX_DIGIT_HEIGHT = 0.7; // of the plate's line height `t`
  const MAX_GAP = 0.3; // of t: digits of one number sit this close
  const MAX_OFF_CENTRE = 0.1; // of t: the digits sit centred on the plate's left edge; a lone survivor of a pair sits 0.17+ off

  /** VPIP percent (0..100) for one seat from `readSeats`, or null. */
  function readVpip(img, seat) {
    const p = seat.plate, t = (p.y1 - p.y0) / 2.8;
    const box = Amounts.clampBox(img, p.x0 - 0.85 * t, p.y0 - 1.55 * t, p.x0 + 0.85 * t, p.y0 - 0.05 * t);
    const {comps, cw} = Amounts.colourComponents(img, box, Amounts.white);
    const digits = comps
      .filter((c) => c.y1 - c.y0 + 1 >= MIN_DIGIT_HEIGHT * t && c.y1 - c.y0 + 1 <= MAX_DIGIT_HEIGHT * t && c.x1 - c.x0 + 1 >= 0.12 * t)
      .sort((a, b) => a.x0 - b.x0);
    if (!digits.length || digits.length > 3) return null;
    const tall = Math.max(...digits.map((c) => c.y1 - c.y0 + 1));
    const aligned = digits.every((c, i) => c.y1 - c.y0 + 1 >= 0.85 * tall && (!i || c.x0 - digits[i - 1].x1 <= MAX_GAP * t));
    if (!aligned) return null;
    const centre = box.x0 + (digits[0].x0 + digits[digits.length - 1].x1) / 2;
    if (Math.abs(centre - p.x0) > MAX_OFF_CENTRE * t) return null; // a digit is hidden (flame, card art): never read the one left
    let text = '';
    for (const d of digits) {
      const {label} = Amounts.readDigit(d, cw);
      if (label === null) return null;
      text += label;
    }
    const value = Number(text);
    // 0 and 100 are a player with no sample yet (just sat down) or a misread: no information either way.
    return Number.isInteger(value) && value > 0 && value < 100 ? value : null;
  }

  return {readVpip};
});
