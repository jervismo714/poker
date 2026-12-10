"""External-sampling MCCFR for n-player games following the ``State`` protocol.

Updates use CFR+ regret flooring and linear averaging. After a warm-up, the
traverser skips actions whose regret is zero on most visits (regret-based
pruning), which cuts the cost of large multiway trees substantially.

``lcfr=True`` switches to the Pluribus recipe: regrets are not floored at zero
but weighted linearly by the iteration (Linear CFR; regret matching only sees
direction, so weighting each update by ``t`` equals discounting old regret by
``t / (t + 1)``), clipped at a large negative floor, and after the warm-up an
action whose regret is very negative is skipped with a probability that grows
with how negative it is. Regrets of the two modes differ in scale and meaning,
so checkpoints of one mode must not be resumed or merged in the other.
"""

from __future__ import annotations

import random
from collections.abc import Callable

from .table import Changes, NodeTable
from .warm_start import EVPrior


class MCCFR:
    def __init__(self, root: Callable[[], object], players: int, seed: int = 0,
                 prune_prob: float = 0.9, prune_after: int = 20_000, lcfr: bool = False,
                 lcfr_until: int | None = None, prune_threshold: float = 5_000.0,
                 regret_floor: float = 50_000.0) -> None:
        self.root, self.players = root, players
        self.nodes = NodeTable()
        self.rng = random.Random(seed)
        self.iteration = 0
        self.prune_prob, self.prune_after = prune_prob, prune_after
        # LCFR: regret thresholds are chips per unit of update weight (see ``update_weight``).
        self.lcfr, self.lcfr_until = lcfr, lcfr_until
        self.prune_threshold, self.regret_floor = prune_threshold, regret_floor
        # When set, records each touched node's pre-update values (used by parallel workers).
        self.changes: Changes | None = None
        # Behavioural prior written into infosets as they are created (see warm_start.py).
        self.prior: EVPrior | None = None

    @property
    def regret_mode(self) -> str:
        return "lcfr" if self.lcfr else "cfr+"

    def update_weight(self) -> float:
        """Weight of this iteration's regret updates: 1 for CFR+, the iteration for LCFR (capped by ``lcfr_until``)."""
        if not self.lcfr:
            return 1.0
        return float(min(self.iteration, self.lcfr_until) if self.lcfr_until else self.iteration)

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
            self.prior.seed(state, player, group, bucket, off, n, table.regret, table.strat, self.iteration,
                            self.update_weight())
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

        explore = self._explored(regrets, total, n)
        utils = {i: self._traverse(state.apply(actions[i]), traverser) for i in explore}
        value = sum(strategy[i] * u for i, u in utils.items())
        if self.lcfr:
            weight = self.update_weight()
            floor = -self.regret_floor * weight
            for i, u in utils.items():
                r = regrets[i] + weight * (u - value)
                regret[off + i] = r if r > floor else floor
            return value
        for i, u in utils.items():
            r = regrets[i] + u - value
            regret[off + i] = r if r > 0.0 else 0.0
        return value

    def _explored(self, regrets: list[float], total: float, n: int) -> list[int] | range:
        """Actions the traverser walks. After the warm-up some are skipped (they keep their regret unchanged)."""
        if self.iteration <= self.prune_after:
            return range(n)
        if not self.lcfr:
            if total > 0.0 and self.rng.random() < self.prune_prob:
                return [i for i in range(n) if regrets[i] > 0.0]
            return range(n)
        limit = self.prune_threshold * self.update_weight()
        keep = []
        for i, r in enumerate(regrets):
            # Skip probability ramps from 0 at -limit to prune_prob at -2*limit, so a barely-negative action is rarely skipped.
            skip = self.prune_prob * min(1.0, (-r - limit) / limit) if r < -limit else 0.0
            if skip <= 0.0 or self.rng.random() >= skip:
                keep.append(i)
        return keep or range(n)

    def average_strategy(self) -> dict[str, list[float]]:
        return self.nodes.average_strategies()
