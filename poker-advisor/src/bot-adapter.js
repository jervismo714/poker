/*
 * Adapter between the advisor and the trained bot (src/trained.js): decides whether the bot's blueprint
 * applies to a spot, turns what a table shows into the bot's betting line, and phrases its answer.
 *
 * The blueprint is a 3-handed, ~100bb game with a coarse action set (two raise sizes per street). It is
 * only asked when the spot is inside that game: exactly 3 players, every live stack within STACK_BAND, and a
 * betting line that maps onto the bot's tree. Anything else returns `{inDomain: false, reason}` so the caller
 * can fall back to the rules + EV model and say why. Pure functions, no DOM, no Node-only modules.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory(require('./trained.js'));
  else root.PokerBotAdapter = factory(root.PokerTrained);
})(typeof self !== 'undefined' ? self : this, function (T) {
  'use strict';

  const FOLD = 'f', CALL = 'c';
  const RAISE_TOLERANCE = 1.35; // a seen raise maps onto the bot's nearest size only within this ratio either way
  const BLIND_POSTED = [0, 0.5, 1]; // BTN, SB, BB in a 3-handed game, in big blinds
  const STREETS = ['preflop', 'flop', 'turn', 'river'];

  const off = (reason) => ({ inDomain: false, reason });
  const toBB = (chips, cfg) => chips / cfg.big_blind;
  const round1 = (x) => +x.toFixed(1);

  /** Why the bot's game does not fit these stacks (big blinds, hero first), or null. */
  function stackReason(stacksBB) {
    if (stacksBB.some((s) => !Number.isFinite(s))) return 'a stack was not read';
    const [lo, hi] = T.STACK_BAND;
    const bad = stacksBB.find((s) => s < lo || s > hi);
    return bad === undefined ? null : `stacks are about ${Math.round(bad)}bb, the bot plays ${lo}-${hi}bb`;
  }

  /** Bot raise label nearest (in ratio) to a raise to `toBBs` big blinds; `{label}` or `{reason}`. */
  function mapRaise(game, toBBs) {
    const targets = game.raiseTargets();
    if (!targets.length) return { reason: 'a raise the bot would not allow here' };
    const want = toBBs * game.cfg.big_blind;
    const [label, target] = targets.reduce((best, t) => (Math.abs(Math.log(want / t[1])) < Math.abs(Math.log(want / best[1])) ? t : best));
    const ratio = Math.max(want / target, target / want);
    if (ratio > RAISE_TOLERANCE) {
      return { reason: `a raise to ${round1(toBBs)}bb is not close to the bot's sizes (${targets.map((t) => round1(toBB(t[1], game.cfg)) + 'bb').join(', ')})` };
    }
    return { label, to: target };
  }

  /**
   * The bot's preflop line from what the table shows, for hero's first decision.
   * `{players, posIndex, heroBet, opps}`: `posIndex` is hero's seat (0 BTN, 1 SB, 2 BB); `opps` is
   * `[{pos, action, amount, certainty}]` with the tracker's actions (fold, in, call, raise, allin) and bets in big blinds.
   * Returns `{ok: true, line, game, mapped}` or `{ok: false, reason}`.
   */
  function preflopLine(cfg, { players, posIndex, heroBet = 0, opps }) {
    const fail = (reason) => ({ ok: false, reason });
    if (players !== cfg.players) return fail(`the bot only plays ${cfg.players}-handed`);
    if (!(posIndex >= 0 && posIndex < players) || opps.length !== players - 1) return fail('the seats were not read');
    if (heroBet > BLIND_POSTED[posIndex] + 0.01) return fail('you have already put chips in beyond your blind');
    if (opps.some((o) => o.certainty !== 'read')) return fail('an opponent\'s action is a guess, not a reading');
    const byPos = [...opps].sort((a, b) => a.pos - b.pos);
    const behind = byPos.filter((o) => o.pos > posIndex);
    if (behind.some((o) => o.action !== 'in')) return fail('someone behind you has already acted, so this is not your first decision');

    let game = new T.Game(cfg), line = '';
    const mapped = [];
    for (const opp of byPos.filter((o) => o.pos < posIndex)) {
      if (game.done || game.toMove !== opp.pos) return fail('the betting order does not fit the bot\'s game');
      const raised = game.top > cfg.big_blind;
      let label;
      if (opp.action === 'fold') label = FOLD;
      else if (opp.action === 'in' && !raised) label = CALL; // a limp: 1bb chips read as blinds
      else if (opp.action === 'call' && raised) {
        if (Math.max(opp.amount / toBB(game.top, cfg), toBB(game.top, cfg) / opp.amount) > RAISE_TOLERANCE) return fail('a call that does not match the raise');
        label = CALL;
      } else if (opp.action === 'raise' || opp.action === 'allin') {
        const found = mapRaise(game, opp.amount);
        if (found.reason) return fail(found.reason);
        label = found.label;
        mapped.push({ pos: opp.pos, observed: opp.amount, label, to: toBB(found.to, cfg) });
      } else return fail('the order of the opponents\' actions cannot be read from the table');
      if (!game.legalActions().includes(label)) return fail('an action the bot\'s game does not allow');
      game = game.apply(label);
      line += label;
    }
    if (game.done) return fail('everyone folded: there is no decision');
    if (game.street !== 0 || game.toMove !== posIndex) return fail('the action is not on you after those moves');
    return { ok: true, line, game, mapped };
  }

  /** Action class the advisor's EV model and page styling use. */
  function actionClass(option, toCall) {
    if (option.label === 'f') return 'FOLD';
    if (option.label === 'c') return toCall > 0 ? 'CALL' : 'CHECK';
    return option.label === 'a' ? 'ALL-IN' : 'RAISE';
  }

  /**
   * The bot's mix for hero on an already-known `line`, as the advisor shows it:
   * `{inDomain: true, line, options: [{label, name, to, prob, action, pick}], pick, action, amount, headline, mix}`
   * (amounts in big blinds) or `{inDomain: false, reason}`. `stacks` are effective stacks in big blinds.
   */
  function adviseLine({ blueprint, abstraction, line, seat, hole, board, stacks }) {
    const cfg = blueprint.header.cfg;
    const why = stackReason(stacks);
    if (why) return off(`${why}.`);
    const res = T.advise({ blueprint, abstraction, line, seat, hole, board });
    if (res.fallback) return off(res.fallback);
    const toCall = res.game.top - res.game.bets[seat];
    const fracs = new Map(res.game.street === 0 ? cfg.preflop_sizes : cfg.postflop_sizes);
    const options = res.options.map((o) => ({
      label: o.label, frac: fracs.get(o.label) ?? null, name: o.name, to: o.to === null || o.to === undefined ? null : round1(toBB(o.to, cfg)), prob: o.prob,
      action: actionClass(o, toCall), pick: o === res.pick,
    }));
    const pick = options.find((o) => o.pick);
    const mix = options.filter((o) => o.prob >= 0.05).sort((a, b) => b.prob - a.prob)
      .map((o) => `${o.name}${o.to ? ` ${o.to}bb` : ''} ${Math.round(o.prob * 100)}%`).join(' · ');
    const size = pick.to ? ` ${pick.to}bb` : '';
    const headline = pick.prob >= 0.6 ? `${pick.name}${size}` : `${pick.name}${size} (mixed: ${Math.round(pick.prob * 100)}%)`;
    return { inDomain: true, line, street: STREETS[res.game.street], facing: toCall > 0, options, pick, action: pick.action, amount: pick.to, headline, mix };
  }

  /**
   * The bot's answer in the shape of the rules' result (`rules` is core's preflopAdvice / postflopAdvice answer for the
   * same spot), so the EV model prices the bot's action and size and the page shows it like any other advice.
   * The rules' own headline is kept in `why` when it names a different kind of action.
   */
  function asAdvice(answer, rules) {
    const postflop = rules.street === 'postflop';
    const { pick } = answer;
    const why = [`Trained bot (3-handed, about 100bb): ${answer.mix}.`];
    if (answer.mapped && answer.mapped.length) {
      why.push(`Raise seen to ${answer.mapped.map((m) => `${m.observed}bb read as the bot's ${+m.to.toFixed(2)}bb size`).join(', ')}.`);
    }
    if (rules.action !== pick.action) why.push(`The rules + EV model would ${String(rules.headline).toLowerCase()}.`);
    const { evOverride, ...base } = rules;
    const bet = postflop && pick.action === 'RAISE' && !answer.facing;
    return {
      ...base, action: bet ? 'BET' : pick.action, amount: pick.to ?? undefined, headline: answer.headline, why, source: 'bot',
      ...(postflop ? { sizing: '', betFrac: pick.frac || undefined } : {}),
    };
  }

  /**
   * The mirror's entry point: hero's first preflop decision read off the table.
   * `table`: `{players, posIndex, fromButton, heroBet, stacks, opps}` (see preflopLine), `hole` card ints.
   */
  function adviseTable({ blueprint, abstraction, hole, board, table }) {
    if (!blueprint || !abstraction) return off('the trained bot is not loaded.');
    if (!table) return off('the table was not read.');
    if (board.length) return off('the mirror cannot see the betting before the flop, so the bot is only asked preflop here.');
    if (!table.fromButton) return off('your seat was not read from the dealer button.');
    const cfg = blueprint.header.cfg;
    const built = preflopLine(cfg, table);
    if (!built.ok) return off(`${built.reason}.`);
    const result = adviseLine({ blueprint, abstraction, line: built.line, seat: table.posIndex, hole, board, stacks: table.stacks });
    return result.inDomain ? { ...result, mapped: built.mapped } : result;
  }

  return { preflopLine, adviseLine, adviseTable, asAdvice, mapRaise, stackReason, RAISE_TOLERANCE };
});
