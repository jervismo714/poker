"""External-sampling MCCFR for n-player games following the ``State`` protocol.

Updates use CFR+ regret flooring and linear averaging. After a warm-up, the
traverser skips actions whose regret is zero on most visits (regret-based
pruning), which cuts the cost of large multiway trees substantially.
"""

from __future__ import annotations

import random
from collections.abc import Callable


class Node:
    __slots__ = ("regret_sum", "strategy_sum")

    def __init__(self, n_actions: int) -> None:
        self.regret_sum = [0.0] * n_actions
        self.strategy_sum = [0.0] * n_actions

    def strategy(self) -> list[float]:
        positive = [r if r > 0.0 else 0.0 for r in self.regret_sum]
        total = sum(positive)
        if total > 0.0:
            return [r / total for r in positive]
        return [1.0 / len(positive)] * len(positive)

    def average_strategy(self) -> list[float]:
        total = sum(self.strategy_sum)
        n = len(self.strategy_sum)
        if total > 0.0:
            return [s / total for s in self.strategy_sum]
        return [1.0 / n] * n


class MCCFR:
    def __init__(self, root: Callable[[], object], players: int, seed: int = 0,
                 prune_prob: float = 0.9, prune_after: int = 20_000) -> None:
        self.root, self.players = root, players
        self.nodes: dict[str, Node] = {}
        self.rng = random.Random(seed)
        self.iteration = 0
        self.prune_prob, self.prune_after = prune_prob, prune_after
        # When set, records each touched node's pre-update values (used by parallel workers).
        self.touched: dict[str, tuple[list[float], list[float]]] | None = None

    def train(self, iterations: int) -> None:
        for _ in range(iterations):
            self.iteration += 1
            for traverser in range(self.players):
                self._traverse(self.root(), traverser)

    def _traverse(self, state, traverser: int) -> float:
        if state.is_terminal():
            return state.utility(traverser)
        player = state.to_move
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
            r, acc, choice = self.rng.random(), 0.0, len(actions) - 1
            for i, p in enumerate(strategy):
                acc += p
                if r < acc:
                    choice = i
                    break
            return self._traverse(state.apply(actions[choice]), traverser)

        explore = range(len(actions))
        if (self.iteration > self.prune_after and any(r > 0.0 for r in node.regret_sum)
                and self.rng.random() < self.prune_prob):
            explore = [i for i in explore if node.regret_sum[i] > 0.0]
        utils = {i: self._traverse(state.apply(actions[i]), traverser) for i in explore}
        value = sum(strategy[i] * u for i, u in utils.items())
        for i, u in utils.items():
            r = node.regret_sum[i] + u - value
            node.regret_sum[i] = r if r > 0.0 else 0.0
        return value

    def average_strategy(self) -> dict[str, list[float]]:
        return {k: n.average_strategy() for k, n in self.nodes.items()}
