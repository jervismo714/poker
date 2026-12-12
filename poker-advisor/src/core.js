/*
 * Poker advisor core: hand evaluation, preflop ranges, Monte Carlo equity
 * against estimated opponent ranges, and decision rules.
 *
 * Cards are integers 0..51: rank * 4 + suit, rank 0 = deuce .. 12 = ace.
 * All opponent-range numbers live in PROFILES and OPEN_PCT: they are
 * assumptions, not solved strategies.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.PokerCore = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const RANKS = '23456789TJQKA';
  const SUITS = 'cdhs';
  const CATEGORY_NAMES = [
    'High card', 'Pair', 'Two pair', 'Three of a kind', 'Straight',
    'Flush', 'Full house', 'Four of a kind', 'Straight flush',
  ];
  const BASE = 371293; // 13^5, category multiplier

  const parseCard = (text) => RANKS.indexOf(text[0]) * 4 + SUITS.indexOf(text[1]);
  const parseCards = (text) => (text.trim() ? text.trim().split(/\s+/).map(parseCard) : []);
  const cardName = (c) => RANKS[c >> 2] + SUITS[c & 3];

  // ---------------------------------------------------------------- evaluator

  function straightHigh(mask) {
    for (let hi = 12; hi >= 4; hi--) {
      const run = 31 << (hi - 4);
      if ((mask & run) === run) return hi;
    }
    return (mask & 0x100F) === 0x100F ? 3 : -1; // wheel: A-2-3-4-5
  }

  function pack(ranks) {
    let v = 0;
    for (let i = 0; i < 5; i++) v = v * 13 + (i < ranks.length ? ranks[i] : 0);
    return v;
  }

  function topRanks(mask, n) {
    const out = [];
    for (let r = 12; r >= 0 && out.length < n; r--) if (mask & (1 << r)) out.push(r);
    return out;
  }

  /** Score of the best 5-card hand among 3..7 cards; higher is better. */
  function evaluate(cards) {
    const rc = new Array(13).fill(0);
    const suitMask = [0, 0, 0, 0];
    const suitCount = [0, 0, 0, 0];
    let allMask = 0;
    for (const c of cards) {
      const r = c >> 2, s = c & 3;
      rc[r]++;
      suitMask[s] |= 1 << r;
      suitCount[s]++;
      allMask |= 1 << r;
    }

    const flushSuit = suitCount.findIndex((n) => n >= 5);
    if (flushSuit >= 0) {
      const sf = straightHigh(suitMask[flushSuit]);
      if (sf >= 0) return 8 * BASE + sf;
    }

    let quad = -1;
    const trips = [], pairs = [];
    for (let r = 12; r >= 0; r--) {
      if (rc[r] === 4) quad = r;
      else if (rc[r] === 3) trips.push(r);
      else if (rc[r] === 2) pairs.push(r);
    }
    const kickers = (exclude, n) => {
      let m = allMask;
      for (const r of exclude) m &= ~(1 << r);
      return topRanks(m, n);
    };

    if (quad >= 0) return 7 * BASE + pack([quad, ...kickers([quad], 1)]);
    if (trips.length && (trips.length > 1 || pairs.length)) {
      const pair = Math.max(trips[1] ?? -1, pairs[0] ?? -1);
      return 6 * BASE + pack([trips[0], pair]);
    }
    if (flushSuit >= 0) return 5 * BASE + pack(topRanks(suitMask[flushSuit], 5));
    const st = straightHigh(allMask);
    if (st >= 0) return 4 * BASE + st;
    if (trips.length) return 3 * BASE + pack([trips[0], ...kickers([trips[0]], 2)]);
    if (pairs.length >= 2) {
      const [a, b] = pairs;
      return 2 * BASE + pack([a, b, ...kickers([a, b], 1)]);
    }
    if (pairs.length) return 1 * BASE + pack([pairs[0], ...kickers([pairs[0]], 3)]);
    return pack(topRanks(allMask, 5));
  }

  const categoryOf = (score) => Math.floor(score / BASE);

  // ----------------------------------------------------- preflop hand classes

  function chenScore(hi, lo, suited) {
    const points = (r) => (r === 12 ? 10 : r === 11 ? 8 : r === 10 ? 7 : r === 9 ? 6 : (r + 2) / 2);
    if (hi === lo) return Math.max(5, points(hi) * 2);
    let s = points(hi) + (suited ? 2 : 0);
    const gap = hi - lo - 1;
    s -= [0, 1, 2, 4][gap] ?? 5;
    if (gap <= 1 && hi < 10) s += 1;
    return Math.ceil(s);
  }

  function buildClasses() {
    const classes = [];
    for (let hi = 12; hi >= 0; hi--) {
      for (let lo = hi; lo >= 0; lo--) {
        const variants = hi === lo ? [false] : [true, false];
        for (const suited of variants) {
          const combos = [];
          for (let s1 = 0; s1 < 4; s1++) {
            for (let s2 = 0; s2 < 4; s2++) {
              if (hi === lo ? s2 <= s1 : (s1 === s2) !== suited) continue;
              combos.push([hi * 4 + s1, lo * 4 + s2]);
            }
          }
          classes.push({
            label: RANKS[hi] + RANKS[lo] + (hi === lo ? '' : suited ? 's' : 'o'),
            hi, lo, suited, pair: hi === lo, combos,
            key: chenScore(hi, lo, suited) * 1000 + hi * 40 + lo * 3 + (suited ? 1 : 0),
          });
        }
      }
    }
    classes.sort((a, b) => b.key - a.key);
    let seen = 0;
    for (const c of classes) {
      seen += c.combos.length;
      c.pct = (seen / 1326) * 100; // cumulative percentile, includes the class itself
    }
    return classes;
  }

  const CLASSES = buildClasses();
  const CLASS_BY_LABEL = Object.fromEntries(CLASSES.map((c) => [c.label, c]));

  function classOf(hole) {
    const [a, b] = hole[0] >> 2 >= hole[1] >> 2 ? hole : [hole[1], hole[0]];
    const suited = (a & 3) === (b & 3);
    const hi = a >> 2, lo = b >> 2;
    return CLASS_BY_LABEL[RANKS[hi] + RANKS[lo] + (hi === lo ? '' : suited ? 's' : 'o')];
  }

  // ------------------------------------------------------------ range objects

  /** Weighted combo list for the top `pct` percent of hands, minus dead cards. */
  function buildRange(pct, dead, weight) {
    const a = [], b = [], cum = [];
    let total = 0;
    for (const cls of CLASSES) {
      if (cls.pct - cls.combos.length / 13.26 >= pct) break;
      for (const [c1, c2] of cls.combos) {
        if (dead[c1] || dead[c2]) continue;
        const w = weight ? weight(c1, c2) : 1;
        if (w <= 0) continue;
        total += w;
        a.push(c1); b.push(c2); cum.push(total);
      }
    }
    return { a, b, cum, total };
  }

  function sampleCombo(range, rng) {
    const x = rng() * range.total;
    let lo = 0, hi = range.cum.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (range.cum[mid] > x) hi = mid; else lo = mid + 1;
    }
    return lo;
  }

  // ------------------------------------------------------------------- equity

  function mulberry32(seed) {
    let t = seed >>> 0;
    return () => {
      t = (t + 0x6D2B79F5) >>> 0;
      let r = Math.imul(t ^ (t >>> 15), 1 | t);
      r ^= r + Math.imul(r ^ (r >>> 7), 61 | r);
      return ((r ^ (r >>> 14)) >>> 0) / 4294967296;
    };
  }

  /**
   * Monte Carlo equity of `hole` on `board` against one range per opponent.
   * Ties split the pot. Returns { equity, stderr }.
   */
  function equity({ hole, board, ranges, iterations = 8000, rng = Math.random }) {
    const missing = 5 - board.length;
    const used = new Uint8Array(52);
    const cards = [...hole, ...board];
    for (const c of cards) used[c] = 1;
    const mine = cards.concat(new Array(missing).fill(0));
    const nOpp = ranges.length;
    const oppScore = new Array(nOpp);
    const taken = [];
    let sum = 0, sumSq = 0, done = 0;

    for (let i = 0; i < iterations; i++) {
      taken.length = 0;
      let ok = true;
      for (let o = 0; o < nOpp && ok; o++) {
        const r = ranges[o];
        let tries = 0, idx;
        do {
          idx = sampleCombo(r, rng);
          tries++;
        } while ((used[r.a[idx]] || used[r.b[idx]]) && tries < 30);
        if (used[r.a[idx]] || used[r.b[idx]]) { ok = false; break; }
        used[r.a[idx]] = used[r.b[idx]] = 1;
        taken.push(r.a[idx], r.b[idx]);
        oppScore[o] = idx;
      }
      if (ok) {
        const run = [];
        while (run.length < missing) {
          const c = (rng() * 52) | 0;
          if (!used[c]) { used[c] = 1; run.push(c); taken.push(c); }
        }
        const full = cards.concat(run);
        const myScore = evaluate(full);
        let best = -1, tied = 0;
        for (let o = 0; o < nOpp; o++) {
          const r = ranges[o];
          const s = evaluate([r.a[oppScore[o]], r.b[oppScore[o]], ...board, ...run]);
          if (s > best) { best = s; tied = 1; } else if (s === best) tied++;
        }
        const share = myScore > best ? 1 : myScore === best ? 1 / (tied + 1) : 0;
        sum += share; sumSq += share * share; done++;
      }
      for (const c of taken) used[c] = 0;
    }
    const p = sum / done;
    return { equity: p, stderr: Math.sqrt(Math.max(sumSq / done - p * p, 0) / done) };
  }

  const deadMask = (cards) => {
    const m = new Uint8Array(52);
    for (const c of cards) m[c] = 1;
    return m;
  };

  // ------------------------------------------------------- hand descriptions

  function hasDraw(hole, board) {
    if (board.length < 3 || board.length > 4) return null;
    const all = [...hole, ...board];
    for (let s = 0; s < 4; s++) {
      if (all.filter((c) => (c & 3) === s).length >= 4 && hole.some((c) => (c & 3) === s)) return 'flush draw';
    }
    const mask = all.reduce((m, c) => m | (1 << (c >> 2)), 0);
    let outs = 0;
    for (let r = 0; r < 13; r++) if (!(mask & (1 << r)) && straightHigh(mask | (1 << r)) >= 0) outs++;
    return outs >= 2 ? 'open-ended straight draw' : outs === 1 ? 'gutshot' : null;
  }

  function describeHand(hole, board) {
    if (board.length < 3) return classOf(hole).label;
    const score = evaluate([...hole, ...board]);
    const cat = categoryOf(score);
    const boardCat = categoryOf(evaluate(board));
    let name = CATEGORY_NAMES[cat];
    if (cat === 1 && boardCat === 0) {
      const top = Math.max(...board.map((c) => c >> 2));
      const pairRank = Math.floor((score % BASE) / 13 ** 4);
      const pocket = hole[0] >> 2 === hole[1] >> 2;
      name = pocket ? (pairRank > top ? 'Overpair' : 'Underpair') : pairRank === top ? 'Top pair' : pairRank > Math.min(...board.map((c) => c >> 2)) ? 'Middle pair' : 'Bottom pair';
    } else if (cat <= boardCat) {
      name = cat === 0 ? 'No made hand' : `${name} (on the board)`;
    }
    const draw = hasDraw(hole, board);
    return draw ? `${name} + ${draw}` : name;
  }

  // ----------------------------------------------------------- assumptions

  // Percent of hands an opponent is assumed to hold, by how loose the table is.
  const PROFILES = {
    tight:  { postflopRaised: 14, postflopLimped: 35, raiser: 10, threeBet: 3, call: 8,  fourBet: 1.5, continue: 4 },
    normal: { postflopRaised: 20, postflopLimped: 50, raiser: 15, threeBet: 4,   call: 12, fourBet: 2.5, continue: 6 },
    loose:  { postflopRaised: 30, postflopLimped: 70, raiser: 25, threeBet: 6,   call: 17, fourBet: 3.5, continue: 9 },
  };

  // `profile` is a name above, or a ready-made object of the same fields (the mirror helper's read of the villains).
  const profileOf = (profile) => (profile && typeof profile === 'object' ? profile : PROFILES[profile]);
  const profileName = (profile) => (profile && typeof profile === 'object' ? profile.name || 'custom' : profile);

  // Open-raise percent by number of players still to act behind you (SB = 1, BTN = 2).
  const OPEN_PCT = { 1: 40, 2: 45, 3: 30, 4: 22, 5: 18, 6: 15, 7: 13, 8: 12 };
  const HEADS_UP_OPEN_PCT = 75;

  // Three or fewer players: every open comes from the button or the small blind, so it is a steal with a wide range
  // (OPEN_PCT 40-45%). The full-table defence (big blind about 22%, opener folding about 85% to a re-raise) lost
  // +82 bb/100 at 3 players to a bot that raises every hand and bets the flop once. At these tables the blinds defend
  // the top SHORT_DEFEND% (re-raising the top SHORT_3BET%) against a 2.5bb open, scaled by the open size, and an
  // opener continues against a re-raise with SHORT_CONTINUE times the profile's share.
  const SHORT_TABLE = 3;
  const SHORT_DEFEND = { BB: 50, SB: 25 };
  const SHORT_3BET = { BB: 12, SB: 10 };
  const SHORT_CONTINUE = 3.5, SHORT_FOUR_BET = 1.6;

  function positionNames(players) {
    if (players === 2) return ['SB/BTN', 'BB'];
    const tail = ['HJ', 'CO', 'BTN', 'SB', 'BB'];
    const early = Math.max(players - tail.length, 0);
    const lead = Array.from({ length: Math.max(early - 1, 0) }, (_, i) => (i ? `UTG+${i}` : 'UTG'));
    const names = early === 0 ? [] : early === 1 ? ['UTG'] : [...lead, 'LJ'];
    return [...names, ...tail].slice(-players);
  }

  // ------------------------------------------------------------ preflop advice

  const clamp = (x, lo, hi) => Math.min(Math.max(x, lo), hi);
  const pctText = (p) => (p < 10 ? p.toFixed(1) : Math.round(p)) + '%';

  /** Stack depth in big blinds: 'deep' (> 50), 'mid' (20-50) or 'short' (< 20; jam-or-fold below 15). Each tier changes sizes and calling ranges. */
  const depthOf = (stackBB) => (stackBB > 50 ? 'deep' : stackBB >= 20 ? 'mid' : 'short');
  const COMMIT_SHARE = { deep: 0.45, mid: 0.33, short: 0.33 }; // a raise this large a share of the stack is a jam: the rest cannot be folded away

  function shoveRange(stackBB) {
    return stackBB <= 8 ? 50 : stackBB <= 12 ? 35 : 25;
  }

  /**
   * facing: 'none' | 'limp' | 'raise' | 'threebet'
   * raiseTo is the largest bet on the table in chips (raise or re-raise).
   * Optional `posted` (chips already in this street) and `pot` override the
   * estimates made from position and the action summary.
   */
  function preflopAdvice(inp) {
    const { hole, players, posIndex, bb, stack, facing, profile = 'normal' } = inp;
    const limpers = facing === 'limp' ? inp.limpers ?? 0 : 0;
    const callers = facing === 'raise' ? inp.callers ?? 0 : 0;
    const raiseTo = inp.raiseTo ?? 0;
    const P = profileOf(profile);
    const cls = classOf(hole);
    const names = positionNames(players);
    const pos = names[posIndex];
    const behind = players - 1 - posIndex;
    const isBB = pos === 'BB', isSB = pos === 'SB' || pos === 'SB/BTN';
    const late = !isBB && !isSB && behind <= 3;
    const stackBB = stack / bb;
    const posted = inp.posted ?? (isBB ? bb : isSB ? bb / 2 : 0);
    const why = [`${cls.label} is in the top ${pctText(cls.pct)} of starting hands (Chen-score ordering).`];
    const out = (action, amount, headline) => ({ street: 'preflop', action, amount, headline, why, handClass: cls.label, pct: cls.pct });
    const chipRound = (x) => (bb < 10 ? Math.round(x * 10) / 10 : Math.round(x)); // chips when the page counts chips, 0.1 BB when it counts BB
    const depth = depthOf(stackBB);
    const commitShare = (inp.callers ?? 0) > 0 || facing !== 'raise' ? COMMIT_SHARE.deep : COMMIT_SHARE[depth]; // callers already in make a 3-bet bigger without it being a commitment: jam only heads-up
    const raiseOrJam = (size) => (size >= stack * commitShare ? out('ALL-IN', stack, `All-in for ${Math.round(stack)}`) : out('RAISE', chipRound(size), `Raise to ${chipRound(size)}`));
    const short = stackBB <= 15;

    if (facing === 'none' || facing === 'limp') {
      const heads = players === 2 && posIndex === 0;
      const openPct = heads ? HEADS_UP_OPEN_PCT : OPEN_PCT[Math.min(behind, 8)];
      const raisePct = limpers ? Math.max(openPct * 0.75, 8) : openPct;
      why.push(`${pos} with ${players} players: raise-first-in range is about the top ${pctText(raisePct)}${limpers ? ` (tightened for ${limpers} limper${limpers > 1 ? 's' : ''})` : ''}.`);
      const checkOr = (action, headline) => (isBB && action === 'FOLD' ? out('CHECK', 0, 'Check') : out(action, 0, headline));
      if (short) {
        why.push(`Short stack (${stackBB.toFixed(0)}bb): raise-or-fold, shoving the top ${shoveRange(stackBB)}%.`);
        return cls.pct <= shoveRange(stackBB) ? out('ALL-IN', stack, `All-in for ${Math.round(stack)}`) : checkOr('FOLD', 'Fold');
      }
      if (cls.pct <= raisePct) {
        const sizeBB = (depth !== 'deep' ? (late || isSB ? 2 : 2.5) : late || isSB ? 2.5 : 3) + limpers;
        why.push(`Open to ${sizeBB}bb${limpers ? ' (plus 1bb per limper)' : ''}${depth !== 'deep' ? `: a smaller open at ${stackBB.toFixed(0)}bb keeps the stack-to-pot ratio playable` : ''}.`);
        return raiseOrJam(sizeBB * bb);
      }
      const speculative = cls.pair || cls.suited;
      if (limpers && speculative && cls.pct <= 45 && stackBB >= 25) {
        why.push('Cheap to see a flop with a pair or suited hand when stacks are deep.');
        return isBB ? out('CHECK', 0, 'Check') : out('CALL', bb, 'Limp along');
      }
      if (isSB && !limpers && cls.pct <= 55) {
        why.push('Small blind completes with hands too good to fold, too weak to raise.');
        return out('CALL', bb / 2, 'Complete the small blind');
      }
      return checkOr('FOLD', 'Fold');
    }

    const R = raiseTo / bb;
    const callCost = Math.min(stack, raiseTo - posted);
    const pot = inp.pot ?? 1.5 * bb + raiseTo * (1 + callers) + limpers * bb;
    const needed = callCost / (pot + callCost);
    why.push(`Calling ${Math.round(callCost)} into about ${Math.round(pot)} needs ${(needed * 100).toFixed(0)}% equity.`);

    const shortTable = players <= SHORT_TABLE;
    if (facing === 'raise') {
      const blind = isBB ? 'BB' : isSB ? 'SB' : null;
      const steal = shortTable && blind && callers === 0; // a blind against a steal: defend wide
      const loose = P.call / PROFILES.normal.call; // a tight or loose profile shifts the short-table ranges with it
      const threeBet = steal ? SHORT_3BET[blind] * loose : P.threeBet;
      const callPct = steal
        ? SHORT_DEFEND[blind] * loose * clamp(2.5 / R, 0.6, 1.2)
        : P.call * clamp(3 / R, 0.5, 1.5) * (isBB ? 1.4 : isSB ? 0.8 : late ? 1.25 : 1) * (1 + 0.15 * Math.min(callers, 3));
      if (steal) why.push(`${players} players: the opener is stealing from the button or small blind, so the ${blind === 'BB' ? 'big' : 'small'} blind defends wide.`);
      // Implied odds: suited and paired hands win big pots only when stacks are deep behind the call; shallow, they are worth less.
      const speculative = cls.pair || cls.suited;
      const impliedOdds = !speculative ? 1 : depth === 'deep' && stackBB >= 80 && callCost * 15 <= stack ? 0.85 : depth !== 'deep' && stack < 15 * callCost ? 1.3 : 1;
      const callPctStack = callPct / impliedOdds;
      why.push(`Assuming a ${profileName(profile)} table: re-raise the top ${pctText(threeBet)}, call the top ${pctText(callPctStack)} against a ${R.toFixed(1)}bb raise.`);
      if (impliedOdds !== 1) why.push(impliedOdds < 1 ? `Deep (${stackBB.toFixed(0)}bb): a ${cls.pair ? 'pair' : 'suited hand'} has the implied odds to call a little wider.` : `Only ${(stack / callCost).toFixed(0)}x the price behind: a ${cls.pair ? 'pair' : 'suited hand'} lacks the implied odds, so it needs a stronger hand to call.`);
      if (short || raiseTo >= stack) {
        const jam = raiseTo >= stack ? callPct : shoveRange(stackBB) * 0.6;
        why.push(raiseTo >= stack ? 'They are all-in: it is a pure call-or-fold.' : `Short stack (${stackBB.toFixed(0)}bb): shove or fold.`);
        return cls.pct <= jam ? out(raiseTo >= stack ? 'CALL' : 'ALL-IN', callCost, raiseTo >= stack ? 'Call all-in' : `All-in for ${Math.round(stack)}`) : out('FOLD', 0, 'Fold');
      }
      if (cls.pct <= threeBet) {
        const mult = depth === 'deep' ? (late ? 3 : 4) : depth === 'mid' ? (late ? 2.5 : 3) : 2.5; // shallower: a smaller re-raise already commits the stack
        const size = mult * raiseTo + raiseTo * callers;
        why.push(size >= stack * commitShare ? `Re-raising to ${(size / bb).toFixed(0)}bb would commit about ${Math.round((100 * size) / stack)}% of your ${stackBB.toFixed(0)}bb: just jam.` : `Re-raise to about ${(size / bb).toFixed(0)}bb (${late ? 'in position' : 'out of position'} sizing, ${depth} stack).`);
        return raiseOrJam(size);
      }
      if (cls.pct <= callPctStack) return out('CALL', callCost, `Call ${Math.round(callCost)}`);
      return out('FOLD', 0, 'Fold');
    }

    // facing a re-raise. At a short table the hero who opened (a raise of at most 4bb in front, or the button when the
    // page gives no amount) stole with a wide range, and folding most of it to every re-raise gives the steal away.
    const opened = inp.posted !== undefined ? posted > bb && posted <= 4 * bb : !isBB && !isSB;
    const stole = shortTable && opened;
    const cont = P.continue * (stole ? SHORT_CONTINUE : 1) * clamp(8 / Math.max(R, 4), 0.6, 1.4);
    const fourBet = P.fourBet * (stole ? SHORT_FOUR_BET : 1);
    why.push(`Against a re-raise${stole ? ' of your steal' : ''}: 4-bet/jam the top ${pctText(fourBet)}, continue with the top ${pctText(cont)}.`);
    if (raiseTo >= stack) {
      return cls.pct <= cont ? out('CALL', callCost, 'Call all-in') : out('FOLD', 0, 'Fold');
    }
    if (cls.pct <= fourBet || (stackBB <= 30 && cls.pct <= 6)) {
      const size = raiseTo * 2.3;
      return raiseOrJam(size);
    }
    return cls.pct <= cont ? out('CALL', callCost, `Call ${Math.round(callCost)}`) : out('FOLD', 0, 'Fold');
  }

  /** Reference equities shown next to a preflop decision. */
  function preflopEquityNotes({ hole, facing, profile = 'normal', iterations = 6000, rng }) {
    const dead = deadMask(hole);
    const share = (range) => equity({ hole, board: [], ranges: [range], iterations, rng }).equity;
    const notes = [`Equity against one random hand: ${(share(buildRange(100, dead)) * 100).toFixed(0)}%.`];
    if (facing === 'raise' || facing === 'threebet') {
      const P = profileOf(profile);
      const pct = facing === 'raise' ? P.raiser : P.continue;
      notes.push(`Equity against the top ${pct}% (assumed range of the ${facing === 'raise' ? 'raiser' : 're-raiser'}): ${(share(buildRange(pct, dead)) * 100).toFixed(0)}%.`);
    }
    return notes;
  }

  // ----------------------------------------------------------- postflop advice

  /** Weight for an opponent who bet: how likely each holding is to bet this much. */
  function bettorWeight(board, betToPot) {
    const boardCat = categoryOf(evaluate(board));
    const w = betToPot <= 0.4 ? { air: 0.5, draw: 0.8, pair: 0.9 }
      : betToPot <= 0.8 ? { air: 0.3, draw: 0.75, pair: 0.75 }
      : betToPot <= 1.1 ? { air: 0.2, draw: 0.6, pair: 0.5 }
      : { air: 0.15, draw: 0.5, pair: 0.35 };
    return (c1, c2) => {
      const cat = categoryOf(evaluate([c1, c2, ...board]));
      if (cat >= 2 && cat > boardCat) return 1;
      if (cat === 1 && cat > boardCat) return w.pair;
      return hasDraw([c1, c2], board) ? w.draw : w.air;
    };
  }

  function postflopAdvice(inp) {
    const { hole, board, opponents, pot, toCall, stack, profile = 'normal', preflopRaised = true } = inp;
    const iterations = inp.iterations ?? 10000;
    const P = profileOf(profile);
    const rangePct = preflopRaised ? P.postflopRaised : P.postflopLimped;
    const dead = deadMask([...hole, ...board]);
    const facingBet = toCall > 0;
    const prior = pot - toCall;
    const betToPot = facingBet && prior > 0 ? toCall / prior : 1;

    const ranges = [];
    for (let i = 0; i < opponents; i++) {
      ranges.push(buildRange(rangePct, dead, i === 0 && facingBet ? bettorWeight(board, betToPot) : null));
    }
    const { equity: eq, stderr } = equity({ hole, board, ranges, iterations, rng: inp.rng });
    const fair = 1 / (opponents + 1);
    const edge = (eq - fair) / (1 - fair);
    const cost = Math.min(toCall, stack);
    const needed = facingBet ? cost / (pot + cost) : 0;
    const draw = hasDraw(hole, board);
    const hand = describeHand(hole, board);
    const pctEq = (x) => (x * 100).toFixed(0) + '%';
    const why = [
      `Hand: ${hand}.`,
      `Equity ${pctEq(eq)} (±${(stderr * 200).toFixed(0)}) against ${opponents} opponent${opponents > 1 ? 's' : ''}; an even share would be ${pctEq(fair)}.`,
      `Opponents assumed to hold the top ${rangePct}% of hands (${preflopRaised ? 'raised' : 'limped'} pot, ${profileName(profile)} table)` +
        (facingBet ? `; the bettor's range is narrowed to hands that would bet ${(betToPot * 100).toFixed(0)}% of the pot.` : '.'),
    ];
    // Stack-to-pot ratio: low SPR means a decent hand is already committed; high SPR means stacking off needs a much stronger one.
    const spr = pot > 0 ? stack / pot : Infinity;
    const sprTier = spr < 3 ? 'low' : spr > 8 ? 'high' : 'mid';
    if (sprTier !== 'mid') why.push(`Stack-to-pot ratio ${spr.toFixed(1)} (${sprTier}): ${sprTier === 'low' ? 'a good hand is committed, so get the money in' : 'deep behind, so only big hands should stack off'}.`);
    const out = (action, headline, sizing) => ({ street: 'postflop', action, headline, sizing, equity: eq, stderr, needed, edge, hand, spr, why });

    if (facingBet) {
      why.push(`Pot odds: calling ${Math.round(cost)} into ${Math.round(pot)} needs ${pctEq(needed)} equity.`);
      if (edge >= 0.55) {
        const raiseTo = Math.round(toCall * 3);
        return raiseTo >= stack * 0.6
          ? out('ALL-IN', `All-in for ${Math.round(stack)}`, 'Far ahead of the range that bets: get the money in.')
          : out('RAISE', `Raise to about ${raiseTo}`, 'Raise to about 3x their bet for value.');
      }
      const stackOff = cost >= stack * 0.6 && spr >= 3; // the call puts most of a deep stack in: reverse implied odds make a thin edge costly
      const margin = sprTier === 'low' ? 0 : stackOff ? 0.08 : 0.03;
      if (eq >= needed + margin) return out('CALL', `Call ${Math.round(cost)}`, `Equity beats the price by ${((eq - needed) * 100).toFixed(0)} points.`);
      if (draw && board.length === 3 && eq >= needed - 0.04) return out('CALL', `Call ${Math.round(cost)}`, 'Close on price; drawing hands get paid when they hit. Fold if the bet grows.');
      if (stackOff && eq >= needed + 0.03) return out('FOLD', 'Fold', `Equity beats the price, but this call puts ${Math.round((100 * cost) / stack)}% of a deep stack in with a thin edge: not enough to stack off.`);
      return out('FOLD', 'Fold', `Equity is ${((needed - eq) * 100).toFixed(0)} points short of what the call needs.`);
    }

    const bet = (lo, hi) => `${Math.round(pot * lo)}–${Math.round(pot * hi)} (${Math.round(lo * 100)}–${Math.round(hi * 100)}% of pot)`;
    const sized = (frac, headline, text) => ({ ...out('BET', headline, text), betFrac: frac }); // betFrac: the bet's size as a share of the pot
    if (sprTier === 'low' && opponents <= 1 && edge >= 0.3) return out('ALL-IN', `All-in for ${Math.round(stack)}`, `Low stack-to-pot ratio (${spr.toFixed(1)}): with this much equity the stack is going in anyway, so jam now.`);
    if (edge >= 0.55) return sized(0.75, 'Bet for value', `Bet ${bet(0.66, 0.85)}. Charge draws and weaker pairs.`);
    if (edge >= 0.3) return sized(0.4, 'Bet for value, smaller', `Bet ${bet(0.33, 0.5)}. Ahead of most calling hands but not a monster.`);
    if (draw && opponents <= 2 && edge >= 0.05) return sized(0.4, 'Semi-bluff (or check)', `A ${bet(0.33, 0.5)} bet wins now and keeps outs when called; checking is fine too.`);
    return out('CHECK', 'Check', edge < 0.1 ? 'Not enough equity to bet; take a free card or showdown.' : 'Medium strength: check and call a small bet.');
  }

  // ------------------------------------------------------- expected value per action
  //
  // A rough model, in chips, relative to folding right now (chips already in the pot are sunk, so Fold = 0):
  //   Call  = equity * (pot after calling) - price;   Check = equity * pot
  //   Bet / raise to R = P(everyone folds) * pot
  //                    + P(someone continues) * ( P(re-raised) * (-what we put in)
  //                                             + P(called) * (equity vs the callers * final pot - R) )
  // It is deliberately cautious about aggression, because fold equity is the part a rules-of-thumb model gets
  // most wrong: each opponent folds at most half the time, and less for bets above the pot (a jam is not
  // folded to like a pot-sized bet); every player still in the hand (limpers, callers, players behind) has to
  // fold; opponents sometimes re-raise; and the equity when called is measured against a stronger range.
  // Ignored: later streets, position, how well each hand realises its equity, rake. The final pot counts one
  // caller, while equity is measured against everyone who calls.

  const MAX_FOLD = 0.5; // postflop: the most that folds to one bet, however big (a jam is not folded to like a pot-sized bet)
  const OPEN_MULTS = [2, 2.2, 2.5, 3, 3.5, 4, 5]; // preflop open sizes tried (bb, plus one bb per limper)
  const REPEAT_MULTS = [2.2, 2.5, 3, 4]; // re-raise sizes tried, as multiples of the bet faced
  const SIZE_FRACS = [1 / 3, 0.5, 2 / 3, 0.75, 1, 1.25, 1.5, 2]; // postflop bet sizes tried in the ladder, as fractions of the pot
  const JAM_ROW_SPR = 2; // facing a bet, an all-in row is shown only below this stack-to-pot ratio (or when it is the suggestion)
  const FACING_FOLD = 0.8; // a player who already bet folds less to a raise
  const PRICE_FOLD = 1.2; // facing a raise: the opener folds to a re-raise about this many times the share their pot odds ask of them
  const SQUEEZE = 0.6; // a player still to act re-raises a raise and a call about this many times the profile's 3-bet share
  const REALIZE = 0.9; // preflop: a hand realises about this share of its raw equity when it is not the aggressor in position
  // Opening a pot: the blinds defend far more often than players with position on the field, so folding is not
  // (1 - call%) per player, and the range that calls is as wide as the defence frequency (a big blind defending
  // a third of the time holds far more than the top 12%). `callPct` is that range, weighted by who is likely to call.
  // Low-stakes blinds call far more than the field (BlackRain79 cheat sheet: "low stakes players love to call"); the 3bb
  // open was rated +EV with 92% of hands on the button and 61% in the cutoff before these were raised from 3 and 1.
  const BLIND_DEFEND = { BB: 4, SB: 1.5 }; // times the profile's call share
  const BB_VS_SB_DEFEND = 6; // the big blind defends most against a small-blind open (capped at 60% below)
  const STEAL_3BET = 2; // the blinds re-raise this many times the profile's 3-bet share against a cutoff, button or small-blind open
  const openDefence = (P, players, posIndex) => {
    const names = positionNames(players);
    let fold = 1, weight = 0, pctSum = 0;
    for (let i = posIndex + 1; i < players; i++) {
      const mult = names[i] === 'BB' && names[posIndex] === 'SB' ? BB_VS_SB_DEFEND : BLIND_DEFEND[names[i]] ?? 1;
      const defend = Math.min(0.6, (P.call / 100) * mult);
      const w = fold * defend; // chance this seat is the first to continue
      fold *= 1 - defend;
      weight += w; pctSum += w * defend * 100;
    }
    return { fold, callPct: weight ? pctSum / weight : P.call };
  };
  const foldShare = (add, pot, overbet = 1) => Math.min(MAX_FOLD, add / (pot + add)) * Math.min(1, (overbet * pot) / Math.max(add, 1e-9));
  const aggressiveEV = ({ pAll, pot, reRaise = 0, eqCalled, finalPot, put, lostIfReraised = 0, reRaiseEV = -lostIfReraised }) =>
    pAll * pot + (1 - pAll) * (reRaise * reRaiseEV + (1 - reRaise) * (eqCalled * finalPot - put));

  // The size ladder: the same EV model priced at other sizes. Anchored on the headline row (identical EV at its own
  // size). A bigger raise is continued against less often and by a tighter range; a smaller one by more and wider.
  const CONTINUE_EXP = 0.35, RANGE_EXP = 0.6;
  const sizeShift = (add, addRef) => { const k = addRef / Math.max(add, 1e-9); return { cont: Math.pow(k, CONTINUE_EXP), range: Math.pow(k, RANGE_EXP) }; };
  const LADDER_SEED = 7919;
  const LADDER_ITERATIONS = 1000; // shared draws keep the curve smooth, so the ladder needs far fewer than the headline rows
  const LADDER_JAM_BB = 25; // preflop: the ladder offers the jam only at or below this stack, like the chart's jam zone
  const sameSize = (a, b) => Math.abs(a - b) < 0.005;
  /**
   * Prices every ladder size with the same random draws (so the curve across sizes is smooth, not Monte-Carlo noise),
   * then shifts the curve so the advised size shows exactly the headline row's EV.
   */
  function anchorLadder(entries, advisedAmount, advisedEV) {
    const ref = entries.find((e) => advisedAmount != null && sameSize(e.amount, advisedAmount));
    const shift = ref && advisedEV != null ? advisedEV - ref.ev : 0;
    return entries.map((e) => ({ ...e, ev: e.ev + shift }));
  }
  /** A size that is also a main row shows that row's EV, so one bet never has two numbers on screen. */
  const withRowEVs = (entries, rows) => entries.map((e) => { const row = rows.find((r) => r.amount != null && sameSize(r.amount, e.amount)); return row ? { ...e, ev: row.ev } : e; });
  /** Sorts ladder rows best first (ties keep the smaller size first), dropping repeats of one chip amount. */
  function finishLadder(rows, advisedAmount) {
    const seen = new Set();
    const out = rows.filter((r) => { const k = Math.round(r.amount * 100); if (seen.has(k)) return false; seen.add(k); return true; })
      .map((r) => ({ ...r, advised: advisedAmount != null && sameSize(r.amount, advisedAmount) }));
    return out.sort((a, b) => b.ev - a.ev || a.amount - b.amount);
  }

  /** `{rows: [{key, label, ev}], baseline, sizes}` for a postflop spot; `res` is postflopAdvice's answer for the same input. */
  function postflopEVs(inp, res) {
    const { hole, board, opponents, pot, toCall, stack, profile = 'normal', preflopRaised = true } = inp;
    const rangePct = profileOf(profile)[preflopRaised ? 'postflopRaised' : 'postflopLimped'];
    const dead = deadMask([...hole, ...board]);
    const facing = toCall > 0;
    const prior = pot - toCall;
    const betToPot = facing && prior > 0 ? toCall / prior : 1;
    const eq = res.equity;
    let iterations = Math.min(inp.iterations ?? 10000, 2500);
    // How often everyone folds is capped (opponents do not fold to big bets as often as minimum defence says), but
    // the range that does call shrinks with the size of the bet: `defend` = pot / (pot + what they must call), so a
    // jam of ten pots is called by about the top tenth of their range. That mix is deliberately pessimistic about
    // aggression: it stops a huge jam from looking like a free win with strong hands.
    let rng = inp.rng;
    const calledEq = (defend) => equity({
      hole, board, iterations, rng,
      ranges: Array.from({ length: opponents }, (_, i) => buildRange(Math.max(1, rangePct * defend), dead, i === 0 && facing ? bettorWeight(board, betToPot) : null)),
    }).equity;
    const aggressive = (R) => {
      R = Math.min(R, stack);
      const add = Math.max(R - toCall, 0);
      const fold = clamp(foldShare(add, pot, Infinity) * (facing ? FACING_FOLD : 1), 0, MAX_FOLD);
      const allIn = R >= stack; // nobody can re-raise a jam: it is called or folded to
      return aggressiveEV({ pAll: Math.pow(fold, opponents), pot, reRaise: allIn ? 0 : facing ? 0.2 : 0.1, lostIfReraised: R, eqCalled: calledEq(pot / (pot + add)), finalPot: pot + 2 * R - toCall, put: R });
    };
    const rows = [];
    let baseline;
    if (facing) {
      const cost = Math.min(toCall, stack);
      rows.push({ key: 'fold', label: 'Fold', ev: 0 });
      rows.push({ key: 'call', label: `Call ${Math.round(cost)}`, ev: eq * (pot + cost) - cost });
      const raiseTo = Math.round(toCall * 3);
      if (raiseTo < stack) rows.push({ key: 'raise', amount: raiseTo, label: `Raise to ${raiseTo}`, ev: aggressive(raiseTo) });
      // Facing a bet, a jam is only valued when the rules suggest it or the stack is shallow (SPR < 2): the model's
      // calling range is built from starting hands, not made hands, so it overrates jamming deep with top pair.
      if (stack > toCall && (res.action === 'ALL-IN' || stack / pot < JAM_ROW_SPR)) rows.push({ key: 'allin', amount: stack, label: `All-in ${Math.round(stack)}`, ev: aggressive(stack) });
      baseline = { FOLD: 'fold', CALL: 'call', RAISE: 'raise', 'ALL-IN': 'allin' }[res.action];
    } else {
      rows.push({ key: 'check', label: 'Check', ev: eq * pot });
      const jam = res.action === 'BET' && res.betFrac * pot >= stack; // the suggested bet is the whole stack
      const fracs = [...new Set([1 / 3, 0.5, 0.75, res.betFrac].filter((f) => f && f * pot < stack).map((f) => Math.round(f * 100) / 100))].sort((a, b) => a - b);
      const seen = new Set();
      for (const f of fracs) {
        const R = Math.max(1, Math.round(f * pot));
        if (seen.has(R) && f !== res.betFrac) continue; // two fractions that round to the same chip amount are one row
        seen.add(R);
        rows.push({ key: `bet${f}`, amount: R, label: `Bet ${R} (${Math.round(f * 100)}% pot)`, ev: aggressive(R) });
      }
      if (res.action === 'ALL-IN' || jam) rows.push({ key: 'allin', amount: stack, label: `All-in ${Math.round(stack)}`, ev: aggressive(stack) });
      baseline = res.action === 'CHECK' ? 'check' : res.action === 'ALL-IN' || jam ? 'allin' : `bet${Math.round((res.betFrac || 0) * 100) / 100}`;
    }
    const pct = (f) => `${Math.round(f * 100)}% pot`;
    // The jam follows the same rule as the rows (shallow, or advised): the model's called range overrates deep jams.
    const jamShown = stack > toCall && (rows.some((r) => r.key === 'allin') || stack / pot < JAM_ROW_SPR);
    const ladder = jamShown ? [{ tag: 'all-in', R: Math.round(stack) }] : []; // first, so a size equal to the stack is shown as the jam
    if (facing) {
      const potRaise = toCall + pot + toCall;
      for (const [tag, R] of [['2.5x', 2.5 * toCall], ['3x', 3 * toCall], ['4x', 4 * toCall], ['pot', potRaise]]) ladder.push({ tag, R: Math.round(R) });
    } else {
      for (const f of SIZE_FRACS) ladder.push({ tag: pct(f), R: Math.max(1, Math.round(f * pot)) });
    }
    const advisedRow = rows.find((r) => r.key === baseline);
    if (advisedRow?.amount) ladder.push({ tag: 'advised', R: Math.round(advisedRow.amount) });
    const minTo = Math.min(facing ? 2 * toCall : 1, stack); // a short all-in is still a legal raise
    const priced = ladder.filter((l) => l.R >= minTo && l.R <= stack).map((l) => {
      const jam = l.R >= stack;
      rng = mulberry32(LADDER_SEED); iterations = LADDER_ITERATIONS;
      return { key: jam ? 'allin' : 'raise', amount: l.R, tag: l.tag, label: `${facing ? 'Raise' : 'Bet'} ${jam ? 'all-in ' : ''}${Math.round(l.R)}`, ev: aggressive(l.R) };
    });
    const adv = rows.find((r) => r.key === baseline);
    const sizes = finishLadder(withRowEVs(anchorLadder(priced, adv?.amount, adv?.ev), rows), adv?.amount);
    return { rows, baseline: rows.some((r) => r.key === baseline) ? baseline : null, sizes };
  }

  /** The same for a preflop spot, with equities against the profile's assumed ranges (Chen-ordered). */
  function preflopEVs(inp, res) {
    const { hole, players, posIndex, bb, stack, facing, profile = 'normal' } = inp;
    const P = profileOf(profile);
    const limpers = facing === 'limp' ? inp.limpers ?? 0 : 0;
    const callers = facing === 'raise' ? inp.callers ?? 0 : 0;
    const raiseTo = inp.raiseTo ?? 0;
    const pos = positionNames(players)[posIndex];
    const isBB = pos === 'BB', isSB = pos === 'SB' || pos === 'SB/BTN';
    const behind = Math.max(players - 1 - posIndex, 0); // players who have not acted yet
    const posted = inp.posted ?? (isBB ? bb : isSB ? bb / 2 : 0);
    const dead = deadMask(hole);
    let iterations = Math.min(inp.iterations ?? 6000, 3000);
    let rng = inp.rng;
    const eqVs = (pcts, realize = REALIZE) => realize * equity({ hole, board: [], ranges: pcts.map((pct) => buildRange(pct, dead)), iterations, rng }).equity;
    const bbLabel = (x) => `${+(x / bb).toFixed(1)}bb`;
    const rows = [];
    let baseline, ladderAt = null, ladderTags = [];

    // Raise to R: `fold` is the chance everyone who must act folds, `reRaise` the share of continuing hands that re-raise.
    // When re-raised (to `reRaiseMult` times R, by `reRaiseRange`), we fold or call, whichever is better.
    const cls = classOf(hole);
    // Opening a pot: how much of its raw equity the hand realises once played postflop (offsuit junk is outplayed, the blinds are out of position).
    const openRealize = (cls.pair ? 1 : (cls.suited ? 0.97 : 0.9) - (cls.suited ? 0.35 : 0.6) * (cls.pct / 100)) * (isBB || pos === 'SB' ? 0.9 : 1);
    let calledRealize = REALIZE;
    const raiseRow = (R, pot, theirBet, fold, reRaise, calledRanges, reRaiseRange, reRaiseMult) => {
      R = Math.min(R, stack);
      const add = R - posted;
      const R2 = Math.min(stack, reRaiseMult * R);
      const callRaise = eqVs([reRaiseRange]) * (pot + (R2 - posted) + (R2 - theirBet)) - (R2 - posted);
      return { key: R >= stack ? 'allin' : 'raise', amount: R, label: R >= stack ? `All-in ${bbLabel(stack)}` : `Raise to ${bbLabel(R)}`,
        ev: aggressiveEV({ pAll: fold, pot, reRaise: R >= stack ? 0 : reRaise, eqCalled: eqVs(calledRanges, R >= stack ? 1 : calledRealize), // nobody can re-raise a jam; a called jam has no postflop left to realise
          finalPot: pot + add + (R - theirBet), put: add, reRaiseEV: Math.max(-add, callRaise) }) };
    };

    if (facing === 'none' || facing === 'limp') {
      const pot = 1.5 * bb + limpers * bb;
      const inPot = Math.max(1, limpers + Math.min(3, Math.ceil(behind * 0.4))); // opponents we expect to play against if we just limp / check
      calledRealize = openRealize;
      const eqLimp = eqVs(Array(inPot).fill(55), openRealize);
      const cost = Math.max(0, bb - posted);
      if (isBB) rows.push({ key: 'check', label: 'Check', ev: eqLimp * pot });
      else {
        rows.push({ key: 'fold', label: 'Fold', ev: 0 });
        rows.push({ key: 'call', label: isSB ? 'Complete' : 'Limp', ev: eqLimp * (pot + cost) - cost });
      }
      const size = res.action === 'RAISE' || res.action === 'ALL-IN' ? res.amount : Math.round((posIndex >= players - 3 ? 2.5 : 3) * bb + limpers * bb); // whole chips, as the headline shows them
      const add = Math.min(size, stack) - posted;
      const scale = Math.min(1, (1.5 * pot) / Math.max(add, 1e-9)); // a bigger raise is folded to less often
      const defence = openDefence(P, players, posIndex);
      const fold = defence.fold * Math.pow(0.5 * scale, limpers);
      const callPct = limpers ? 25 : defence.callPct, reRaisePct = P.threeBet * (behind <= 3 && !limpers ? STEAL_3BET : 1), reRaiseShare = reRaisePct / (reRaisePct + defence.callPct);
      rows.push(raiseRow(size, pot, limpers ? bb : 0.5 * bb, fold, reRaiseShare, [callPct], reRaisePct, 3));
      const add0 = Math.min(size, stack) - posted;
      ladderAt = (R) => {
        const sh = sizeShift(Math.min(R, stack) - posted, add0);
        return raiseRow(R, pot, limpers ? bb : 0.5 * bb, 1 - Math.min(1, (1 - fold) * sh.cont), reRaiseShare, [Math.max(2, callPct * sh.range)], reRaisePct, 3);
      };
      const unit = limpers * bb;
      ladderTags = [...OPEN_MULTS.map((m) => [bbLabel(m * bb + unit), m * bb + unit]), ['pot', pot + 2 * bb]];
      baseline = { FOLD: 'fold', CHECK: isBB ? 'check' : 'fold', CALL: 'call', RAISE: 'raise', 'ALL-IN': 'allin' }[res.action];
    } else {
      const pot = inp.pot ?? 1.5 * bb + raiseTo * (1 + callers) + limpers * bb;
      const cost = Math.min(stack, raiseTo - posted);
      const vs = facing === 'raise' ? P.raiser : P.continue;
      const cont = facing === 'raise' ? P.continue : P.fourBet;
      rows.push({ key: 'fold', label: 'Fold', ev: 0 });
      // Flat-calling realises less than opening: dominated offsuit hands win small pots and lose big ones, the blinds play
      // out of position, and every player still to act can squeeze (re-raise) and take the call away.
      const callRealize = (cls.pair ? 0.95 : (cls.suited ? 0.92 : 0.88) - (cls.suited ? 0.25 : 0.5) * (cls.pct / 100)) * (isBB || isSB ? 0.9 : 1);
      const squeeze = 1 - Math.pow(1 - SQUEEZE * P.threeBet / 100, behind);
      rows.push({ key: 'call', label: `Call ${bbLabel(cost)}`, ev: (1 - squeeze) * (eqVs([vs, ...Array(callers).fill(30)], callRealize) * (pot + cost) - cost) - squeeze * cost });
      if (raiseTo < stack) {
        const size = res.action === 'RAISE' || res.action === 'ALL-IN' ? res.amount : (posIndex >= players - 3 ? 3 : 4) * raiseTo;
        const reRaiseShare = facing === 'raise' ? P.fourBet / P.continue : 0.5, reRaiseRange = facing === 'raise' ? P.fourBet : P.fourBet / 2;
        // Priced at one size: the opener folds less the better the price they are getting (a jam into a pot-committed
        // opener is called by most of their range), and the callers behind can call too (only a jam is priced against them, since a smaller raise leaves the callers a choice we do not model).
        const rowAt = (R) => {
          const add = Math.min(R, stack) - posted;
          const scale = Math.min(1, (1.5 * pot) / Math.max(add, 1e-9)); // a bigger re-raise is folded to less often
          const price = Math.max(Math.min(R, stack) - raiseTo, 0) / (pot + add + Math.max(Math.min(R, stack) - raiseTo, 0)); // the opener's pot odds to call
          const first = Math.min(0.6, (1 - cont / vs) * scale, PRICE_FOLD * price);
          const callPct = Math.max(cont, vs * (1 - first));
          const fold = first * Math.pow(0.7 * scale, callers) * Math.pow(1 - P.continue / 100, behind);
          return raiseRow(R, pot, raiseTo, fold, reRaiseShare, [callPct, ...Array(R >= stack ? callers : 0).fill(30)], reRaiseRange, 2.3);
        };
        rows.push(rowAt(size));
        ladderAt = rowAt;
        ladderTags = [...REPEAT_MULTS.map((m) => [`${m}x`, m * raiseTo]), ['pot', raiseTo + pot + cost]];
      }
      baseline = { FOLD: 'fold', CALL: 'call', RAISE: 'raise', 'ALL-IN': 'allin' }[res.action];
    }
    // Size ladder: every size is a legal raise (at least the minimum, at most the stack), rounded to 0.1bb.
    let sizes = [];
    if (ladderAt) {
      const minTo = facing === 'none' || facing === 'limp' ? 2 * bb : 2 * raiseTo; // the smallest legal raise
      const jamShown = stack <= LADDER_JAM_BB * bb || res.action === 'ALL-IN' || rows.some((r) => r.key === 'allin');
      if (jamShown) ladderTags.unshift(['all-in', stack]); // first, so a size equal to the stack is shown as the jam
      const tried = ladderTags.map(([tag, R]) => [tag, Math.min(stack, Math.round(R / (0.1 * bb)) * 0.1 * bb)]).filter(([, R]) => R >= Math.min(minTo, stack) && R > posted);
      const advised = rows.find((r) => r.key === 'raise' || r.key === 'allin')?.amount;
      if (advised) tried.push(['advised', advised]);
      const adv = rows.find((r) => r.key === baseline && r.amount);
      const priced = tried.map(([tag, R]) => { rng = mulberry32(LADDER_SEED); iterations = LADDER_ITERATIONS; return { ...ladderAt(R), tag }; });
      sizes = finishLadder(withRowEVs(anchorLadder(priced, adv?.amount, adv?.ev), rows), adv?.amount);
    }
    return { rows, baseline: rows.some((r) => r.key === baseline) ? baseline : null, sizes };
  }

  const MARGINAL_BB = 0.15; // below this a positive raise EV is within the model's noise and gets no note
  const EV_OVERRIDE_BB = 0.5; // a chart fold becomes a raise when the EV model rates the raise at least this many bb above folding
  const SHORT_OVERRIDE_BB = 15; // facing a raise, the override also applies at or below this stack (shove-or-fold territory)

  const overridden = (res, row, gain, tag) => {
    const jam = row.key === 'allin';
    const amount = jam ? row.amount : Math.round(row.amount); // a jam keeps the exact stack, so the EV rows price it as the jam
    const chart = res.why.slice(0, 2).join(' ');
    return { ...res, action: jam ? 'ALL-IN' : 'RAISE', amount, headline: jam ? `All-in for ${Math.round(amount)}` : `Raise to ${amount}`, evOverride: true,
      why: [`EV override${tag}: the chart says fold, but the EV model rates this ${jam ? 'jam' : 'raise'} +${gain.toFixed(1)}bb, so it is the better play. Chart view: ${chart}`, ...res.why.slice(2)] };
  };

  /**
   * Keeps the headline and the EV rows from disagreeing. The chart (preflopAdvice) is the default; when it says Fold
   * but the EV model rates a raise at least EV_OVERRIDE_BB above folding (and above calling), the headline flips to
   * it. That covers unopened and limped pots, and short stacks (<= SHORT_OVERRIDE_BB) facing a raise, where the
   * jam is preferred. In unopened pots a smaller positive EV keeps the Fold and says why. Otherwise `res` is returned unchanged.
   */
  function reconcilePreflop(inp, res, evs) {
    if (res.action !== 'FOLD') return res;
    const bb = inp.bb;
    if (inp.facing === 'none' || inp.facing === 'limp') {
      const row = evs.rows.find((r) => r.key === 'raise' || r.key === 'allin');
      if (!row) return res;
      const gain = row.ev / bb;
      if (gain >= EV_OVERRIDE_BB) return overridden(res, row, gain, '');
      if (gain > MARGINAL_BB) return { ...res, why: [...res.why, `Marginal: the EV model rates a raise about +${gain.toFixed(1)}bb, too thin to override the chart's fold (needs +${EV_OVERRIDE_BB}bb).`] };
      return res;
    }
    if (inp.facing !== 'raise' || inp.stack > SHORT_OVERRIDE_BB * bb) return res;
    const aggressive = [...evs.rows, ...(evs.sizes ?? [])].filter((r) => (r.key === 'raise' || r.key === 'allin') && r.amount);
    const call = evs.rows.find((r) => r.key === 'call')?.ev ?? 0;
    const pick = aggressive.find((r) => r.key === 'allin') ?? aggressive.sort((x, y) => y.ev - x.ev)[0]; // shove or fold: prefer the jam
    if (!pick || pick.ev / bb < EV_OVERRIDE_BB || pick.ev < call) return res;
    // The ladder prices sizes relative to the advised row, so confirm with the rows the page will show once the headline flips.
    const flipped = overridden(res, pick, pick.ev / bb, ' (short stack)');
    const shown = preflopEVs(inp, flipped);
    const row = shown.rows.find((r) => r.key === shown.baseline);
    const callShown = shown.rows.find((r) => r.key === 'call')?.ev ?? 0;
    if (!row || row.ev / bb < EV_OVERRIDE_BB || row.ev < callShown) return res;
    return overridden(res, row, row.ev / bb, ' (short stack)');
  }

  // ------------------------------------------------------------- hand history
  //
  // A hand is a setup plus a list of actions; replaying the list gives pot,
  // stacks, street and who is next. Seats index positionNames(players), so
  // seat players-2 is the small blind and players-1 the big blind.
  // Action: { type: 'fold' | 'check' | 'call' | 'bet' | 'raise' | 'allin', to }
  // where `to` is the player's total bet on the current street.

  const STREETS = ['preflop', 'flop', 'turn', 'river'];
  const BOARD_SIZE = [0, 3, 4, 5];

  function actingOrder(players, street) {
    const seats = Array.from({ length: players }, (_, i) => i);
    if (street === 0) return seats;      // UTG first, big blind last
    if (players === 2) return [1, 0];    // heads-up: big blind acts first postflop
    return [...seats.slice(players - 2), ...seats.slice(0, players - 2)]; // SB, BB, UTG .. BTN
  }

  const seatsWhere = (h, pred) => h.stack.map((_, s) => s).filter(pred);
  const potOf = (h) => h.invested.reduce((a, b) => a + b, 0);

  function openRound(h) {
    const live = seatsWhere(h, (s) => !h.folded[s] && h.stack[s] > 0);
    h.needs = new Set(live.length >= 2 ? live : live.filter((s) => h.committed[s] < h.currentBet));
    h.last = null;
  }

  /** Close finished betting rounds; detect a fold-win or showdown. */
  function settle(h) {
    const inHand = seatsWhere(h, (s) => !h.folded[s]);
    if (inHand.length === 1) {
      h.needs.clear();
      h.result = { winner: inHand[0], showdown: false, pot: potOf(h) };
      return;
    }
    while (h.needs.size === 0) {
      if (h.street === 3) { h.result = { winner: null, showdown: true, pot: potOf(h) }; return; }
      h.street++;
      h.committed.fill(0);
      h.currentBet = 0;
      h.minRaise = h.bb;
      openRound(h);
    }
  }

  function newHand({ players, bb, stacks }) {
    const h = {
      players, bb, street: 0,
      stack: Array.isArray(stacks) ? [...stacks] : new Array(players).fill(stacks),
      committed: new Array(players).fill(0),
      invested: new Array(players).fill(0),
      folded: new Array(players).fill(false),
      currentBet: bb, minRaise: bb, raises: [0, 0, 0, 0],
      needs: new Set(), last: null, log: [], result: null,
    };
    for (const [seat, blind] of [[players - 2, bb / 2], [players - 1, bb]]) {
      const x = Math.min(blind, h.stack[seat]);
      h.stack[seat] -= x; h.committed[seat] += x; h.invested[seat] += x;
    }
    openRound(h);
    settle(h);
    return h;
  }

  function nextToAct(h) {
    if (h.result) return null;
    const order = actingOrder(h.players, h.street);
    const start = h.last === null ? 0 : order.indexOf(h.last) + 1;
    for (let i = 0; i < order.length; i++) {
      const s = order[(start + i) % order.length];
      if (h.needs.has(s)) return s;
    }
    return null;
  }

  function legalActions(h) {
    const seat = nextToAct(h);
    if (seat === null) return null;
    const owe = h.currentBet - h.committed[seat];
    const max = h.committed[seat] + h.stack[seat];
    const othersLive = seatsWhere(h, (s) => s !== seat && !h.folded[s] && h.stack[s] > 0).length > 0;
    return {
      seat,
      owe: Math.min(owe, h.stack[seat]),
      canCheck: owe === 0,
      canRaise: max > h.currentBet && othersLive,
      minRaiseTo: Math.min(h.currentBet + h.minRaise, max),
      maxRaiseTo: max,
    };
  }

  /** Apply one action to the next player to act (mutates h). Throws on illegal actions. */
  function act(h, action) {
    const legal = legalActions(h);
    if (!legal) throw new Error('The hand is over');
    if (action.seat !== undefined && action.seat !== legal.seat) throw new Error(`Seat ${legal.seat} is next to act`);
    const { seat } = legal;
    let { type, to } = action;
    if (type === 'allin') [type, to] = legal.canRaise ? ['raise', legal.maxRaiseTo] : ['call', undefined];
    const put = (x) => { h.stack[seat] -= x; h.committed[seat] += x; h.invested[seat] += x; };
    const entry = { street: h.street, seat, type, to: 0, amount: 0, allIn: false };

    if (type === 'fold') {
      h.folded[seat] = true;
    } else if (type === 'check') {
      if (!legal.canCheck) throw new Error('Cannot check facing a bet');
    } else if (type === 'call') {
      if (legal.canCheck) throw new Error('Nothing to call');
      put(legal.owe);
      entry.amount = legal.owe;
    } else if (type === 'bet' || type === 'raise') {
      if (!legal.canRaise) throw new Error('Raising is not possible here');
      if (!Number.isFinite(to)) throw new Error('A bet needs an amount');
      to = Math.min(to, legal.maxRaiseTo);
      if (to < legal.minRaiseTo) throw new Error(`Minimum is ${legal.minRaiseTo}`);
      entry.type = h.currentBet === 0 ? 'bet' : 'raise';
      if (to - h.currentBet >= h.minRaise) h.minRaise = to - h.currentBet;
      entry.amount = to - h.committed[seat];
      put(entry.amount);
      h.currentBet = to;
      h.raises[h.street]++;
      h.needs = new Set(seatsWhere(h, (s) => s !== seat && !h.folded[s] && h.stack[s] > 0));
    } else {
      throw new Error(`Unknown action: ${type}`);
    }

    h.needs.delete(seat);
    entry.to = h.committed[seat];
    entry.allIn = type !== 'fold' && h.stack[seat] === 0;
    h.last = seat;
    h.log.push(entry);
    settle(h);
    return h;
  }

  const replayHand = (setup, actions) => actions.reduce(act, newHand(setup));

  /** Inputs for preflopAdvice / postflopAdvice describing the spot `seat` faces. */
  function spotFor(h, seat) {
    const pot = potOf(h);
    const opponents = seatsWhere(h, (s) => s !== seat && !h.folded[s]).length;
    if (h.street > 0) {
      return {
        street: h.street, pot, opponents,
        toCall: Math.min(h.currentBet - h.committed[seat], h.stack[seat]),
        stack: h.stack[seat],
        preflopRaised: h.raises[0] > 0,
      };
    }
    const pre = h.log.filter((a) => a.street === 0);
    const first = pre.findIndex((a) => a.type === 'raise');
    const calls = (list) => list.filter((a) => a.type === 'call' && a.seat !== seat).length;
    const raises = h.raises[0];
    return {
      street: 0, pot, opponents,
      facing: raises === 0 ? (calls(pre) ? 'limp' : 'none') : raises === 1 ? 'raise' : 'threebet',
      limpers: calls(first < 0 ? pre : pre.slice(0, first)),
      callers: first < 0 ? 0 : calls(pre.slice(first + 1)),
      raiseTo: h.currentBet,
      posted: h.committed[seat],
      stack: h.stack[seat] + h.committed[seat],
    };
  }

  return {
    parseCard, parseCards, cardName, evaluate, categoryOf, CATEGORY_NAMES,
    CLASSES, classOf, buildRange, equity, deadMask, mulberry32, describeHand, hasDraw,
    PROFILES, OPEN_PCT, positionNames, preflopAdvice, preflopEquityNotes, postflopAdvice, preflopEVs, reconcilePreflop, postflopEVs, RANKS, SUITS,
    STREETS, BOARD_SIZE, newHand, act, replayHand, nextToAct, legalActions, spotFor, potOf,
  };
});
