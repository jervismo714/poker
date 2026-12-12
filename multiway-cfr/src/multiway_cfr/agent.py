"""Play a trained strategy, with an equity fallback for unseen information sets."""

from __future__ import annotations

import random
from functools import lru_cache

from .abstraction import ehs
from .game import CALL, FOLD, State


@lru_cache(maxsize=200_000)
def _ehs(hole: tuple[int, int], board: tuple[int, ...]) -> float:
    return ehs(hole, board)


def hand_equity(state: State, player: int) -> float:
    """Rough equity against ``live`` random opponents: EHS raised to that power."""
    hole = state.deal.hole[player]
    board = state.deal.board[: (0, 3, 4, 5)[state.street]]
    return _ehs(hole, board) ** max(state.live_opponents(player), 1)


def pot_odds_action(state: State, player: int) -> str:
    """Check when free, otherwise call only if equity beats the pot odds."""
    to_call = state.top - state.bets[player]
    if to_call == 0:
        return CALL
    needed = to_call / (state.pot + to_call)
    return CALL if hand_equity(state, player) > 1.15 * needed else FOLD


DEFAULT_PURIFY = 0.2  # 0.1 gained ~23, 0.2 ~30, 0.3 ~33 bb/100 against the rules + EV model; more is closer to always playing the top action, which a fixed opponent cannot punish but an adaptive one could


def lookup(strategy: dict[str, list[float]], key: str, n: int) -> list[float] | None:
    """The row for infoset ``key`` with ``n`` actions: the plain key, or ``key#n`` when the tree changed its count."""
    probs = strategy.get(key)
    if probs is None or len(probs) != n:
        probs = strategy.get(f"{key}#{n}")
    return probs if probs is not None and len(probs) == n else None


def purify(probs: list[float], threshold: float) -> list[float]:
    """Zero every probability below ``threshold`` and renormalise (the largest is kept if all fall below)."""
    if threshold <= 0.0:
        return probs
    kept = [p if p >= threshold else 0.0 for p in probs]
    total = sum(kept)
    if total <= 0.0:
        top = max(range(len(probs)), key=probs.__getitem__)
        return [1.0 if i == top else 0.0 for i in range(len(probs))]
    return [p / total for p in kept]


class StrategyAgent:
    def __init__(self, strategy: dict[str, list[float]], seed: int = 0, purify_below: float = 0.0) -> None:
        self.strategy = strategy
        self.purify_below = purify_below
        self.rng = random.Random(seed)
        self.decisions = self.fallbacks = 0

    @property
    def fallback_rate(self) -> float:
        return self.fallbacks / max(self.decisions, 1)

    def choose(self, state: State, player: int) -> str:
        actions = state.legal_actions()
        if len(actions) == 1:
            return actions[0]
        self.decisions += 1
        probs = lookup(self.strategy, state.infoset(player), len(actions))
        if probs is None:
            self.fallbacks += 1
            return pot_odds_action(state, player)
        return self.rng.choices(actions, weights=purify(probs, self.purify_below))[0]
