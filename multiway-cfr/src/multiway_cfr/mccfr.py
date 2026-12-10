"""External-sampling MCCFR for n-player games following the ``State`` protocol.

Updates use CFR+ regret flooring and linear averaging. After a warm-up, the
traverser skips actions whose regret is zero on most visits (regret-based
pruning), which cuts the cost of large multiway trees substantially.
"""

from __future__ import annotations

import random
from collections.abc import Callable

from .table import Changes, NodeTable
from .warm_start import EVPrior


class MCCFR:
    def __init__(self, root: Callable[[], object], players: int, seed: int = 0,
                 prune_prob: float = 0.9, prune_after: int = 20_000) -> None:
        self.root, self.players = root, players
        self.nodes = NodeTable()
        self.rng = random.Random(seed)
        self.iteration = 0
        self.prune_prob, self.prune_after = prune_prob, prune_after
        # When set, records each touched node's pre-update values (used by parallel workers).
        self.changes: Changes | None = None
        # Behavioural prior written into infosets as they are created (see warm_start.py).
        self.prior: EVPrior | None = None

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
        n = len(actions)
        group, bucket = state.infoset_parts(player)
        table = self.nodes
        known = len(table.nodes)
        node, off = table.locate(group, bucket, n)
        if self.prior is not None and len(table.nodes) != known:
            self.prior.seed(state, player, group, bucket, off, n, table.regret, table.strat, self.iteration)
        regret, strat_sum = table.regret, table.strat
        regrets = regret[off:off + n].tolist()
        changes = self.changes
        if changes is not None and off < changes.base_len and not changes.seen[off]:
            changes.record(node, off, n, regret, strat_sum)
        positive = [r if r > 0.0 else 0.0 for r in regrets]
        total = sum(positive)
        strategy = [r / total for r in positive] if total > 0.0 else [1.0 / n] * n

        if player != traverser:
            weight = self.iteration
            for i, p in enumerate(strategy):
                strat_sum[off + i] += weight * p
            r, acc, choice = self.rng.random(), 0.0, n - 1
            for i, p in enumerate(strategy):
                acc += p
                if r < acc:
                    choice = i
                    break
            return self._traverse(state.apply(actions[choice]), traverser)

        explore = range(n)
        if (self.iteration > self.prune_after and total > 0.0
                and self.rng.random() < self.prune_prob):
            explore = [i for i in explore if regrets[i] > 0.0]
        utils = {i: self._traverse(state.apply(actions[i]), traverser) for i in explore}
        value = sum(strategy[i] * u for i, u in utils.items())
        for i, u in utils.items():
            r = regrets[i] + u - value
            regret[off + i] = r if r > 0.0 else 0.0
        return value

    def average_strategy(self) -> dict[str, list[float]]:
        return self.nodes.average_strategies()
