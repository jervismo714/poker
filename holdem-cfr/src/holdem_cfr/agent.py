"""Playing with a trained abstract strategy, including translation of real bets."""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence

from .games.nlhe import ALL_IN, CALL, FOLD, NLHEConfig, NLHEState


class StrategyAgent:
    """Samples from a stored strategy.

    Actions the strategy plays less than ``min_prob`` of the time are dropped and the
    rest renormalised: low-probability branches are mostly undertrained noise.
    Unseen infosets fall back to check/call.
    """

    def __init__(self, strategy: Mapping[str, Sequence[float]], seed: int = 0,
                 min_prob: float = 0.15) -> None:
        self.strategy = strategy
        self.min_prob = min_prob
        self.rng = random.Random(seed)
        self.decisions = 0
        self.fallbacks = 0

    def choose(self, state: NLHEState, player: int) -> str:
        actions = state.legal_actions()
        probs = self.strategy.get(state.infoset(player))
        self.decisions += 1
        if probs is None or len(probs) != len(actions):
            self.fallbacks += 1
            return CALL
        pruned = [p if p >= self.min_prob else 0.0 for p in probs]
        return self.rng.choices(actions, weights=pruned if any(pruned) else probs)[0]

    @property
    def fallback_rate(self) -> float:
        return self.fallbacks / self.decisions if self.decisions else 0.0


def harmonic_pick(frac: float, lo: float, hi: float, u: float) -> bool:
    """True to round ``frac`` down to ``lo``: pseudo-harmonic mapping (Ganzfried & Sandholm).

    ``u`` is a uniform draw in [0, 1). P(lo) = (hi - x)(1 + lo) / ((hi - lo)(1 + x)).
    """
    p_lo = (hi - frac) * (1 + lo) / ((hi - lo) * (1 + frac))
    return u < p_lo


def translate_raise(state: NLHEState, raise_to: int, real_pot: int, real_top: int,
                    real_to_call: int, u: float | None = None) -> str | None:
    """Map a real raise (as total bet) to an abstract action label.

    Sizes are compared as fractions of the pot-after-call, so the mapping is
    unaffected by drift between the real and abstract pots. A size between two
    abstract sizes is rounded to either by pseudo-harmonic probability using the
    draw ``u``; with ``u=None`` the nearest size wins. Returns None for a jam the
    abstract tree does not offer at this depth (the caller goes off tree).
    """
    cfg: NLHEConfig = state.cfg
    options = state.raise_targets()
    if not options:
        return CALL  # abstract raise cap reached: treat as a call
    if raise_to >= 0.95 * cfg.stack:
        return ALL_IN if ALL_IN in {label for label, _ in options} else None
    pot_after_call = max(real_pot + real_to_call, 1)
    frac = (raise_to - real_top) / pot_after_call
    sizes = cfg.preflop_sizes if state.street == 0 else cfg.postflop_sizes
    available = {label for label, _ in options}
    points = sorted((f, label) for label, f in sizes if label in available)
    if ALL_IN in available:
        points.append(((cfg.stack - real_top) / pot_after_call, ALL_IN))
    if not points:
        return ALL_IN
    if frac <= points[0][0]:
        return points[0][1]
    if frac >= points[-1][0]:
        return points[-1][1]
    (lo, lo_label), (hi, hi_label) = next(
        (a, b) for a, b in zip(points, points[1:]) if a[0] <= frac < b[0])
    if u is None:
        return lo_label if frac - lo <= hi - frac else hi_label
    return lo_label if harmonic_pick(frac, lo, hi, u) else hi_label


def real_raise_target(state: NLHEState, label: str, real_bets: tuple[int, int],
                      seat: int, min_raise: int) -> int:
    """Total bet in real chips for abstract raise ``label`` given real bets."""
    cfg = state.cfg
    if label == ALL_IN:
        return cfg.stack
    sizes = dict(cfg.preflop_sizes if state.street == 0 else cfg.postflop_sizes)
    top = max(real_bets)
    to_call = top - real_bets[seat]
    target = int(round(top + sizes[label] * (sum(real_bets) + to_call)))
    target = max(target, top + max(min_raise, cfg.big_blind))
    return cfg.stack if target >= 0.97 * cfg.stack else target


def off_tree_action(hole: tuple[int, int], board: tuple[int, ...],
                    real_bets: tuple[int, int], seat: int, margin: float = 0.12) -> str:
    """Call or fold when the real hand left the abstract tree.

    Calls only if equity against a random hand beats the pot odds by ``margin``
    (the opponent's raising range is stronger than random).
    """
    from .games.abstraction import ehs

    to_call = max(real_bets) - real_bets[seat]
    if to_call <= 0:
        return CALL
    required = to_call / (sum(real_bets) + to_call)
    return CALL if ehs(hole, board) >= required + margin else FOLD
