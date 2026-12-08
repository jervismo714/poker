"""Card abstraction: map (hole cards, board) to a small number of buckets.

Preflop is lossless (169 strategically distinct hands). Postflop buckets combine
  * the percentile of the current made hand among random hands on that street,
  * a coarse draw level (flush / straight outs) on the flop and turn,
and a hand that does not improve on the board alone is forced into the weakest
bucket. This is far cruder than equity-distribution clustering: it ignores
board texture and how hands rank against the opponent's actual range.
"""

from __future__ import annotations

import bisect
import random
from functools import lru_cache

from .cards import evaluate

STRENGTH_BUCKETS = {3: 10, 4: 10, 5: 20}  # board size -> strength buckets
DRAW_LEVELS = 3


@lru_cache(maxsize=None)
def _cutoffs(board_size: int) -> list[int]:
    """Score quantiles of random hands on a street (deterministic sample)."""
    rng = random.Random(1234 + board_size)
    scores = sorted(evaluate(rng.sample(range(52), 2 + board_size)) for _ in range(30_000))
    n = STRENGTH_BUCKETS[board_size]
    return [scores[len(scores) * k // n] for k in range(1, n)]


def preflop_bucket(hole: tuple[int, int]) -> int:
    hi, lo = sorted((hole[0] >> 2, hole[1] >> 2), reverse=True)
    suited = hole[0] & 3 == hole[1] & 3
    return hi * 13 + lo + (169 if suited and hi != lo else 0)


def _draw_level(hole: tuple[int, int], board: tuple[int, ...]) -> int:
    cards = hole + board
    suits = [0] * 4
    for c in cards:
        suits[c & 3] += 1
    flush_draw = any(
        suits[s] == 4 and any(h & 3 == s for h in hole) for s in range(4)
    )
    mask = 0
    for c in cards:
        mask |= 1 << (c >> 2)
    hole_mask = 1 << (hole[0] >> 2) | 1 << (hole[1] >> 2)

    def straight(m: int) -> bool:
        return any((m >> low) & 0b11111 == 0b11111 for low in range(9)) or m & 0b1000000001111 == 0b1000000001111

    outs = 0
    for r in range(13):
        if not mask >> r & 1 and straight(mask | 1 << r) and not straight(mask):
            if (mask | 1 << r) & hole_mask:
                outs += 1
    score = (2 if flush_draw else 0) + (2 if outs >= 2 else 1 if outs == 1 else 0)
    return 0 if score == 0 else 1 if score <= 2 else 2


def postflop_bucket(hole: tuple[int, int], board: tuple[int, ...]) -> int:
    n = len(board)
    score = evaluate(hole + board)
    strength = bisect.bisect_right(_cutoffs(n), score)
    if score <= evaluate(board):  # hole cards add nothing: playing the board
        strength = 0
    if n == 5:
        return strength
    return strength * DRAW_LEVELS + _draw_level(hole, board)


# ---------------------------------------------------------------------------
# v2: equity-based buckets with draw level and board texture
# ---------------------------------------------------------------------------
#
# Each postflop hand is summarised by its expected hand strength (EHS): the share
# of random (opponent hand, remaining board) samples it beats, ties counting half.
# Samples come from a fixed set of pre-shuffled decks, so the same hand always
# gets the same estimate. EHS is quantised into equal-population buckets, then
# combined with the draw level (flop/turn) and a coarse board texture class.

_SAMPLES = {0: 60, 3: 40, 4: 40, 5: 48}
_N_DECKS = 64
_EHS_BUCKETS = {3: 6, 4: 6, 5: 8}
TEXTURES = 2  # 0 dry, 1 wet (paired board or three or more of one suit)


def _decks() -> list[list[int]]:
    rng = random.Random(99)
    out = []
    for _ in range(_N_DECKS):
        deck = list(range(52))
        rng.shuffle(deck)
        out.append(deck)
    return out


_DECKS = _decks()


def ehs(hole: tuple[int, int], board: tuple[int, ...]) -> float:
    """Monte Carlo expected hand strength against a random opponent hand."""
    n = len(board)
    need = 5 - n
    used = set(hole) | set(board)
    wins = 0.0
    for deck in _DECKS[: _SAMPLES[n]]:
        extra = []
        for c in deck:
            if c not in used:
                extra.append(c)
                if len(extra) == 2 + need:
                    break
        full = board + tuple(extra[2:])
        mine = evaluate(hole + full)
        theirs = evaluate((extra[0], extra[1]) + full)
        wins += 1.0 if mine > theirs else 0.5 if mine == theirs else 0.0
    return wins / _SAMPLES[n]


def texture(board: tuple[int, ...]) -> int:
    suits = [0] * 4
    ranks = [0] * 13
    for c in board:
        suits[c & 3] += 1
        ranks[c >> 2] += 1
    return 1 if max(suits) >= 3 or max(ranks) >= 2 else 0


@lru_cache(maxsize=None)
def _ehs_cutoffs(board_size: int) -> list[float]:
    rng = random.Random(4321 + board_size)
    values = []
    for _ in range(4000):
        cards = rng.sample(range(52), 2 + board_size)
        values.append(ehs((cards[0], cards[1]), tuple(cards[2:])))
    values.sort()
    n = _EHS_BUCKETS[board_size]
    return [values[len(values) * k // n] for k in range(1, n)]


def postflop_bucket_v2(hole: tuple[int, int], board: tuple[int, ...]) -> int:
    n = len(board)
    strength = bisect.bisect_right(_ehs_cutoffs(n), ehs(hole, board))
    tex = texture(board)
    if n == 5:
        return strength * TEXTURES + tex
    return (strength * DRAW_LEVELS + _draw_level(hole, board)) * TEXTURES + tex
