/*
 * Opponent actions: default guess for each seat from what the screenshot shows, and the advisor inputs
 * implied by a set of actions. Pure functions; the page owns the state and the screen.
 *
 * Actions: 'fold', 'in' (still in, no bet this street), 'call', 'raise' (a bet or raise to `amount`),
 * 'allin' (all chips, `amount` in front). Amounts are in the page's unit (big blinds by default).
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.PokerTable = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const ACTIONS = ['fold', 'in', 'call', 'raise', 'allin'];

  /**
   * Default action per opponent seat (seats flagged `hero` get null). No card backs and no chips: folded. Cards and
   * no chips in front: still in. Chips in front: the largest unmatched bet is a bet or raise, a bet that
   * matches another or falls short is a call.
   */
  function defaultActions(seats, {postflop = true} = {}) {
    // Before the flop a chip of one big blind or less is a blind, not a raise.
    const live = (s) => (postflop || (s.bet || 0) > 1 ? s.bet || 0 : 0);
    const top = Math.max(0, ...seats.map(live));
    const atTop = seats.filter((s) => live(s) === top && top > 0).length;
    return seats.map((s) => {
      if (s.hero) return null;
      // A fold is only guessed when nothing is in front of the seat and the card backs are clearly gone.
      if (!s.hasCards && !s.bet && !s.backsUnclear) return {action: 'fold', amount: 0};
      if (!live(s)) return {action: 'in', amount: 0};
      if (live(s) === top && atTop === 1) return {action: 'raise', amount: s.bet};
      return {action: 'call', amount: s.bet};
    });
  }

  /**
   * Advisor inputs implied by the opponents' actions: `{opps}` always, plus `toCall` after the flop or
   * `{facing, limpers, callers, raiseTo}` before it. `heroBet` is what the hero already has in front.
   * Returns null when no opponent is left in (the page keeps its own numbers then).
   */
  function deriveInputs(seats, actions, {postflop, heroBet = 0}) {
    const live = seats.map((s, i) => ({seat: s, act: actions[i]})).filter(({seat, act}) => !seat.hero && act && act.action !== 'fold');
    if (!live.length) return null;
    const bets = live.filter(({act}) => act.action === 'raise' || act.action === 'allin');
    const calls = live.filter(({act}) => act.action === 'call').length;
    const top = Math.max(0, ...live.map(({act}) => act.amount || 0));
    if (postflop) return {opps: live.length, toCall: Math.max(0, top - heroBet)};
    if (!bets.length) return {opps: live.length, facing: calls ? 'limp' : 'none', limpers: calls};
    return {opps: live.length, facing: bets.length > 1 ? 'threebet' : 'raise', raiseTo: top, callers: calls};
  }

  const half = (x) => Math.round(x * 2) / 2;

  /**
   * What the seat at `index` is sizing over, in big blinds: `bet` is the largest bet of the *other* seats
   * (preflop at least the 1 BB big blind) and `pot` the pot without this seat's own chips, so a seat's
   * own screenshot bet is never counted as the bet it is raising. Postflop `pot` is the page's pot (it
   * includes the bets in front when `potIncl`); preflop the page's pot box is ignored (it is not kept
   * current) and the pot is the blinds (1.5) plus every other bet above one big blind.
   */
  function sizingContext({postflop, seats, index, pot, potIncl}) {
    const others = seats.filter((_, i) => i !== index).map((s) => s.bet || 0);
    const bet = Math.max(0, ...others);
    if (!postflop) return {bet: Math.max(1, bet), pot: 1.5 + others.filter((b) => b > 1).reduce((a, b) => a + b, 0)};
    const own = seats[index].bet || 0;
    return {bet, pot: potIncl ? pot - own : pot + others.reduce((a, b) => a + b, 0)};
  }

  /**
   * Quick "bet or raise to" sizes in big blinds: `[{label, value}]`. `pot` is the pot without the sizing
   * player's own chips (it includes `bet`, the bet being raised; 0 if none), `stack` the most that can go
   * in (null: unknown). A fraction f of the pot is sized as a raise after calling: `bet + f * (pot + bet)`,
   * so `pot` itself is a pot-sized raise. Preflop adds open sizes and 3x. Sizes are rounded to half a big
   * blind; repeats, sizes above the stack and sizes below a legal minimum raise are left out; postflop
   * all-in is always offered.
   */
  function betSizes({postflop, pot, bet = 0, stack = null}) {
    const raise = (f) => bet + f * (pot + bet);
    const sizes = postflop
      ? [['⅓ pot', raise(1 / 3)], ['½ pot', raise(1 / 2)], ['⅔ pot', raise(2 / 3)], ['pot', raise(1)]]
      : [['2 BB', 2], ['2.5 BB', 2.5], ['3 BB', 3], ['4 BB', 4], ['3x', 3 * bet], ['pot', raise(1)]];
    const minTo = bet + Math.max(bet, 1);
    const out = [], seen = new Set();
    for (const [label, raw] of sizes) {
      const value = half(raw);
      if (value < minTo || seen.has(value) || (stack !== null && value > stack)) continue;
      seen.add(value); out.push({label, value});
    }
    if (postflop && stack !== null && stack > 0 && !seen.has(stack)) out.push({label: 'all-in', value: stack});
    return out;
  }

  return {ACTIONS, defaultActions, deriveInputs, sizingContext, betSizes};
});
