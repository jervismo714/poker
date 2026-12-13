// A read-only view of the range the advisor assumes for each opponent still in the hand, and where that number came from.
// Display only: the advisor prices spots in villain.js / core.js and never reads this.
const C = require('../../../src/core.js');
const {villainProfile, atVpip} = require('./villain.js');

const RANKS = 'AKQJT98765432';
const WIDE_PCT = 30;
const TIGHT_PCT = 15;

/** 169 characters, row by row from A: pairs on the diagonal, suited above it, offsuit below; "1" = in the top `pct` percent (core's buildRange rule). */
function gridOf(pct) {
  const inRange = new Map(C.CLASSES.map((c) => [c.label, c.pct - c.combos.length / 13.26 < pct]));
  let out = '';
  for (let r = 0; r < 13; r++) {
    for (let c = 0; c < 13; c++) {
      const label = r === c ? RANKS[r] + RANKS[r] : r < c ? RANKS[r] + RANKS[c] + 's' : RANKS[c] + RANKS[r] + 'o';
      out += inRange.get(label) ? '1' : '0';
    }
  }
  return out;
}

/** `v`: {n, stats, badge, label}; `base`: the table setting's name. Says "default assumption" when nothing was counted or read. */
function rangeView(v, base, minHands = 20) {
  const {stats, badge} = v;
  let pct, source, basis;
  if (stats && stats.reliable) {
    pct = villainProfile(stats, base).postflopRaised;
    source = 'counted';
    basis = `counted: ${stats.hands} hands, VPIP ${stats.vpip}%, PFR ${stats.pfr}%`;
  } else if (Number.isFinite(badge)) {
    pct = atVpip(badge).postflopRaised;
    source = 'badge';
    basis = `table badge VPIP ${badge}%${stats && stats.hands ? `; only ${stats.hands} hands counted` : ''}`;
  } else {
    pct = C.PROFILES[base].postflopRaised;
    source = 'default';
    basis = `default assumption (${base} table)${stats && stats.hands ? `; ${stats.hands} of ${minHands} hands counted` : ''}`;
  }
  pct = Math.round(pct);
  return {n: v.n, name: v.label, pct, label: pct >= WIDE_PCT ? 'wide' : pct <= TIGHT_PCT ? 'tight' : 'average', source, basis, hands: stats ? stats.hands : 0, grid: gridOf(pct)};
}

module.exports = {rangeView, gridOf};
