"""Rotating-opponent league: train against a small pool instead of always against the learner itself.

In plain external-sampling MCCFR the traverser's two opponents play the table's current strategy. With a league each
traversal draws, for every opponent seat, one of

* ``self`` (the current strategy, exactly as before),
* the **anchor**: the rules + EV model's choices from the warm-start prior (``EVPrior``), or
* a **snapshot**: the average strategy the table had at an earlier round (the last ``size`` are kept).

Only the traverser's regrets are updated against a pool member. The member's own nodes are read, never written,
so the average strategy still comes from self-play traversals. A snapshot stores only float32 probabilities
(4 bytes per action slot, no hash table): nodes keep their offsets forever, so the snapshot is valid for every node
created before it was taken and spots created later are played by the live strategy.
"""

from __future__ import annotations

import math
import random
from array import array
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from .game import State

from .table import BUCKET_BITS, NodeTable
from .warm_start import EVPrior, equity_policy

ANCHOR = "anchor"
POLICIES = ("round-robin", "weighted")
SCORE_DECAY = 0.9  # per merge round: how fast old scores fade
WEIGHT_TEMPERATURE = 2.0  # bb per traversal; smaller = more focus on the opponent the learner does worst against
MIN_SAMPLES = 30  # traversals a member needs before its score moves its weight
UNIFORM_MIX = 0.2  # share of weighted draws that stay uniform so no member starves


@dataclass
class Snapshot:
    label: str
    probs: array  # float32 action probabilities, laid out like NodeTable.strat
    misses: int = 0  # decisions at nodes newer than the snapshot (played by the live strategy)

    @classmethod
    def take(cls, table: NodeTable, label: str) -> Snapshot:
        probs, strat, actions = array("f"), table.strat, table.group_actions
        off = 0
        for node in table.nodes:
            n = actions[node >> BUCKET_BITS]
            sums = strat[off:off + n]
            total = sum(sums)
            probs.extend([s / total for s in sums] if total > 0.0 else [1.0 / n] * n)
            off += n
        return cls(label, probs)


@dataclass
class Scripted:
    """A rule-based opponent (station, nit, maniac): plays by ``policy`` and keeps no strategy."""
    label: str
    policy: Callable[[State, int], str]


@dataclass
class Score:
    total: float = 0.0
    count: float = 0.0

    @property
    def mean(self) -> float:
        return self.total / self.count if self.count else 0.0


@dataclass
class League:
    size: int = 3
    policy: str = "round-robin"
    self_share: float = 0.5
    scripted_share: float = 0.0  # share of all traversals whose opponent seats are drawn from ``scripted``, seat by seat
    anchor: EVPrior | None = None
    snapshots: deque = field(default_factory=deque)
    scripted: list = field(default_factory=list)  # Scripted members (exploit opponents), after the snapshots
    scores: dict[str, Score] = field(default_factory=dict)  # learner's mean result (big blinds) per member
    pending: dict[str, list[float]] = field(default_factory=dict)  # this process's results since the last merge

    def __post_init__(self) -> None:
        if self.policy not in POLICIES:
            raise ValueError(f"policy must be one of {POLICIES}")
        if not 0.0 <= self.self_share <= 1.0:
            raise ValueError("self_share must be in [0, 1]")
        if not 0.0 <= self.scripted_share <= 1.0 - self.self_share:
            raise ValueError("scripted_share must be in [0, 1 - self_share]")

    # -- pool -------------------------------------------------------------------------------------------------
    def members(self) -> list:
        """Pool members in a fixed order: the anchor first, then snapshots oldest to newest, then scripted opponents."""
        return ([ANCHOR] if self.anchor is not None else []) + list(self.snapshots) + list(self.scripted)

    def add_snapshot(self, table: NodeTable, label: str) -> None:
        self.snapshots.append(Snapshot.take(table, label))
        while len(self.snapshots) > self.size:
            self.snapshots.popleft()

    @staticmethod
    def name(member) -> str:
        return ANCHOR if member == ANCHOR else member.label

    # -- drawing ----------------------------------------------------------------------------------------------
    def draw(self, rng: random.Random, counter: int, seats: list[int]) -> dict[int, object]:
        """Pool member for each opponent seat in ``seats``; seats absent from the result play the live strategy."""
        roll = rng.random()
        if roll < self.self_share:
            return {}
        if self.scripted and roll < self.self_share + self.scripted_share:
            return {seat: rng.choice(self.scripted) for seat in seats}  # each seat draws its own persona
        members = [m for m in self.members() if not isinstance(m, Scripted)]
        if not members:
            return {}
        if self.policy == "round-robin":
            start = rng.randrange(len(members))  # a fixed cycle would pin each member to the same seats
            return {seat: members[(start + i) % len(members)] for i, seat in enumerate(seats)}
        weights = self._weights(members)
        return {seat: rng.choices(members, weights)[0] for seat in seats}

    def _weights(self, members: list) -> list[float]:
        names = [self.name(m) for m in members]
        seen = [self.scores.get(n) for n in names]
        if any(s is None or s.count < MIN_SAMPLES for s in seen):
            return [1.0] * len(members)  # no evidence for some member yet: stay uniform
        raw = [math.exp(-s.mean / WEIGHT_TEMPERATURE) for s in seen]
        top = sum(raw)
        return [UNIFORM_MIX / len(members) + (1.0 - UNIFORM_MIX) * r / top for r in raw]

    # -- scores -----------------------------------------------------------------------------------------------
    def record(self, members: set[str], result_bb: float) -> None:
        for name in members:
            bucket = self.pending.setdefault(name, [0.0, 0.0])
            bucket[0] += result_bb
            bucket[1] += 1.0

    def export_pending(self) -> dict[str, list[float]]:
        out, self.pending = self.pending, {}
        return out

    def absorb(self, reports: list[dict[str, list[float]]]) -> None:
        """Fold worker reports into the decayed scores (call once per merge round, in the parent)."""
        for score in self.scores.values():
            score.total *= SCORE_DECAY
            score.count *= SCORE_DECAY
        for report in reports:
            for name, (total, count) in report.items():
                score = self.scores.setdefault(name, Score())
                score.total += total
                score.count += count
        live = {self.name(m) for m in self.members()}
        for name in [n for n in self.scores if n not in live]:
            del self.scores[name]  # a snapshot that left the pool

    def describe(self) -> str:
        parts = [f"{n} {s.mean:+.2f}" for n, s in sorted(self.scores.items()) if s.count]
        return "league vs " + (", ".join(parts) if parts else "no pool yet") + " (learner bb/traversal)"


# -- playing a member ---------------------------------------------------------------------------------------
def choose(member, state, player: int, group: str, bucket: int, n: int, table: NodeTable, anchor: EVPrior | None,
           rng: random.Random) -> int | None:
    """Index of the action ``member`` plays at this infoset, or None when a snapshot predates the node."""
    if isinstance(member, Scripted):
        return state.legal_actions().index(member.policy(state, player))
    if member == ANCHOR:
        row = anchor.rows.get(group, {}).get(bucket)
        probs = row if row is not None and len(row) == n else equity_policy(state, player)
    else:
        off = table.find(group, bucket, n)
        if off < 0 or off + n > len(member.probs):
            member.misses += 1
            return None
        probs = member.probs[off:off + n]
    r, acc = rng.random(), 0.0
    for i, p in enumerate(probs):
        acc += p
        if r < acc:
            return i
    return n - 1
