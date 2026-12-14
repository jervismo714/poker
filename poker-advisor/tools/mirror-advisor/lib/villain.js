// Turns an opponent's counted habits into the advisor's range assumptions (core's PROFILES fields), so the EV model
// is priced against this player instead of a generic "normal" table. All of this is an assumption, shrunk toward the
// table setting while the sample is small; the overlay says when it is used.
const C = require('../../../src/core.js');

// What VPIP (percent of hands played) each built-in table profile stands for: the anchors the fields are interpolated between.
const VPIP_ANCHORS = [['tight', 15], ['normal', 25], ['loose', 40]];
const VPIP_RANGE = [8, 60];
const PRIOR_HANDS = 10;      // the table setting counts as this many hands of evidence
const PRIOR_OPPS = 8;        // ... and this many 3-bet chances
const PRIOR_AF = [1.5, 3];   // neutral aggression factor, weighed as this many postflop actions
const SHOW_WEIGHT = 0.5;    // each shown hand the player chose to play counts as this many hands of VPIP evidence (they went to showdown, so they skew strong)
const AF_EXPONENT = 0.25;    // how far aggression widens or narrows the range a bet shows
const AF_CLAMP = [0.85, 1.2];
const PFR_WEIGHT = 0.5;      // how much of the opener range comes from the observed raise frequency

const clamp = (x, lo, hi) => Math.min(Math.max(x, lo), hi);
const FIELDS = Object.keys(C.PROFILES.normal);

/** PROFILES fields for a player who plays `vpip` percent of hands, interpolated (and extended past the ends) between tight/normal/loose. */
function atVpip(vpip) {
  const v = clamp(vpip, ...VPIP_RANGE);
  const i = v <= VPIP_ANCHORS[1][1] ? 0 : 1;
  const [[nameA, vA], [nameB, vB]] = [VPIP_ANCHORS[i], VPIP_ANCHORS[i + 1]];
  const t = (v - vA) / (vB - vA);
  const out = {};
  for (const f of FIELDS) out[f] = Math.max(0.5, C.PROFILES[nameA][f] + t * (C.PROFILES[nameB][f] - C.PROFILES[nameA][f]));
  return out;
}

/** The VPIP a named table profile stands for. */
const priorVpip = (profile) => (VPIP_ANCHORS.find(([n]) => n === profile) || VPIP_ANCHORS[1])[1];

/**
 * `stats` is OpponentProfiler.stats(seat); `base` the table setting's name. Returns a profile object for core
 * (`name` says what it is) estimated from VPIP, PFR, 3-bet and aggression with the setting as the prior.
 */
function villainProfile(stats, base = 'normal') {
  const {hands, raw} = stats;
  const prior = priorVpip(base);
  // Limps are not read yet (the tracker takes 1 BB chips for blinds), so a player who limps a lot counts as playing few hands:
  // the count can only say "at least this loose", and VPIP never narrows the ranges below the table setting.
  // A typed-in figure (stats.edited) is the person's own read: used as given, not shrunk or floored.
  const typed = (v) => (stats.edited || stats.app) && Number.isFinite(v) ? v : null; // the app's own profile figures count the same
  let vpip = typed(stats.vpip) ?? Math.max(prior, ((raw.vpip + PRIOR_HANDS * prior / 100) / (hands + PRIOR_HANDS)) * 100);
  // Real shown hands: a hand at average strength percentile p came from a range about the top 2p percent wide. Typed and app figures win.
  const show = typed(stats.vpip) === null && stats.showdown && stats.showdown.volN ? stats.showdown : null;
  if (show) {
    const w = show.volN * SHOW_WEIGHT, n = hands + PRIOR_HANDS;
    // Shown hands skew strong, so they may widen the read but never pull it under the table setting.
    vpip = Math.max(prior, (vpip * n + clamp(2 * show.volAvgPct, ...VPIP_RANGE) * w) / (n + w));
  }
  const p = atVpip(vpip);
  const typedPfr = typed(stats.pfr);
  const pfr = typedPfr ?? (raw.pfr / Math.max(hands, 1)) * 100;
  const w = typedPfr === null ? (hands / (hands + 30)) * PFR_WEIGHT : PFR_WEIGHT;
  p.raiser = clamp((1 - w) * p.raiser + w * pfr, 2, 60);
  p.threeBet = clamp(((raw.threeBet + PRIOR_OPPS * p.threeBet / 100) / (raw.threeBetOpp + PRIOR_OPPS)) * 100, 1, 25);
  const af = (raw.aggr + PRIOR_AF[0] * PRIOR_AF[1]) / (raw.calls + PRIOR_AF[1]);
  const k = clamp(Math.pow(af / PRIOR_AF[0], AF_EXPONENT), ...AF_CLAMP);
  p.postflopRaised = clamp(p.postflopRaised * k, 5, 90);
  p.postflopLimped = clamp(p.postflopLimped * k, 10, 95);
  for (const f of FIELDS) p[f] = +p[f].toFixed(1);
  return {...p, name: typed(stats.vpip) === null ? `read: VPIP at least ${Math.round(vpip)}%, ${hands} hands${show ? `, ${show.volN} shown` : ''}` : `${stats.edited ? 'set by hand' : 'app profile'}: VPIP ${Math.round(vpip)}%`};
}

/**
 * The profile to price a spot against, from the opponents still in the pot: each one with a reliable sample gets its own
 * read (others stay on the table setting), and the fields are averaged. Returns `{profile, notes}`; `profile` stays
 * the setting's name when no opponent has enough hands.
 */
function profileForSpot(opponents, base = 'normal') {
  const own = opponents.map((o) => {
    if (o && o.stats && o.stats.reliable) return {profile: villainProfile(o.stats, base), note: `${o.label}: ${describe(o.stats)} (${o.stats.hands} hands), ranges set from that`};
    if (o && Number.isFinite(o.badge)) return {profile: {...atVpip(o.badge), name: `table badge: VPIP ${o.badge}%`}, note: `${o.label}: table badge shows VPIP ${o.badge}%, ranges set from that`};
    return null;
  });
  const reads = own.filter(Boolean);
  if (!reads.length) return {profile: base, notes: []};
  const rest = opponents.length - reads.length; // opponents without a read stay at the setting
  const all = [...reads.map((r) => r.profile), ...Array(rest).fill(C.PROFILES[base])];
  const avg = {};
  for (const f of FIELDS) avg[f] = +(all.reduce((a, p) => a + p[f], 0) / all.length).toFixed(1);
  const name = reads.length === 1 && !rest ? reads[0].profile.name : `read of ${reads.length} of ${opponents.length} opponents`;
  return {profile: {...avg, name}, notes: reads.map((r) => r.note)};
}

/** "plays 52% of hands, raises 8%, 3-bets 4%, aggression 0.8" */
function describe(s) {
  const bits = [`plays ${s.vpip}% of hands`, `raises ${s.pfr}%`];
  if (s.threeBet !== null) bits.push(`3-bets ${s.threeBet}%`);
  if (s.af !== null) bits.push(`aggression ${s.af}`);
  return bits.join(', ');
}

module.exports = {villainProfile, profileForSpot, describe, atVpip, MIN_VPIP: VPIP_RANGE[0]};
