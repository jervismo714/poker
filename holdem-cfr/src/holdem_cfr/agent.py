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


def translate_raise(state: NLHEState, raise_to: int, real_pot: int, real_top: int,
                    real_to_call: int) -> str | None:
    """Map a real raise (as total bet) to the nearest abstract action label.

    Sizes are compared as fractions of the pot-after-call, so the mapping is
    unaffected by drift between the real and abstract pots. Returns None for a
    jam the abstract tree does not offer at this depth (the caller goes off tree).
    """
    cfg: NLHEConfig = state.cfg
    options = state.raise_targets()
    if not options:
        return CALL  # abstract raise cap reached: treat as a call
    if raise_to >= 0.95 * cfg.stack:
        return ALL_IN if ALL_IN in {label for label, _ in options} else None
    frac = (raise_to - real_top) / max(real_pot + real_to_call, 1)
    sizes = cfg.preflop_sizes if state.street == 0 else cfg.postflop_sizes
    available = {label for label, _ in options}
    candidates = [(abs(frac - f), label) for label, f in sizes if label in available]
    if not candidates:
        return ALL_IN
    return min(candidates)[1]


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
