/*
 * Trained-bot lookup for the advisor: reads the browser blueprint written by
 * multiway-cfr's `python -m multiway_cfr.export`, rebuilds the card abstraction and the
 * abstract betting game, and returns the blueprint's action mix for a spot.
 *
 * The blueprint is 3-handed with equal 100bb stacks and a coarse action set, so everything
 * here mirrors multiway_cfr.game / multiway_cfr.abstraction exactly; tests/trained.test.js
 * checks that against vectors generated from the Python code.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.PokerTrained = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const FOLD = 'f', CALL = 'c', ALL_IN = 'a';
  const MAGIC = 'MWB1';
  const FORMAT_VERSION = 1;
  // Fingerprint of the Python abstraction this file's bucket logic mirrors; tests pin it to
  // multiway_cfr.abstraction.signature(). Update both together when the abstraction changes.
  const EXPECTED_ABSTRACTION = '607bf968366d';
  const MISSING = 0xff;

  // ------------------------------------------------------------------ file format

  /** Parse an uncompressed blueprint (see multiway_cfr/export.py for the layout). */
  function parseBlueprint(bytes) {
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    if (String.fromCharCode(...bytes.subarray(0, 4)) !== MAGIC) throw new Error('Not a blueprint file');
    const headerLength = view.getUint32(4, true);
    const header = JSON.parse(new TextDecoder().decode(bytes.subarray(8, 8 + headerLength)));
    if (header.version !== FORMAT_VERSION) throw new Error(`Unsupported blueprint format ${header.version}`);
    if (header.abstraction !== EXPECTED_ABSTRACTION) {
      throw new Error(`Blueprint was trained under card abstraction ${header.abstraction}, this page reads ${EXPECTED_ABSTRACTION}`);
    }
    const nodes = new Map();
    let at = 8 + headerLength;
    while (at < bytes.length) {
      const seat = bytes[at], hlen = bytes[at + 1];
      const history = String.fromCharCode(...bytes.subarray(at + 2, at + 2 + hlen));
      at += 2 + hlen;
      const actions = bytes[at], buckets = view.getUint16(at + 1, true);
      at += 3;
      nodes.set(`${seat}:${history}`, { actions, buckets, rows: bytes.subarray(at, at + actions * buckets) });
      at += actions * buckets;
    }
    if (at !== bytes.length || nodes.size !== header.nodes) throw new Error('Blueprint file is incomplete');
    return { header, nodes };
  }

  /** Average-strategy row for (seat, bucket, history), or null when the blueprint has none. */
  function lookup(blueprint, seat, bucket, history) {
    const node = blueprint.nodes.get(`${seat}:${history}`);
    if (!node || bucket >= node.buckets) return null;
    const row = node.rows.subarray(bucket * node.actions, (bucket + 1) * node.actions);
    if (row[0] === MISSING) return null;
    const total = row.reduce((a, b) => a + b, 0);
    return total > 0 ? Array.from(row, (v) => v / total) : null;
  }

  // -------------------------------------------------------------- card abstraction

  /** Bucket functions equal to multiway_cfr.abstraction, using the file's decks and cut-offs. */
  function makeAbstraction(header, evaluate) {
    const { decks, cutoffs, samples } = header;

    function ehs(hole, board) {
      const n = board.length, need = 5 - n, used = new Set([...hole, ...board]);
      let wins = 0;
      for (const deck of decks.slice(0, samples[n])) {
        const extra = [];
        for (const c of deck) {
          if (used.has(c)) continue;
          extra.push(c);
          if (extra.length === 2 + need) break;
        }
        const full = board.concat(extra.slice(2));
        const mine = evaluate(hole.concat(full)), theirs = evaluate([extra[0], extra[1]].concat(full));
        wins += mine > theirs ? 1 : mine === theirs ? 0.5 : 0;
      }
      return wins / samples[n];
    }

    const hasStraight = (mask) => {
      for (let low = 0; low < 9; low++) if (((mask >> low) & 0b11111) === 0b11111) return true;
      return (mask & 0b1000000001111) === 0b1000000001111;
    };

    function texture(board) {
      const suits = [0, 0, 0, 0], ranks = new Array(13).fill(0);
      for (const c of board) { suits[c & 3]++; ranks[c >> 2]++; }
      return Math.max(...suits) >= 3 || Math.max(...ranks) >= 2 ? 1 : 0;
    }

    /** 0 = no draw, 1 = one draw (flush or straight), 2 = combo / strong draw. */
    function drawLevel(hole, board) {
      const suits = [0, 0, 0, 0];
      let mask = 0;
      for (const c of [...hole, ...board]) { suits[c & 3]++; mask |= 1 << (c >> 2); }
      const flush = [0, 1, 2, 3].some((s) => suits[s] === 4 && hole.some((h) => (h & 3) === s));
      const holeMask = (1 << (hole[0] >> 2)) | (1 << (hole[1] >> 2));
      let outs = 0;
      if (!hasStraight(mask)) {
        for (let r = 0; r < 13; r++) {
          if (!((mask >> r) & 1) && hasStraight(mask | (1 << r)) && ((mask | (1 << r)) & holeMask)) outs++;
        }
      }
      const score = (flush ? 2 : 0) + (outs >= 2 ? 2 : outs === 1 ? 1 : 0);
      return score === 0 ? 0 : score <= 2 ? 1 : 2;
    }

    function preflopBucket(hole) {
      const hi = Math.max(hole[0] >> 2, hole[1] >> 2), lo = Math.min(hole[0] >> 2, hole[1] >> 2);
      const suited = (hole[0] & 3) === (hole[1] & 3);
      return hi * 13 + lo + (suited && hi !== lo ? 169 : 0);
    }

    function postflopBucket(hole, board) {
      const value = ehs(hole, board);
      const strength = cutoffs[board.length].filter((cut) => cut <= value).length; // bisect_right
      const tex = texture(board);
      if (board.length === 5) return strength * 2 + tex;
      return (strength * 3 + drawLevel(hole, board)) * 2 + tex;
    }

    const bucket = (hole, board) => (board.length === 0 ? preflopBucket(hole) : postflopBucket(hole, board));
    return { ehs, preflopBucket, postflopBucket, bucket };
  }

  // ----------------------------------------------------------------- betting game

  const popcount = (x) => { let n = 0; for (; x; x &= x - 1) n++; return n; };
  /** Python's round(): halves go to the even neighbour. */
  const roundHalfEven = (x) => {
    const floor = Math.floor(x), diff = x - floor;
    return diff < 0.5 ? floor : diff > 0.5 ? floor + 1 : floor % 2 === 0 ? floor : floor + 1;
  };

  /** Immutable abstract hand state: a port of multiway_cfr.game.State (without cards). */
  class Game {
    constructor(cfg, fields) {
      this.cfg = cfg;
      if (fields) { Object.assign(this, fields); return; }
      const n = cfg.players;
      this.street = 0;
      this.bets = new Array(n).fill(0);
      this.bets[1] = cfg.small_blind; this.bets[2] = cfg.big_blind;
      this.invested = this.bets.slice();
      this.folded = 0; this.allin = 0;
      this.pending = (1 << n) - 1;
      this.toMove = 3 % n;
      this.raises = 0;
      this.lastRaise = cfg.big_blind;
      this.done = false;
      this.history = '';
    }

    get pot() { return this.invested.reduce((a, b) => a + b, 0); }
    get top() { return Math.max(...this.bets); }
    active() { return [...Array(this.cfg.players).keys()].filter((p) => !((this.folded >> p) & 1)); }

    canRaiseAgainst(me) {
      return [...Array(this.cfg.players).keys()].some((p) => p !== me && !(((this.folded | this.allin) >> p) & 1));
    }

    /** Abstract raises now available, as [label, street bet after raising]. */
    raiseTargets() {
      const { cfg, toMove: me, top } = this;
      const cap = this.bets[me] + cfg.stack - this.invested[me];
      const limit = cfg.max_raises[this.street === 0 ? 0 : 1];
      if (cap <= top || this.raises >= limit || !this.canRaiseAgainst(me)) return [];
      const toCall = top - this.bets[me], pot = this.pot;
      const sizes = this.street === 0 ? cfg.preflop_sizes : cfg.postflop_sizes;
      const floor = top + Math.max(this.lastRaise, cfg.big_blind);
      const targets = [], seen = new Set();
      // game.Config.open_bb: the first size of an unraised pot opens to that many big blinds plus one per limper
      // (a blueprint exported before it has none and gets the engine's default, 3)
      const openBB = cfg.open_bb ?? 3;
      const opening = this.street === 0 && this.raises === 0 && openBB > 0;
      const limpers = opening ? [...Array(cfg.players).keys()].filter((p) => p !== 2 && this.bets[p] === top).length : 0;
      for (const [i, [label, frac]] of sizes.entries()) {
        const target = opening && i === 0
          ? Math.max(roundHalfEven((openBB + limpers) * cfg.big_blind), floor)
          : Math.max(roundHalfEven(top + frac * (pot + toCall)), floor);
        if (target > cfg.shove_threshold * cap || seen.has(target)) continue;
        seen.add(target);
        targets.push([label, target]);
      }
      if (!targets.length || cap - top <= cfg.allin_spr * (pot + toCall)) targets.push([ALL_IN, cap]);
      return targets;
    }

    legalActions() {
      const actions = [CALL];
      if (this.bets[this.toMove] < this.top) actions.unshift(FOLD);
      return actions.concat(this.raiseTargets().map(([label]) => label));
    }

    clone(changes) {
      return new Game(this.cfg, { ...this, bets: this.bets.slice(), invested: this.invested.slice(), ...changes });
    }

    apply(action) {
      const me = this.toMove, bit = 1 << me, n = this.cfg.players;
      const next = this.clone({ history: this.history + action, pending: this.pending & ~bit });
      if (action === FOLD) {
        next.folded = this.folded | bit;
        if (next.active().length === 1) { next.done = true; return next; }
      } else {
        let target;
        if (action === CALL) {
          target = Math.min(this.top, this.bets[me] + this.cfg.stack - this.invested[me]);
        } else {
          const found = this.raiseTargets().find(([label]) => label === action);
          if (!found) throw new Error(`Illegal action ${action}`);
          target = found[1];
          next.lastRaise = target - this.top;
          next.raises = this.raises + 1;
        }
        next.invested[me] += target - this.bets[me];
        next.bets[me] = target;
        if (next.invested[me] >= this.cfg.stack) next.allin = this.allin | bit;
        if (action !== CALL) next.pending = ((1 << n) - 1) & ~(next.folded | next.allin) & ~bit;
      }
      if (next.pending) next.advance(); else next.endStreet();
      return next;
    }

    advance() {
      const n = this.cfg.players;
      let p = this.toMove;
      for (let i = 0; i < n; i++) {
        p = (p + 1) % n;
        if ((this.pending >> p) & 1) { this.toMove = p; return; }
      }
    }

    endStreet() {
      const n = this.cfg.players;
      const live = ((1 << n) - 1) & ~(this.folded | this.allin);
      if (this.street === 3 || popcount(live) <= 1) { this.done = true; return; }
      this.street++;
      this.bets = new Array(n).fill(0);
      this.raises = 0;
      this.lastRaise = this.cfg.big_blind;
      this.pending = live;
      this.toMove = 0;
      this.advance();
      this.history += '/';
    }
  }

  /** Replay a string such as "fc/cs" from the blinds; returns the Game or throws if it is illegal. */
  function replay(cfg, line) {
    return [...line].filter((a) => a !== '/').reduce((game, a) => game.apply(a), new Game(cfg));
  }

  // ----------------------------------------------------------------------- advice

  const BOARD_SIZE = [0, 3, 4, 5];
  const STACK_BAND = [70, 140]; // effective stack (bb) within which a 100bb blueprint is a fair guide

  const ACTION_NAMES = { f: 'Fold', c: 'Call', a: 'All-in' };

  /** Describe each legal abstract action with its chip amount, for the UI. */
  function describeActions(game) {
    const targets = new Map(game.raiseTargets());
    const toCall = game.top - game.bets[game.toMove];
    return game.legalActions().map((label) => {
      if (label === FOLD) return { label, name: 'Fold', to: null };
      if (label === CALL) return { label, name: toCall ? 'Call' : 'Check', to: toCall ? game.top : null, chips: toCall };
      const to = targets.get(label);
      return { label, name: label === ALL_IN ? 'All-in' : game.top ? 'Raise' : 'Bet', to, chips: to - game.bets[game.toMove] };
    });
  }

  /** Threshold used when purification is switched on without a value (0.05 changed nothing; 0.1 gained ~23, 0.2 ~30, 0.3 ~33 bb/100). */
  const DEFAULT_PURIFY = 0.2;

  /** Zero every probability below `threshold` and renormalise (CFR tails are noise); the largest survives a too-high threshold. */
  function purifyProbs(probs, threshold) {
    if (!(threshold > 0)) return probs;
    const kept = probs.map((p) => (p >= threshold ? p : 0)), total = kept.reduce((a, b) => a + b, 0);
    if (total <= 0) { const top = probs.indexOf(Math.max(...probs)); return probs.map((_, i) => (i === top ? 1 : 0)); }
    return kept.map((p) => p / total);
  }

  /**
   * The blueprint's mix for `seat` after `line`, holding `hole` on `board`.
   * Returns { game, options: [{label, name, to, chips, prob}], pick } or { game, fallback: reason }.
   */
  function advise({ blueprint, abstraction, line, seat, hole, board, purify = 0 }) {
    const cfg = blueprint.header.cfg;
    let game;
    try { game = replay(cfg, line); } catch (e) { return { fallback: 'That betting line is not legal.' }; }
    if (game.done) return { game, fallback: 'The hand is over.' };
    if (game.toMove !== seat) return { game, fallback: 'It is not your turn in this line.' };
    if (board.length !== BOARD_SIZE[game.street]) {
      return { game, fallback: `Enter ${BOARD_SIZE[game.street]} board cards for the ${['preflop', 'flop', 'turn', 'river'][game.street]}.` };
    }
    const bucket = abstraction.bucket(hole, board);
    const probs = lookup(blueprint, seat, bucket, game.history);
    const options = describeActions(game);
    if (!probs || probs.length !== options.length) {
      return { game, fallback: 'The trained bot has not seen this exact spot yet.' };
    }
    const mix = purifyProbs(probs, purify);
    options.forEach((o, i) => { o.prob = mix[i]; });
    const pick = options.reduce((best, o) => (o.prob > best.prob ? o : best));
    return { game, bucket, options, pick };
  }

  // ---------------------------------------------------------------- off-tree sizes

  /** Pseudo-harmonic probability of reading `bet` as `low` when low < bet < high (fractions of pot + call). */
  const harmonicWeightLow = (low, high, bet) => ((high - bet) * (1 + low)) / ((high - low) * (1 + bet));

  /**
   * The tree raise label standing for an opponent raise to `toChips` that the tree does not offer: one of the two
   * bracketing tree sizes, picked at random with pseudo-harmonic weights (`rand` is a 0..1 source). Null when the
   * tree has no raise here. Call it on the Game as it stood before the raise.
   */
  function translateRaise(game, toChips, rand = Math.random) {
    const targets = game.raiseTargets();
    if (!targets.length) return null;
    const base = game.pot + game.top - game.bets[game.toMove];
    const frac = (to) => (to - game.top) / Math.max(base, 1);
    const points = targets.map(([label, to]) => [label, frac(to)]).sort((a, b) => a[1] - b[1]);
    const bet = frac(toChips);
    if (bet <= points[0][1]) return points[0][0];
    if (bet >= points[points.length - 1][1]) return points[points.length - 1][0];
    for (let i = 1; i < points.length; i++) {
      const [lowLabel, low] = points[i - 1], [highLabel, high] = points[i];
      if (bet <= high) return high === low || rand() < harmonicWeightLow(low, high, bet) ? lowLabel : highLabel;
    }
    return points[points.length - 1][0];
  }

  const SEAT_OF = { BTN: 0, SB: 1, BB: 2 };

  /**
   * The hybrid rule: the bot plays only the 3-handed pot among BTN, SB and BB, so it is asked when everyone
   * before the button has folded, at any table size. `inp` is a preflop spot in big blinds (`bb` = 1 unit),
   * `names` the table's position names. Returns `{seat, line}` (seat 0..2 in the bot's game, `line` the actions
   * so far) or `{why}` when the rules + EV advice should be used instead. Table size alone never rules it out.
   */
  function preflopPlan(inp, names, cfg) {
    const pos = names[inp.posIndex], seat = SEAT_OF[pos];
    if (seat === undefined) return { why: `you are ${pos}: the bot plays only the button and the blinds, once everyone before the button has folded` };
    const bad = applicability({ players: cfg.players, bb: inp.bb, stack: inp.stack }, cfg.players);
    if (bad) return { why: bad };
    const wide = names.length > cfg.players; // an earlier seat could be the limper or raiser
    if (seat === 0) return inp.facing === 'none' ? { seat, line: '' } : { why: 'someone before you already entered the pot' };
    if (seat === 2) return { why: 'as the big blind it needs the order of earlier actions, which are not tracked' };
    if (inp.facing === 'none') return { seat, line: 'f' };
    if (wide) return { why: 'someone entered before you and the page cannot tell whether it was the button or an earlier seat' };
    if (inp.facing === 'limp') return inp.limpers === 1 ? { seat, line: 'c' } : { why: 'more limpers than the bot\'s table has' };
    if (inp.facing === 'raise' && !inp.callers) {
      if (inp.heroBet > 0.75) return { why: 'you already have more than the blind in, so the raiser may be the big blind' };
      const game = new Game(cfg);
      const sizes = game.raiseTargets().map(([, to]) => to);
      const to = inp.raiseTo * cfg.big_blind;
      if (to > Math.max(...sizes) * 1.25 || to < Math.min(...sizes) * 0.75) return { why: `a raise to ${inp.raiseTo} BB is outside the sizes the bot knows (${sizes.map((t) => t / cfg.big_blind).join(' / ')} BB)` };
      const label = translateRaise(game, Math.round(to), () => 0.5); // the nearest of the bot's sizes, no dice
      return label ? { seat, line: label } : { why: 'the bot has no raise to match here' };
    }
    return { why: 'this raise pattern is outside the bot\'s tree' };
  }

  /** Null when the blueprint applies, otherwise why not. */
  function applicability({ players, bb, stack }, seats = 3) {
    if (players !== seats) return `The trained bot only plays ${seats}-handed. Set "Players dealt in" to ${seats}.`;
    const depth = stack / bb;
    if (!(depth >= STACK_BAND[0] && depth <= STACK_BAND[1])) {
      return `The trained bot assumes about 100bb stacks (yours is ${Math.round(depth)}bb).`;
    }
    return null;
  }

  /** Gunzip with the browser's DecompressionStream and parse. */
  async function loadBlueprint(url, fetchFn = fetch) {
    const response = await fetchFn(url);
    if (!response.ok) throw new Error(`Could not load ${url} (${response.status})`);
    const stream = response.body.pipeThrough(new DecompressionStream('gzip'));
    return parseBlueprint(new Uint8Array(await new Response(stream).arrayBuffer()));
  }

  return {
    parseBlueprint, lookup, makeAbstraction, Game, replay, describeActions, advise, applicability, preflopPlan, loadBlueprint,
    purifyProbs, DEFAULT_PURIFY, translateRaise, harmonicWeightLow,
    ACTION_NAMES, STACK_BAND, EXPECTED_ABSTRACTION, FORMAT_VERSION,
  };
});
