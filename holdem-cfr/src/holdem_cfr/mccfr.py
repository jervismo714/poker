"""External-sampling Monte Carlo CFR for any game following the state protocol."""

from __future__ import annotations

import random
from collections.abc import Callable


class Node:
    """Regret and strategy accumulators (plain lists: faster than numpy at this size)."""

    __slots__ = ("regret_sum", "strategy_sum")

    def __init__(self, n_actions: int) -> None:
        self.regret_sum = [0.0] * n_actions
        self.strategy_sum = [0.0] * n_actions

    def strategy(self) -> list[float]:
        positive = [r if r > 0.0 else 0.0 for r in self.regret_sum]
        total = sum(positive)
        n = len(positive)
        if total > 0.0:
            return [r / total for r in positive]
        return [1.0 / n] * n

    def average_strategy(self) -> list[float]:
        total = sum(self.strategy_sum)
        n = len(self.strategy_sum)
        if total > 0.0:
            return [s / total for s in self.strategy_sum]
        return [1.0 / n] * n


class ExternalSamplingMCCFR:
    """Samples chance and opponent actions; enumerates the traverser's actions.

    Regrets are updated with CFR+-style flooring and the average strategy is
    weighted linearly by iteration (both speed up convergence in practice).
    """

    def __init__(self, root: Callable[[], object], seed: int = 0) -> None:
        self.root = root
        self.nodes: dict[str, Node] = {}
        self.rng = random.Random(seed)
        self.iteration = 0
        self.touched: dict[str, tuple[list[float], list[float]]] | None = None

    def train(self, iterations: int) -> None:
        for _ in range(iterations):
            self.iteration += 1
            for traverser in (0, 1):
                self._traverse(self.root(), traverser)

    def _traverse(self, state, traverser: int) -> float:
        if state.is_terminal():
            return state.utility(traverser)
        if state.is_chance():
            outcomes = state.chance_outcomes()
            card = self.rng.choice(outcomes)[0]
            return self._traverse(state.apply_chance(card), traverser)

        player = state.player()
        actions = state.legal_actions()
        key = state.infoset(player)
        node = self.nodes.get(key)
        if node is None:
            node = self.nodes[key] = Node(len(actions))
        if self.touched is not None and key not in self.touched:
            self.touched[key] = (node.regret_sum[:], node.strategy_sum[:])
        strategy = node.strategy()

        if player != traverser:
            weight = self.iteration
            node.strategy_sum = [s + weight * p for s, p in zip(node.strategy_sum, strategy)]
            i = self.rng.choices(range(len(actions)), weights=strategy)[0]
            return self._traverse(state.apply(actions[i]), traverser)

        utils = [self._traverse(state.apply(a), traverser) for a in actions]
        value = sum(p * u for p, u in zip(strategy, utils))
        node.regret_sum = [max(r + u - value, 0.0) for r, u in zip(node.regret_sum, utils)]
        return value

    def average_strategy(self) -> dict[str, list[float]]:
        return {k: n.average_strategy() for k, n in self.nodes.items()}
