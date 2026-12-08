"""Play a trained strategy against simple baselines inside the abstract game.

Results are in big blinds per 100 hands. Hands are played in duplicate (each deal
is played from both seats), which removes most card-luck variance.
"""

from __future__ import annotations

import argparse
import math
import random
from collections.abc import Callable
from pathlib import Path

from .agent import StrategyAgent
from .games.nlhe import CALL, FOLD, NLHEConfig, DEFAULT_CONFIG, Deal, NLHEState
from .train_nlhe import load_strategy

Policy = Callable[[NLHEState, int], str]


def random_policy(rng: random.Random) -> Policy:
    return lambda state, player: rng.choice(state.legal_actions())


def calling_station(state: NLHEState, player: int) -> str:
    return CALL


def aggressive(rng: random.Random) -> Policy:
    """Raises the smallest abstract size half the time, otherwise calls."""
    def policy(state: NLHEState, player: int) -> str:
        actions = state.legal_actions()
        raises = [a for a in actions if a not in (FOLD, CALL)]
        if raises and rng.random() < 0.5:
            return raises[0]
        return CALL
    return policy


def play(deal: Deal, policies: tuple[Policy, Policy], cfg: NLHEConfig) -> float:
    """Return the chip result for seat 0."""
    state = NLHEState(deal, cfg)
    while not state.is_terminal():
        p = state.player()
        state = state.apply(policies[p](state, p))
    return state.utility(0)


def match(agent: Policy, opponent: Policy, hands: int, seed: int = 1,
          cfg: NLHEConfig = DEFAULT_CONFIG) -> tuple[float, float]:
    """Duplicate match; returns (bb/100, standard error in bb/100) for ``agent``."""
    rng = random.Random(seed)
    results = []
    for _ in range(hands):
        deal = Deal.random(rng, cfg.card_abstraction)
        as_sb = play(deal, (agent, opponent), cfg)
        as_bb = -play(deal, (opponent, agent), cfg)
        results.append((as_sb + as_bb) / 2 / cfg.big_blind)
    mean = sum(results) / len(results)
    var = sum((r - mean) ** 2 for r in results) / (len(results) - 1)
    return mean * 100, math.sqrt(var / len(results)) * 100


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("strategy", type=Path)
    parser.add_argument("--hands", type=int, default=2000)
    args = parser.parse_args()

    strategy = load_strategy(args.strategy)
    rng = random.Random(3)
    opponents = {
        "random": random_policy(rng),
        "calling station": calling_station,
        "aggressive": aggressive(rng),
    }
    print(f"{len(strategy):,} infosets in strategy")
    for name, opp in opponents.items():
        agent = StrategyAgent(strategy, seed=5)
        mean, se = match(agent.choose, opp, args.hands)
        print(f"vs {name:<16} {mean:+8.1f} ± {se:5.1f} bb/100   "
              f"(fallback rate {agent.fallback_rate:.0%})")


if __name__ == "__main__":
    main()
