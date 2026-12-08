"""Kuhn poker rules.

Three cards (J < Q < K), two players, one ante each, a single bet of 1.
Actions: ``p`` (pass / check / fold) and ``b`` (bet / call).

A history is the string of actions so far, e.g. ``"pb"``. The information set
seen by a player is their private card followed by the history, e.g. ``"Qpb"``.
"""

from __future__ import annotations

from itertools import permutations

CARDS: tuple[int, ...] = (0, 1, 2)  # J, Q, K
CARD_NAMES: dict[int, str] = {0: "J", 1: "Q", 2: "K"}
ACTIONS: tuple[str, ...] = ("p", "b")

TERMINAL_HISTORIES = frozenset({"pp", "bp", "bb", "pbp", "pbb"})


def is_terminal(history: str) -> bool:
    return history in TERMINAL_HISTORIES


def current_player(history: str) -> int:
    return len(history) % 2


def payoff(cards: tuple[int, int], history: str) -> int:
    """Payoff to the player to move at terminal ``history`` (zero-sum)."""
    player = current_player(history)
    opponent = 1 - player
    if history[-1] == "p":
        if history == "pp":  # showdown for the ante
            return 1 if cards[player] > cards[opponent] else -1
        return 1  # the opponent folded to a bet
    # both players bet: showdown for 2
    return 2 if cards[player] > cards[opponent] else -2


def infoset_key(cards: tuple[int, int], history: str) -> str:
    return CARD_NAMES[cards[current_player(history)]] + history


def deals() -> list[tuple[int, int]]:
    """All 6 equally likely (player 0 card, player 1 card) deals."""
    return list(permutations(CARDS, 2))
