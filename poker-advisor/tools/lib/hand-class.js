// Strength classes of a postflop hand, shared by the value-leak report and the hybrid bot.
const C = require('../../src/core.js');

/** Strength class for a postflop hand, or null for hands we do not track. */
function handClass(hole, board) {
  const name = C.describeHand(hole, board).split(' + ')[0];
  if (/\(on the board\)/.test(name)) return null;
  if (['Straight', 'Flush', 'Full house', 'Four of a kind', 'Straight flush'].includes(name)) return 'Straight or better';
  if (name === 'Three of a kind') return 'Set or trips';
  if (name === 'Two pair') return 'Two pair';
  if (name === 'Overpair') return 'Overpair';
  if (name === 'Top pair') {
    const top = Math.max(...board.map((c) => c >> 2));
    const kicker = (hole[0] >> 2) === top ? hole[1] >> 2 : hole[0] >> 2;
    return kicker >= 9 ? 'Top pair, good kicker (J+)' : 'Top pair, weak kicker';
  }
  return null;
}

/** Classes the advisor's rules should keep betting: made hands that want value. */
const MONSTER_CLASSES = new Set(['Straight or better', 'Set or trips', 'Two pair', 'Overpair', 'Top pair, good kicker (J+)']);

module.exports = {handClass, MONSTER_CLASSES};
