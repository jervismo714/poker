"""9-max play with the 3-max bot: its strategy wherever a hand is exactly a 3-handed one, rules + EV everywhere else.

When every seat before the button folds, the rest of the hand is the 3-max game among the button and the blinds
(same stacks, blinds, sizes and abstraction), so the 3-max strategy plays it on the history with those folds removed.
Every other spot goes to the advisor's rules + EV bot.

The score is duplicate: each deal is played once with rules + EV in every seat, then once per seat with the hybrid in
that seat, and the hybrid's result is compared with rules + EV's in the same seat on the same cards. Rules + EV is
deterministic, so only the hands where the hybrid plays differently move the score.

    python -m multiway_cfr.hybrid --strategy strategy.pkl --players 9 --deals 4000 --workers 4
"""

from __future__ import annotations

import argparse
import lzma
import multiprocessing
import random
import time
from dataclasses import replace
from pathlib import Path

from . import abstraction, safe_pickle
from .agent import StrategyAgent
from .bots import Policy
from .evaluate import play_adjusted, summarise
from .game import FOLD, Config, Deal, State
from .rules_bot import DEFAULT_ITERATIONS, RulesBot
from .train import _config

EQUITY_SAMPLES = 32  # all-in hands are settled by equity over this many runouts, as in the 3-max scorer
_STRATEGY: tuple[dict[str, list[float]], Config] | None = None  # set before forking the scoring workers


def three_handed(state: State, cfg3: Config) -> State | None:
    """The 3-max state equal to ``state``, or ``None`` unless every seat before the button has folded."""
    early = state.cfg.players - 3
    if not state.history.startswith(FOLD * early):
        return None
    deal = state.deal
    mini = State(Deal(deal.hole[:3], deal.board, deal._buckets), cfg3)  # seats 0-2 hold the same cards: share the buckets
    for action in state.history[early:]:
        if action != "/":
            mini = mini.apply(action)
    if mini.to_move != state.to_move or mini.legal_actions() != state.legal_actions():
        return None
    return mini


class Hybrid:
    """Policy ``(state, player) -> action``: the 3-max strategy on 3-handed spots, ``fallback`` on the rest."""

    def __init__(self, strategy: dict[str, list[float]], cfg3: Config, fallback: Policy, seed: int = 5) -> None:
        self.agent = StrategyAgent(strategy, seed=seed)
        self.cfg3, self.fallback = cfg3, fallback
        self.decisions = self.trained = 0

    def choose(self, state: State, player: int) -> str:
        actions = state.legal_actions()
        if len(actions) == 1:
            return actions[0]
        self.decisions += 1
        mini = three_handed(state, self.cfg3)
        if mini is None:
            return self.fallback(state, player)
        self.trained += 1
        return self.agent.choose(mini, player)


def gains(policy: Policy, baseline: Policy, cfg: Config, deals: int, seed: int,
          equity_samples: int = EQUITY_SAMPLES) -> list[float]:
    """Per deal, ``policy``'s gain over ``baseline`` in the same seat, in big blinds, averaged over the seats."""
    return gains_adjusted(policy, baseline, cfg, deals, seed, equity_samples)[0]


def gains_adjusted(policy: Policy, baseline: Policy, cfg: Config, deals: int, seed: int,
                   equity_samples: int = EQUITY_SAMPLES, luck_samples: int = 0,
                   stop=None, legacy_settle: bool = False) -> tuple[list[float], list[float]]:
    """``gains`` and, with ``luck_samples``, the same gains with board luck taken out (``play_adjusted``): same
    expectation, smaller spread. Without it the second list equals the first. ``stop`` (``sequential.Sequential``)
    is asked after each deal with the luck-adjusted gains so far and ends the score early when it says so; the
    deals played are the same first deals a full score plays. ``legacy_settle``: ``evaluate.final_utilities``."""
    rng = random.Random(seed)
    raw, adjusted = [], []
    for i in range(deals):
        deal = Deal.random(rng, cfg.players)
        # the same equity draws for every replay of a deal, so identical play settles identically
        settle = lambda: random.Random(seed * 1_000_003 + i)  # noqa: E731
        luck = seed * 1_000_003 + i
        base, base_adj = play_adjusted(deal, [baseline] * cfg.players, cfg, settle(), equity_samples, luck_samples, luck,
                                       legacy_settle)
        total = total_adj = 0.0
        for seat in range(cfg.players):
            policies = [policy if p == seat else baseline for p in range(cfg.players)]
            mine, mine_adj = play_adjusted(deal, policies, cfg, settle(), equity_samples, luck_samples, luck,
                                           legacy_settle)
            total += mine[seat] - base[seat]
            total_adj += mine_adj[seat] - base_adj[seat]
        raw.append(total / cfg.players / cfg.big_blind)
        adjusted.append(total_adj / cfg.players / cfg.big_blind)
        if stop is not None and stop(adjusted):
            break
    return raw, adjusted


def load(path: Path, trust_unsigned: bool = False) -> tuple[dict[str, list[float]], Config]:
    """A strategy pickle (``.xz`` compressed or not), read without running code; refuses another abstraction."""
    data = path.read_bytes()
    state = safe_pickle.loads(lzma.decompress(data) if path.suffix == ".xz" else data)
    signed = state.get("abstraction")
    if signed != abstraction.signature() and not (signed is None and trust_unsigned):
        raise SystemExit(f"{path} was trained under another card abstraction" if signed else
                         f"{path} records no abstraction; pass --trust-unsigned only for a file from before signatures")
    return state["strategy"], _config(state["cfg"])


def _chunk(job: tuple[int, int, int, int]) -> dict:
    players, deals, seed, iterations = job
    strategy, cfg3 = _STRATEGY
    rules = RulesBot(iterations)
    try:
        hybrid = Hybrid(strategy, cfg3, rules.choose)
        results = gains(hybrid.choose, rules.choose, replace(cfg3, players=players), deals, seed)
    finally:
        rules.close()
    return {"results": results, "decisions": hybrid.decisions, "trained": hybrid.trained,
            "unseen": hybrid.agent.fallbacks}


def score(strategy: dict[str, list[float]], cfg3: Config, players: int, deals: int, workers: int, seed: int = 1000,
          iterations: int = DEFAULT_ITERATIONS) -> dict:
    """The hybrid's bb/100 over rules + EV in its seat at a ``players``-handed table of rules + EV bots."""
    global _STRATEGY
    if cfg3.players != 3 or deals < 1:
        raise ValueError("the hybrid needs a 3-player strategy and at least one deal")
    _STRATEGY = (strategy, cfg3)
    per = -(-deals // workers)
    jobs = [(players, min(per, deals - k * per), seed + k, iterations) for k in range(workers) if deals > k * per]
    with multiprocessing.get_context("fork").Pool(len(jobs)) as pool:
        parts = pool.map(_chunk, jobs)
    results = [r for p in parts for r in p["results"]]
    mean, se = summarise(results)
    decisions, trained = sum(p["decisions"] for p in parts), sum(p["trained"] for p in parts)
    unseen = sum(p["unseen"] for p in parts)  # 3-handed spots missing from the strategy play pot odds, as at 3-max
    return {"players": players, "deals": len(results), "mean": round(mean, 2), "se": round(se, 2),
            "decisions": decisions, "trained_share": round(trained / max(decisions, 1), 3),
            "unseen_share": round(unseen / max(trained, 1), 3)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--strategy", type=Path, required=True, help="3-max strategy pickle (.pkl or .pkl.xz)")
    parser.add_argument("--players", type=int, default=9)
    parser.add_argument("--deals", type=int, default=4000)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seed", type=int, default=1000)
    parser.add_argument("--rules-iterations", type=int, default=DEFAULT_ITERATIONS)
    parser.add_argument("--trust-unsigned", action="store_true", help="accept a strategy that records no abstraction")
    args = parser.parse_args()
    strategy, cfg3 = load(args.strategy, args.trust_unsigned)
    if cfg3.players != 3:
        raise SystemExit(f"{args.strategy} is a {cfg3.players}-player strategy; the hybrid needs a 3-player one")
    t0 = time.time()
    out = score(strategy, cfg3, args.players, args.deals, args.workers, args.seed, args.rules_iterations)
    print(f"hybrid at {out['players']} seats vs rules + EV in the same seat: {out['mean']:+.1f} ± {out['se']:.1f} bb/100 "
          f"({out['deals']:,} deals, 3-max bot played {out['trained_share']:.0%} of its decisions, "
          f"{out['unseen_share']:.1%} of those unseen and played by pot odds, "
          f"{time.time() - t0:.0f} s)")


if __name__ == "__main__":
    main()
