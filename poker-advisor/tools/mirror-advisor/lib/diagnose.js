// Says, in plain words, what the scanner could not read on a frame, so the overlay shows *what* failed
// ("pot not read", "stack row not found") instead of staying quiet or showing the previous hand.

const unreadCards = (cards) => cards.map((c, i) => [i + 1, c]).filter(([, c]) => !c.rank || !c.suit)
  .map(([i, c]) => `${i} (${!c.rank && !c.suit ? 'rank and suit' : c.rank ? 'suit' : 'rank'})`);

/**
 * `read` is one frame's {cards, amounts, seats}. Returns problem strings, most important first; [] when
 * everything the advisor uses was read. Pure: no state, no image access.
 */
function diagnose({cards, amounts, seats, folded = false}) {
  const problems = [];
  const hole = cards.hole, board = cards.board.filter((c) => c.rank || c.suit);

  if (folded) { /* the hero's cards and stack are gone on purpose */ }
  else if (hole.length === 0 && board.length) problems.push('The board is visible but your cards are not: you folded, or something covers the bottom-left of the picture (with QuickTime, move the mouse pointer off the window: its controls cover the table).');
  else if (hole.length === 0) problems.push('Your cards were not found (folded, not dealt yet, or the table is not in view).');
  else if (hole.length !== 2) problems.push(`Found ${hole.length} hole card(s), expected 2: the hand area may be covered.`);
  else if (unreadCards(hole).length) problems.push(`Hand only partly read: card ${unreadCards(hole).join(' and card ')} unclear.`);

  if (board.length && ![3, 4, 5].includes(board.length)) problems.push(`Board shows ${board.length} card(s), which cannot be right: a card is hidden or was missed.`);
  else if (board.length && unreadCards(board).length) problems.push(`Board only partly read: card ${unreadCards(board).join(', card ')} unclear.`);

  const chipsOnly = ['hero', 'pot', 'toCall'].some((k) => amounts[k] && amounts[k].unit === 'chips');
  if (chipsOnly) problems.push('Amounts are shown in chips, not big blinds, and no big blind is set: enter it on the page (or --bb N), or switch the table to BB display.');
  else if (!folded) {
    if (!amounts.hero) problems.push('Your stack was not read.');
    if (board.length && !amounts.pot) problems.push('The pot was not read.');
    if (board.length && !amounts.toCall) problems.push('The bet to call was not read (button row hidden?).');
  }

  if (!seats.length) problems.push('No seats found (stack row not read): opponents are assumed.');
  else if (!folded && !seats.some((s) => s.hero)) problems.push('Your seat was not found among the stacks.');
  if (seats.some((s) => s.backsUnclear)) problems.push('Some opponents\' card backs are unclear, so who is still in may be wrong.');
  return problems;
}

module.exports = {diagnose};
