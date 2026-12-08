"""Benchmark a strategy at a simulated table against rule-based bots.

The agent is rotated through every seat on each deal (cards fixed), which removes
most card luck and positional bias. Results are bb/100 with a standard error over
deals. ``self-play`` sanity-checks the engine: all seats run the same strategy, so
the average must be zero.
"""

from __future__ import annotations

import argparse
import math
import random
from pathlib import Path

from .agent import StrategyAgent
from .bots import Policy, standard_bots
from .game import Config, Deal, State
from .train import load_strategy

TABLES = {
    "2 stations": ("station", "station"),
    "2 random": ("random", "random"),
    "2 TAG": ("tag", "tag"),
    "2 maniacs": ("maniac", "maniac"),
    "station + TAG": ("station", "tag"),
    "TAG + maniac": ("tag", "maniac"),
}


def play(deal: Deal, policies: list[Policy], cfg: Config) -> list[float]:
    state = State(deal, cfg)
    while not state.is_terminal():
        p = state.to_move
        state = state.apply(policies[p](state, p))
    return [state.utility(p) for p in range(cfg.players)]


def match(agent: Policy, opponents: list[Policy], hands: int, cfg: Config,
          seed: int = 1) -> tuple[float, float]:
    """Mean and standard error (bb/100) of the agent, averaged over all seats per deal."""
    rng = random.Random(seed)
    n = cfg.players
    results = []
    for _ in range(hands):
        deal = Deal.random(rng, n)
        total = 0.0
        for seat in range(n):
            others = iter(opponents[(seat + k) % len(opponents)] for k in range(n - 1))
            policies = [agent if p == seat else next(others) for p in range(n)]
            total += play(deal, policies, cfg)[seat]
        results.append(total / n / cfg.big_blind)
    mean = sum(results) / len(results)
    var = sum((r - mean) ** 2 for r in results) / (len(results) - 1)
    return mean * 100, math.sqrt(var / len(results)) * 100


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("strategy", type=Path)
    parser.add_argument("--hands", type=int, default=2000, help="deals per table (each played from every seat)")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()

    strategy, cfg = load_strategy(args.strategy)
    bots = standard_bots(random.Random(7))
    print(f"{len(strategy):,} infosets, {cfg.players} players")

    agent = StrategyAgent(strategy, seed=5)
    mean, se = match(agent.choose, [agent.choose], args.hands // 4, cfg, args.seed)
    print(f"{'self-play':<16} {mean:+8.1f} ± {se:5.1f} bb/100  (should be ~0)")
    for name, kinds in TABLES.items():
        agent = StrategyAgent(strategy, seed=5)
        mean, se = match(agent.choose, [bots[k] for k in kinds], args.hands, cfg, args.seed)
        print(f"vs {name:<13} {mean:+8.1f} ± {se:5.1f} bb/100  (fallback {agent.fallback_rate:.0%})")


if __name__ == "__main__":
    main()
