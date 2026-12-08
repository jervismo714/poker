"""Exact exploitability for small games via a best response over information sets."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

Strategy = Mapping[str, Sequence[float]]


def best_response_value(root: Callable[[], object], strategy: Strategy, br_player: int) -> float:
    """Expected value for ``br_player`` when best-responding to ``strategy``.

    Works on groups of (state, reach) pairs that the best responder cannot tell
    apart; ``reach`` is the product of chance and opponent probabilities.
    """

    def settle(frontier):
        """Advance chance/opponent nodes; return (terminal value, br groups)."""
        value, groups = 0.0, {}
        stack = list(frontier)
        while stack:
            state, reach = stack.pop()
            if state.is_terminal():
                value += reach * state.utility(br_player)
            elif state.is_chance():
                for card, p in state.chance_outcomes():
                    stack.append((state.apply_chance(card), reach * p))
            elif state.player() == br_player:
                groups.setdefault(state.infoset(br_player), []).append((state, reach))
            else:
                actions = state.legal_actions()
                probs = strategy.get(state.infoset(state.player()))
                if probs is None:
                    probs = [1.0 / len(actions)] * len(actions)
                for a, p in zip(actions, probs):
                    if p > 0:
                        stack.append((state.apply(a), reach * p))
        return value, groups

    def solve(frontier) -> float:
        value, groups = settle(frontier)
        for group in groups.values():
            actions = group[0][0].legal_actions()
            value += max(solve([(s.apply(a), r) for s, r in group]) for a in actions)
        return value

    return solve([(root(), 1.0)])


def exploitability(root: Callable[[], object], strategy: Strategy) -> float:
    """Average best-response value over both seats (0 at Nash), in chips per hand."""
    return sum(best_response_value(root, strategy, p) for p in (0, 1)) / 2.0
