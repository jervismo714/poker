// "What would the trained bot do?" for the overlay's main (left) panel, with rules + EV on the right as the reference.
// The blueprint plays 3-handed at about 100bb; at a bigger table it is asked once everyone before the button has folded
// (T.preflopPlan). The mirror cannot see postflop history, so it answers preflop only.
const C = require('../../../src/core.js');
const T = require('../../../src/trained.js');

/** Short label of the blueprint for the panel header: size and age, e.g. `{iterations: 9054400, exportedAt: 1796868874}`. */
function botMeta(bot) {
  return {iterations: bot.iterations, exportedAt: bot.exportedAt || null, unverified: bot.blueprint.header.signed === false};
}

/**
 * The panel's content for an advised spot: `{status: 'pick', options, pick, line}`, or `{status: 'info', message}`
 * saying why there is no pick. Never throws.
 */
function botView(bot, spot) {
  if (!bot) return null;
  const meta = botMeta(bot);
  const info = (message) => ({status: 'info', message, ...meta});
  try {
    const cfg = bot.blueprint.header.cfg;
    if (spot.kind !== 'preflop') return info('Postflop the mirror cannot see the betting so far, so the bot is not asked. It only gives a preflop pick.');
    const {inp} = spot;
    const names = C.positionNames(inp.players);
    const found = T.preflopPlan(inp, names, cfg);
    if (found.why) return info(`Not asked: ${found.why}.`);
    const hole = inp.hole;
    const res = T.advise({blueprint: bot.blueprint, abstraction: bot.abstraction, line: found.line, seat: found.seat, hole, board: []});
    if (res.fallback) return info(res.fallback);
    const bb = (chips) => +(chips / cfg.big_blind).toFixed(2);
    const options = res.options.map((o) => ({name: o.name, to: o.to ? bb(o.to) : null, prob: +o.prob.toFixed(3), pick: o === res.pick}));
    return {status: 'pick', seat: names[inp.posIndex], strippedFolds: inp.players > cfg.players, options, ...meta};
  } catch (err) {
    return info(`The bot could not be asked (${err.message}).`);
  }
}

module.exports = {botView};
