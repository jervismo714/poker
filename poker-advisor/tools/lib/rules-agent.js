// The advisor's rules + EV model as a player in the trained bot's abstract game: asks core.js for its headline
// answer and maps it onto the nearest legal bot action. Shared by the EV-prior generator for warm-start training.
const C = require('../../src/core.js');

/** `(game, seat, hole, board) => bot action label`, for a bot game configured by `cfg` (blueprint header cfg). */
function makeRulesAgent(cfg, iterations = 1200) {
  const BB = cfg.big_blind;

  const nearest = (game, wantChips) => {
    const targets = game.raiseTargets();
    if (!targets.length) return 'c';
    return targets.reduce((b, t) => (Math.abs(Math.log(wantChips / t[1])) < Math.abs(Math.log(wantChips / b[1])) ? t : b))[0];
  };

  const fromAdvice = (res, game, toCall, size) => {
    if (res.action === 'FOLD') return toCall ? 'f' : 'c';
    if (res.action === 'CHECK' || res.action === 'CALL') return 'c';
    const label = size(res);
    return game.legalActions().includes(label) ? label : 'c';
  };

  return function rulesAction(game, seat, hole, board) {
    const toCall = game.top - game.bets[seat];
    const pre = game.history.split('/')[0], firstRaise = pre.search(/[^fc]/);
    const limpers = [...(firstRaise < 0 ? pre : pre.slice(0, firstRaise))].filter((a) => a === 'c').length;
    const callers = firstRaise < 0 ? 0 : [...pre.slice(firstRaise + 1)].filter((a) => a === 'c').length;
    if (board.length === 0) {
      const raises = game.raises;
      const inp = {hole, profile: 'normal', players: cfg.players, posIndex: seat, bb: 1,
        stack: (cfg.stack - game.invested[seat] + game.bets[seat]) / BB, iterations,
        facing: raises === 0 ? (limpers ? 'limp' : 'none') : raises === 1 ? 'raise' : 'threebet',
        limpers: raises === 0 ? limpers : 0, callers, raiseTo: game.top / BB};
      const chart = C.preflopAdvice(inp);
      const res = C.reconcilePreflop(inp, chart, C.preflopEVs(inp, chart));
      return fromAdvice(res, game, toCall, (r) => (r.action === 'ALL-IN' ? 'a' : nearest(game, r.amount * BB)));
    }
    const opponents = game.active().filter((p) => p !== seat).length;
    const inp = {hole, profile: 'normal', board, opponents, pot: game.pot / BB, toCall: toCall / BB,
      stack: (cfg.stack - game.invested[seat]) / BB, preflopRaised: /[^fc]/.test(pre), iterations};
    const res = C.postflopAdvice(inp);
    return fromAdvice(res, game, toCall, (r) => {
      if (r.action === 'ALL-IN') return 'a';
      return nearest(game, r.betFrac ? game.top + r.betFrac * game.pot : game.top * 2.5);
    });
  };
}

module.exports = {makeRulesAgent};
