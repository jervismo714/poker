// Showdown reader: at the end of a hand an opponent's two hole cards turn face up above their name plate. Reads them
// with the scanner's card reader, on the strip above one seat only (everything else blanked, so the hero's cards, the
// board and other seats cannot be mistaken for them). Returns null unless both cards are read, distinct and not cards
// already on the table. Never guesses: a half-read card is no reveal.
const Scanner = require('../../../src/scanner.js');

const REACH_X = 0.5;   // strip sides: this much of the plate's width beyond each edge
const REACH_UP = 0.16; // strip top: this share of the image height above the plate
const REACH_IN = 0.3;  // strip bottom: this share of the plate's height below its top

// Only a CPU saver, never a verdict: strips with less white than this are skipped unread. Face-up hands measure 0.087 to 0.21 (30% covered 0.16, 50% covered 0.13); card backs and
// folded seats range from 0 up to 0.06 where board cards fall in the strip, so this cannot tell backs from cards, and a skipped frame is never counted as a failed read.
const MIN_WHITE = 0.03;

/** Share of near-white pixels in the strip (every other pixel, no copy): the cheap test that two card faces are there at all. */
function whiteShare(img, box) {
  let white = 0, n = 0;
  for (let y = box.y0; y < box.y1; y += 2) {
    for (let x = box.x0, i = (y * img.width + box.x0) * 4; x < box.x1; x += 2, i += 8) {
      n++;
      if (img.data[i] > 190 && img.data[i + 1] > 190 && img.data[i + 2] > 190) white++;
    }
  }
  return n ? white / n : 0;
}

/** A copy of the frame that is black everywhere except `box` (pixels). */
function isolate(img, box) {
  const data = new Uint8ClampedArray(img.data.length);
  for (let i = 3; i < data.length; i += 4) data[i] = 255;
  for (let y = box.y0; y < box.y1; y++) {
    const from = (y * img.width + box.x0) * 4, to = (y * img.width + box.x1) * 4;
    data.set(img.data.subarray(from, to), from);
  }
  return {width: img.width, height: img.height, data};
}

/** Strip of the frame in which this seat's revealed cards sit. */
function revealBox(img, seat) {
  const pw = seat.plate.x1 - seat.plate.x0, ph = seat.plate.y1 - seat.plate.y0;
  return {
    x0: Math.max(0, Math.round(seat.plate.x0 - REACH_X * pw)), x1: Math.min(img.width, Math.round(seat.plate.x1 + REACH_X * pw)),
    y0: Math.max(0, Math.round(seat.plate.y0 - REACH_UP * img.height)), y1: Math.min(img.height, Math.round(seat.plate.y0 + REACH_IN * ph)),
  };
}

/**
 * `"AsKd"` for the two face-up cards above `seat`; `false` when no card is read at all (backs, folded, not turned yet: callers do not count that as a try); null when a card was read but the pair was not usable. `taken`: cards (`'As'`) already on the table
 * (the hero's hand and the board), which cannot also be in the opponent's hand.
 */
function readReveal(img, seat, taken = []) {
  if (!seat.plate) return null;
  const box = revealBox(img, seat);
  if (box.y1 - box.y0 < 10) return null;
  if (whiteShare(img, box) < MIN_WHITE) return false; // no card faces there (folded, mucked, card backs): not a failed read
  const view = isolate(img, box);
  // A card unread at its top edge is read again a few pixels lower: the avatar's rim above the card is not its rank.
  const cards = Scanner.readCards(view, box.y0 / img.height, box.y1 / img.height, 2, 2)
    .map((c) => (c.rank && c.suit ? c : Scanner.readCard(view, {...c.box, y: c.box.y + Math.round(c.box.w * 0.06)})));
  if (!cards.some((c) => c.rank && c.suit)) return false; // nothing read at all: card backs, a folded seat, or cards not turned yet
  if (cards.length !== 2 || !cards.every((c) => c.rank && c.suit)) return null; // some card read but not both: a real failed try
  const names = cards.map((c) => c.rank + c.suit);
  if (names[0] === names[1] || names.some((n) => taken.includes(n))) return null;
  return names.join('');
}

module.exports = {readReveal, revealBox};
