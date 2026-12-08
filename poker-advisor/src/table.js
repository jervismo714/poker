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

  return {ACTIONS, defaultActions, deriveInputs};
});
