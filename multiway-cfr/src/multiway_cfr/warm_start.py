"""Seed MCCFR with a behavioural prior so training starts from an existing player instead of uniform play.

The prior is a table ``(seat:history, bucket) -> action counts`` built by ``poker-advisor/tools/ev-prior.js``:
the advisor's rules + EV model's choice at every information set that random play reaches. When the solver
creates an infoset the prior knows, it writes

* ``regret = regret_scale * p`` so regret matching plays ``p`` on the first visit, and
* ``strategy_sum = strategy_sum_scale * iteration * p`` so the average strategy starts at ``p`` as well: linear
  averaging weights a visit by its iteration number, so the prior counts as ``strategy_sum_scale`` visits made now.

Both are ordinary starting values: CFR+ floors and linear averaging wash them out as real regrets and iteration
weights grow, so frequently visited infosets move away from the prior quickly and rare ones stay close to it.
The table only covers the spots EV sampling reached. For any other infoset the prior falls back to a smooth
equity-versus-pot-odds rule (``equity_policy``) at half the strength, so no spot starts as pure noise. A node two parallel workers create in the same
round is seeded by both, and the merge adds their values, so its prior is up to ``workers`` times stronger.
"""

from __future__ import annotations

import gzip
import json
import math
from dataclasses import dataclass
from pathlib import Path

from . import abstraction
from .agent import hand_equity
from .game import ALL_IN, CALL, FOLD

SMOOTHING = 0.25  # pseudo-count added to every action so one sample is not a certainty
REGRET_SCALE = 30_000.0  # chips: 300 big blinds; the strongest setting tried (see docs/warm-start.md)
STRATEGY_SUM_SCALE = 150.0  # visits' worth of average-strategy weight (at the creation iteration) given to the prior
FALLBACK_STRENGTH = 0.5  # the equity rule is weaker evidence than the EV model, so it counts half
FLOOR = 0.02  # no legal action starts below this share


class PriorMismatch(ValueError):
    """The prior was built for a different abstraction or game."""


@dataclass
class EVPrior:
    rows: dict[str, dict[int, list[float]]]
    regret_scale: float = REGRET_SCALE
    strategy_sum_scale: float = STRATEGY_SUM_SCALE
    fallback_strength: float = FALLBACK_STRENGTH  # 0 disables the equity rule
    seeded = 0
    fallbacks = 0
    skipped = 0

    @classmethod
    def load(cls, path: Path, cfg_dict: dict | None = None, **scales: float) -> EVPrior:
        doc = json.loads(gzip.decompress(Path(path).read_bytes()))
        if doc["abstraction"] != abstraction.signature():
            raise PriorMismatch(f"prior built under abstraction {doc['abstraction']}, "
                                f"installed code is {abstraction.signature()}")
        if cfg_dict is not None and not _same_game(doc["cfg"], cfg_dict):
            raise PriorMismatch("prior was built for a different betting game than the one being trained")
        rows = {group: {int(bucket): _probabilities(counts) for bucket, counts in buckets.items()}
                for group, buckets in doc["nodes"].items()}
        return cls(rows, **scales)

    def __len__(self) -> int:
        return sum(len(buckets) for buckets in self.rows.values())

    def seed(self, state, player: int, group: str, bucket: int, off: int, n: int, regret, strat,
             iteration: int = 1, regret_weight: float = 1.0) -> None:
        """Write the prior for a freshly created infoset (zeroed values at ``off``).

        ``regret_weight`` scales the regret seed to the size of the solver's updates (1 for CFR+, the iteration for LCFR)."""
        probs = self.rows.get(group, {}).get(bucket)
        weight = 1.0
        if probs is None or len(probs) != n:
            if self.fallback_strength <= 0.0:
                self.skipped += 1
                return
            probs, weight = equity_policy(state, player), self.fallback_strength
            self.fallbacks += 1
        else:
            self.seeded += 1
        for i, p in enumerate(probs):
            regret[off + i] = weight * regret_weight * self.regret_scale * p
            strat[off + i] = weight * self.strategy_sum_scale * max(iteration, 1) * p

    @property
    def hit_rate(self) -> float:
        """Share of new infosets the EV table had a row for (this process only; forked workers keep their own counts)."""
        return self.seeded / max(self.seeded + self.fallbacks + self.skipped, 1)


def _probabilities(counts: list[float]) -> list[float]:
    total = sum(counts) + SMOOTHING * len(counts)
    return [(c + SMOOTHING) / total for c in counts]


def _same_game(prior_cfg: dict, cfg: dict) -> bool:
    keys = ("players", "stack", "small_blind", "big_blind", "max_raises", "shove_threshold", "allin_spr",
            "preflop_sizes", "postflop_sizes")
    return all(_plain(prior_cfg.get(k)) == _plain(cfg.get(k)) for k in keys)


def _plain(value):
    """Tuples and lists compare equal (JSON has only lists)."""
    return [_plain(v) for v in value] if isinstance(value, (list, tuple)) else value


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, x))))


def equity_policy(state, player: int) -> list[float]:
    """A smooth baseline for spots the EV table never saw: continue when equity beats pot odds, raise with strong hands.

    Returns probabilities over ``state.legal_actions()``. Fold and check/call share what is left after raising;
    raise mass goes to the sized raises first and a quarter of it to all-in when other sizes exist.
    """
    actions = state.legal_actions()
    equity = hand_equity(state, player)
    to_call = state.top - state.bets[player]
    raises = [i for i, a in enumerate(actions) if a not in (FOLD, CALL)]
    if to_call > 0:
        needed = to_call / (state.pot + to_call)
        continue_p = _sigmoid((equity - 1.15 * needed) / 0.08)
    else:
        continue_p = 1.0
    raise_p = continue_p * _sigmoid((equity - (0.7 if to_call > 0 else 0.62)) / 0.07) if raises else 0.0
    probs = [0.0] * len(actions)
    for i in raises:
        weight = 0.25 if actions[i] == ALL_IN and len(raises) > 1 else 1.0
        probs[i] = weight
    mass = sum(probs[i] for i in raises)
    for i in raises:
        probs[i] = raise_p * probs[i] / mass
    probs[actions.index(CALL)] = continue_p - raise_p
    if FOLD in actions:
        probs[actions.index(FOLD)] = 1.0 - continue_p
    probs = [max(p, FLOOR) for p in probs]
    total = sum(probs)
    return [p / total for p in probs]
