"""Score a bot trained at one table size (say 9 seats) at a smaller table (say 7), without training anything.

    python -m multiway_cfr.table_eval --champion champion.pkl --strategy ~/exploit9/strategy.pkl --players 7,9

A 7-seat hand is a 9-seat hand in which the first two seats (UTG and UTG+1) folded: the same blinds, stacks,
pot and sizes, and every other seat keeps its place counted from the button (7-max UTG plays as 9-max middle
position, the hijack, cutoff, button and blinds are the same seats). ``BiggerTable`` replays each spot that way
and asks the trained bot, so its learned 9-seat spots and the hybrid (3-player bot when folded to the button,
rules + EV elsewhere) are used as they are. It is only an approximation: with fewer players behind, the right
ranges at a real 7-seat table are a little wider.

Each score is the same duplicate as the exploit trainer's: the bot's gain over rules + EV in its seat, and over a
BlackRain regular at a table of regulars (``--tag-deals``); ``--pool-deals`` adds the mixed table. ``--players 7,9``
scores both sizes in one run, so the gap between them is measured with the same scorer and deal counts.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import time
from dataclasses import replace
from pathlib import Path

from . import abstraction, playstats, safe_pickle
from .agent import StrategyAgent
from .blackrain import BlackRainTag
from .bots import Policy
from .evaluate import summarise
from .exploit import BASES, SCORE_EQUITY, SCORE_SEED, Overlay, fallback
from .game import FOLD, Config, Deal, State
from .hybrid import Hybrid, gains_adjusted, load
from .rules_bot import DEFAULT_ITERATIONS, RulesBot
from .styles import Population

CHUNK = 125  # deals per work unit; the deals depend only on the chunk index, not on the number of workers


def big_seat(seat: int, players: int, big: int) -> int:
    """The seat at a ``big``-seat table with the same place counted from the button (0 button, 1-2 blinds)."""
    return seat if seat < 3 else seat + big - players


class BiggerTable:
    """``policy`` (built for ``big_cfg``) playing at a smaller table, through the bigger table's equal spot."""

    def __init__(self, policy: Policy, big_cfg: Config) -> None:
        self.policy, self.big_cfg = policy, big_cfg
        self._deals: dict[int, tuple[Deal, Deal]] = {}

    def _big_deal(self, deal: Deal, players: int) -> Deal:
        cached = self._deals.get(id(deal))
        if cached is not None and cached[0] is deal:
            return cached[1]
        extra = self.big_cfg.players - players
        used = {c for hole in deal.hole for c in hole} | set(deal.board)
        spare = [c for c in range(52) if c not in used][: 2 * extra]  # cards for the seats that fold at once
        filler = tuple((spare[2 * i], spare[2 * i + 1]) for i in range(extra))
        big = Deal(deal.hole[:3] + filler + deal.hole[3:], deal.board)
        if len(self._deals) > 256:
            self._deals.clear()
        self._deals[id(deal)] = (deal, big)
        return big

    def big_state(self, state: State) -> State:
        players = state.cfg.players
        big = State(self._big_deal(state.deal, players), self.big_cfg)
        for _ in range(self.big_cfg.players - players):
            big = big.apply(FOLD)
        for action in state.history:
            if action != "/":
                big = big.apply(action)
        return big

    def choose(self, state: State, player: int) -> str:
        actions = state.legal_actions()
        if len(actions) == 1 or state.cfg.players == self.big_cfg.players:
            return actions[0] if len(actions) == 1 else self.policy(state, player)
        big = self.big_state(state)
        seat = big_seat(player, state.cfg.players, self.big_cfg.players)
        if big.to_move != seat or big.legal_actions() != actions:
            raise RuntimeError(f"no equal {self.big_cfg.players}-seat spot for {state.history!r}")
        return self.policy(big, seat)

    __call__ = choose


_JOB: dict = {}


def _chunk(job: tuple[str, int, int, int]) -> tuple[list[float], list[float]]:
    table, players, index, deals = job
    champion, cfg3, learned, big_cfg, iterations = (_JOB[k] for k in ("champion", "cfg3", "learned", "big_cfg", "iterations"))
    rules = RulesBot(iterations)
    try:
        base = _base_policy(champion, cfg3, big_cfg, rules)
        cfg = replace(big_cfg, players=players)
        baseline = {"rules": rules.choose, "tag": BlackRainTag(seed=7).choose, "pool": Population(seed=11).choose}[table]
        model = baseline if _JOB.get("river_ranges") == "opponent" and table != "rules" else None
        bot = BiggerTable(_searching(Overlay(learned, base).choose, index, model), big_cfg)
        seed = {"rules": SCORE_SEED, "tag": SCORE_SEED + 1, "pool": SCORE_SEED + 2}[table] * 1000 + index
        return gains_adjusted(bot.choose, baseline, cfg, deals, seed, SCORE_EQUITY, _JOB.get("luck", 0))
    finally:
        rules.close()


def _base_policy(champion: dict, cfg3: Config, big_cfg: Config, rules: RulesBot) -> Policy:
    """What plays where nothing was learned: the champion itself at its own size, the hybrid at a bigger table."""
    if big_cfg.players == cfg3.players:
        return StrategyAgent(champion).choose
    return Hybrid(champion, cfg3, fallback(rules.choose, _JOB.get("base"))).choose


def _searching(policy: Policy, seed: int = 0, model: Policy | None = None) -> Policy:
    """``policy`` with river search on the heads-up rivers of the 3-player game, when ``--river-search`` asks."""
    iterations = _JOB.get("river_search", 0)
    if iterations <= 0:
        return policy
    from .river_search import RiverSearch, SearchFirst
    cfg3, big_cfg = _JOB["cfg3"], _JOB["big_cfg"]
    ranges = _JOB["learned"] if big_cfg.players == cfg3.players else _JOB["champion"]  # the strategy that plays them
    return SearchFirst(policy, RiverSearch(ranges, iterations, seed=seed), cfg3, model).choose


def _stats(job: tuple[int, int]) -> dict:
    players, deals = job
    champion, cfg3, learned, big_cfg, iterations = (_JOB[k] for k in ("champion", "cfg3", "learned", "big_cfg", "iterations"))
    rules = RulesBot(iterations)
    try:
        bot = BiggerTable(_searching(Overlay(learned, _base_policy(champion, cfg3, big_cfg, rules)).choose), big_cfg)
        return playstats.observe(bot.choose, rules.choose, replace(big_cfg, players=players), deals)
    finally:
        rules.close()


def score_table(table: str, players: int, deals: int, workers: int) -> dict:
    jobs = [(table, players, i, min(CHUNK, deals - i * CHUNK)) for i in range((deals + CHUNK - 1) // CHUNK)]
    if workers > 1:
        with multiprocessing.get_context("fork").Pool(workers) as pool:
            parts = pool.map(_chunk, jobs)
    else:
        parts = [_chunk(job) for job in jobs]
    raw = [g for part in parts for g in part[0]]
    adjusted = [g for part in parts for g in part[1]]
    mean, se = summarise(adjusted if _JOB.get("luck") else raw)
    out = {"mean": round(mean, 2), "se": round(se, 2), "hands": deals}
    if _JOB.get("luck"):  # luck-adjusted figures lead; the raw ones stay beside them
        raw_mean, raw_se = summarise(raw)
        out.update(raw_mean=round(raw_mean, 2), raw_se=round(raw_se, 2))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--champion", type=Path, required=True, help="the 3-player champion the trainer started from")
    parser.add_argument("--strategy", type=Path, default=None,
                        help="the trainer's latest scored snapshot (strategy.pkl in its workdir); left out: the hybrid alone")
    parser.add_argument("--trained-players", type=int, default=None, help="table size the snapshot was trained at")
    parser.add_argument("--players", default="7", help="comma-separated table sizes to score at, e.g. 7,9")
    parser.add_argument("--deals", type=int, default=2500, help="deals for the rules + EV score")
    parser.add_argument("--tag-deals", type=int, default=None, help="deals for the regulars score (default: --deals, 0 skips)")
    parser.add_argument("--pool-deals", type=int, default=0, help="deals for the mixed-table score (0 skips)")
    parser.add_argument("--base", choices=BASES, default="rules",
                        help="what plays where nothing was learned at the bigger table (use the trainer's --base)")
    parser.add_argument("--luck-samples", type=int, default=0,
                        help="take board luck out of the scores with this many equity samples (e.g. 200); raw kept too")
    parser.add_argument("--river-search", type=int, default=0, metavar="ITERATIONS",
                        help="solve heads-up rivers of the 3-player game exactly with this many CFR iterations "
                             "(e.g. 200; needs numpy; about half a second per searched spot)")
    parser.add_argument("--river-ranges", choices=("blueprint", "opponent"), default="blueprint",
                        help="with --river-search, read the opponent's range from the 3-player bot (blueprint) or, at the "
                             "regulars and mixed tables, from those rule players' own play (opponent: a known-opponent test)")
    parser.add_argument("--stats-deals", type=int, default=1000, help="deals to measure VPIP, PFR, 3-bet, c-bet (0 skips)")
    parser.add_argument("--workers", type=int, default=1, help="processes to score with (each starts its own node)")
    parser.add_argument("--rules-iterations", type=int, default=DEFAULT_ITERATIONS)
    parser.add_argument("--trust-unsigned", action="store_true")
    parser.add_argument("--out", type=Path, default=None, help="also write the results here as JSON")
    args = parser.parse_args()

    champion, cfg3 = load(args.champion, args.trust_unsigned)
    learned: dict = {}
    trained = args.trained_players
    if args.strategy is not None:
        snap = safe_pickle.loads(args.strategy.read_bytes())
        if snap.get("abstraction") != abstraction.signature():
            raise SystemExit(f"{args.strategy} was scored under another card abstraction")
        learned = snap["strategy"]
        trained = trained or snap.get("cfg", {}).get("players")
    trained = trained or cfg3.players
    sizes = [int(p) for p in args.players.split(",")]
    if any(not 3 <= p <= trained for p in sizes):
        raise SystemExit(f"--players must be between 3 and the trained table size ({trained})")
    big_cfg = replace(cfg3, players=trained)
    _JOB.update(champion=champion, cfg3=cfg3, learned=learned if trained != cfg3.players else {**champion, **learned},
                big_cfg=big_cfg, iterations=args.rules_iterations, base=args.base,
                luck=max(args.luck_samples, 0), river_search=max(args.river_search, 0),
                river_ranges=args.river_ranges)
    if args.river_search > 0:
        from .river_search import _numpy
        _numpy()  # fail now, not in a worker, when numpy is missing
    tag_deals = args.deals if args.tag_deals is None else args.tag_deals
    results = []
    for players in sizes:
        started = time.time()
        row = {"players": players, "trained_players": trained, "strategy": str(args.strategy or "hybrid alone"),
               "river_search": max(args.river_search, 0), "river_ranges": args.river_ranges,
               "spots_learned": len(learned), **score_table("rules", players, args.deals, args.workers)}
        if tag_deals > 0:
            tag = score_table("tag", players, tag_deals, args.workers)
            row.update({f"tag_{k}": v for k, v in tag.items()})
        if args.pool_deals > 0:
            pool = score_table("pool", players, args.pool_deals, args.workers)
            row.update({f"pool_{k}": v for k, v in pool.items()})
        if args.stats_deals > 0:
            row["stats"] = _stats((players, args.stats_deals))
        row["minutes"] = round((time.time() - started) / 60, 1)
        results.append(row)
        print(f"{players} seats: vs rules + EV {row['mean']:+.1f} ± {row['se']:.1f} bb/100"
              + (f", vs BlackRain regulars {row['tag_mean']:+.1f} ± {row['tag_se']:.1f}" if "tag_mean" in row else "")
              + (f", vs mixed table {row['pool_mean']:+.1f} ± {row['pool_se']:.1f}" if "pool_mean" in row else "")
              + (f" (luck-adjusted; raw vs rules + EV {row['raw_mean']:+.1f} ± {row['raw_se']:.1f})" if "raw_mean" in row else "")
              + f" ({row['minutes']:.0f} min)"
              + (f"\n  plays {playstats.line(row['stats'])}" if "stats" in row else ""), flush=True)
    if args.out:
        args.out.write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
