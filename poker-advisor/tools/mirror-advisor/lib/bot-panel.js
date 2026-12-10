// "What would the trained bot do?" for the overlay's side panel. Advisory only: the rules + EV advice stays primary.
// The blueprint plays 3-handed at about 100bb and the mirror cannot see postflop history, so it answers preflop only.
const T = require('../../../src/trained.js');

const SEATS = ['BTN', 'SB', 'BB'];

/** Short label of the blueprint for the panel header: size and age, e.g. `{iterations: 9054400, exportedAt: 1796868874}`. */
function botMeta(bot) {
  return {iterations: bot.iterations, exportedAt: bot.exportedAt || null, unverified: bot.blueprint.header.signed === false};
}

/** The betting line (blueprint action string) that led to the hero's turn, or `{why}` when the mirror cannot tell. */
function preflopLine(inp, cfg) {
  const seat = inp.posIndex;
  if (seat === 0) return inp.facing === 'none' ? {line: ''} : {why: 'it needs to know who acted before you (BTN acts first in the bot\'s 3-handed game)'};
  if (seat === 2) return {why: 'as the big blind it needs the order of earlier actions, which the mirror does not track'};
  if (inp.facing === 'none') return {line: 'f'};
  if (inp.facing === 'limp') return inp.limpers === 1 ? {line: 'c'} : {why: 'more limpers than the bot\'s table has'};
  if (inp.facing === 'raise' && !inp.callers) {
    if (inp.heroBet > 0.75) return {why: 'you already have more than the blind in, so the raiser may be the big blind (the mirror does not track who acted)'};
    const game = new T.Game(cfg);
    const sizes = game.raiseTargets().map(([, to]) => to);
    const to = inp.raiseTo * cfg.big_blind;
    if (to > Math.max(...sizes) * 1.25 || to < Math.min(...sizes) * 0.75) return {why: `a raise to ${inp.raiseTo} BB is outside the sizes the bot knows (${sizes.map((t) => t / cfg.big_blind).join(' / ')} BB)`};
    const label = T.translateRaise(game, Math.round(inp.raiseTo * cfg.big_blind), () => 0.5); // the nearest of the bot's sizes, no dice
    return label ? {line: label} : {why: 'the bot has no raise to match here'};
  }
  return {why: 'this raise pattern is outside the bot\'s tree'};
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
    if (inp.players !== cfg.players) return info(`The trained bot only plays ${cfg.players}-handed; this table has ${inp.players} players.`);
    const why = T.applicability({players: inp.players, bb: inp.bb, stack: inp.stack}, cfg.players);
    if (why) return info(why);
    const found = preflopLine(inp, cfg);
    if (found.why) return info(`Not asked: ${found.why}.`);
    const hole = inp.hole;
    const res = T.advise({blueprint: bot.blueprint, abstraction: bot.abstraction, line: found.line, seat: inp.posIndex, hole, board: []});
    if (res.fallback) return info(res.fallback);
    const bb = (chips) => +(chips / cfg.big_blind).toFixed(2);
    const options = res.options.map((o) => ({name: o.name, to: o.to ? bb(o.to) : null, prob: +o.prob.toFixed(3), pick: o === res.pick}));
    return {status: 'pick', seat: SEATS[inp.posIndex], options, ...meta};
  } catch (err) {
    return info(`The bot could not be asked (${err.message}).`);
  }
}

module.exports = {botView, preflopLine};
