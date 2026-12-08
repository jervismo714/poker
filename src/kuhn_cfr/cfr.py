"""Vanilla CFR for Kuhn poker (full tree traversal, no sampling).

Each iteration walks the entire game tree for every deal, accumulating
counterfactual regrets; the *average* strategy converges to a Nash equilibrium.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .game import ACTIONS, current_player, deals, infoset_key, is_terminal, payoff

N_ACTIONS = len(ACTIONS)


@dataclass
class Node:
    """Regret and strategy accumulators for one information set."""

    regret_sum: np.ndarray = field(default_factory=lambda: np.zeros(N_ACTIONS))
    strategy_sum: np.ndarray = field(default_factory=lambda: np.zeros(N_ACTIONS))

    def strategy(self) -> np.ndarray:
        """Regret matching: play actions in proportion to positive regret."""
        positive = np.maximum(self.regret_sum, 0.0)
        total = positive.sum()
        if total > 0:
            return positive / total
        return np.full(N_ACTIONS, 1.0 / N_ACTIONS)

    def average_strategy(self) -> np.ndarray:
        total = self.strategy_sum.sum()
        if total > 0:
            return self.strategy_sum / total
        return np.full(N_ACTIONS, 1.0 / N_ACTIONS)


class CFRTrainer:
    def __init__(self) -> None:
        self.nodes: dict[str, Node] = {}

    def train(self, iterations: int) -> float:
        """Run CFR; return the average game value for player 0."""
        all_deals = deals()
        value = 0.0
        for _ in range(iterations):
            for cards in all_deals:
                value += self._cfr(cards, "", 1.0, 1.0)
        return value / (iterations * len(all_deals))

    def _cfr(self, cards: tuple[int, int], history: str, p0: float, p1: float) -> float:
        """Return the expected utility for the player to move at ``history``."""
        if is_terminal(history):
            return float(payoff(cards, history))

        player = current_player(history)
        node = self.nodes.setdefault(infoset_key(cards, history), Node())
        strategy = node.strategy()

        # Weight the strategy by the acting player's own reach probability.
        own_reach, opp_reach = (p0, p1) if player == 0 else (p1, p0)
        node.strategy_sum += own_reach * strategy

        action_utils = np.zeros(N_ACTIONS)
        for i, action in enumerate(ACTIONS):
            if player == 0:
                action_utils[i] = -self._cfr(cards, history + action, p0 * strategy[i], p1)
            else:
                action_utils[i] = -self._cfr(cards, history + action, p0, p1 * strategy[i])

        node_util = float(strategy @ action_utils)
        node.regret_sum += opp_reach * (action_utils - node_util)
        return node_util

    def average_strategy(self) -> dict[str, np.ndarray]:
        return {key: node.average_strategy() for key, node in sorted(self.nodes.items())}
