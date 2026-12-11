// The big banner at the top of the page: only what can make the advice wrong without the person noticing
// (a hole card or the pot misread). `diagnose` keeps the full list of small notes underneath.

const ORDINAL = ['1st', '2nd'];

const holeWarnings = (hole) => {
  const out = [];
  hole.slice(0, 2).forEach((c, i) => {
    const which = `Your ${ORDINAL[i]} card`;
    if (!c.rank || !c.suit) out.push({key: `hole${i}-unread`, level: 'bad', text: `${which} was not read. Tap it to pick the card.`});
    else if (c.shaky && !c.fromBadge) out.push({key: `hole${i}-shaky`, level: 'warn', text: `${which} may be misread. Check it, and tap it to pick the right card.`});
  });
  if (hole.length === 1) out.push({key: 'hole1-unread', level: 'bad', text: 'Only one of your cards was found. Tap the empty slot to pick the other.'});
  return out;
};

/**
 * `read` is the analyzer's frame (cards, amounts, seats, folded); `state` the published summary.
 * Returns [{key, level: 'warn' | 'bad', text}], worst first. Empty after a fold: the hand is over.
 */
function warnings(read, state) {
  if (!read || read.folded || state.status === 'folded') return [];
  const out = holeWarnings(read.cards.hole);
  const board = read.cards.board.filter((c) => c.rank || c.suit);
  if (state.flag === 'pot-mismatch') out.push({key: 'pot-mismatch', level: 'bad', text: 'The pot does not match the chips on the table, so a bet or raise was missed. Set what the opponents did before trusting any advice.'});
  else if (board.length && !read.amounts.chips && !read.amounts.pot) out.push({key: 'pot-unread', level: 'bad', text: 'The pot size was not read, so the advice is a guess.'});
  if (read.seats.some((s) => s.backsUnclear)) out.push({key: 'backs', level: 'warn', text: 'Opponents\' card backs are unclear, so who is still in may be wrong.'});
  return out.sort((a, b) => (b.level === 'bad') - (a.level === 'bad'));
}

module.exports = {warnings};
