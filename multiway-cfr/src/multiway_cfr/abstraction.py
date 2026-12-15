"""Coarse card abstraction: (hole, board) -> small integer bucket.

Preflop is lossless (169 hand classes). Postflop buckets combine expected hand
strength against one random hand (quantised into equal-population buckets), a
draw level (flop/turn only) and a two-way board texture flag. Multiway pots make
EHS-vs-random optimistic, but the strategy is learned per bucket, so only the
*ranking* of hands matters, and that is preserved.
"""

from __future__ import annotations

import bisect
import random
from functools import cache

from .cards import evaluate

ABSTRACTION_VERSION = 1  # bump by hand when bucketing logic or infoset keys change
DRAW_LEVELS = 3
TEXTURES = 2  # 0 dry, 1 wet (paired board, or three or more of one suit)
EHS_BUCKETS = {3: 5, 4: 5, 5: 7}
_SAMPLES = {0: 48, 3: 24, 4: 24, 5: 32}
_N_DECKS = 64


def signature() -> str:
    """Fingerprint of everything that decides which bucket a hand falls in.

    Checkpoints record it so that strategies trained under different abstractions
    are never merged (their infoset keys would silently mean different things).
    The constants are hashed automatically; ``ABSTRACTION_VERSION`` covers code changes.
    """
    import hashlib
    parts = (ABSTRACTION_VERSION, DRAW_LEVELS, TEXTURES, sorted(EHS_BUCKETS.items()), sorted(_SAMPLES.items()), _N_DECKS)
    return hashlib.sha256(repr(parts).encode()).hexdigest()[:12]


def _decks() -> list[list[int]]:
    rng = random.Random(99)
    out = []
    for _ in range(_N_DECKS):
        deck = list(range(52))
        rng.shuffle(deck)
        out.append(deck)
    return out


_DECKS = _decks()


_EHS_MEMO: dict[tuple, float] = {}
_EHS_MEMO_LIMIT = 300_000


def ehs(hole: tuple[int, int], board: tuple[int, ...]) -> float:
    """Monte Carlo share of (opponent hand, runout) samples the hand beats.

    Samples come from fixed pre-shuffled decks, so a hand always gets the same value; the answer is remembered
    (training asks for the same hand and board again in every branch of a traversal: the bucket and the rules
    table's key both need it).
    """
    key = (hole, board)
    value = _EHS_MEMO.get(key)
    if value is None:
        if len(_EHS_MEMO) >= _EHS_MEMO_LIMIT:
            _EHS_MEMO.clear()
        value = _EHS_MEMO[key] = _ehs(hole, board)
    return value


def _ehs(hole: tuple[int, int], board: tuple[int, ...]) -> float:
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


def preflop_bucket(hole: tuple[int, int]) -> int:
    hi, lo = sorted((hole[0] >> 2, hole[1] >> 2), reverse=True)
    suited = hole[0] & 3 == hole[1] & 3
    return hi * 13 + lo + (169 if suited and hi != lo else 0)


def texture(board: tuple[int, ...]) -> int:
    suits, ranks = [0] * 4, [0] * 13
    for c in board:
        suits[c & 3] += 1
        ranks[c >> 2] += 1
    return 1 if max(suits) >= 3 or max(ranks) >= 2 else 0


def _has_straight(mask: int) -> bool:
    return any(mask >> low & 0b11111 == 0b11111 for low in range(9)) or mask & 0b1000000001111 == 0b1000000001111


def draw_level(hole: tuple[int, int], board: tuple[int, ...]) -> int:
    """0 = no draw, 1 = one draw (flush or straight), 2 = combo / strong draw."""
    cards = hole + board
    suits = [0] * 4
    mask = 0
    for c in cards:
        suits[c & 3] += 1
        mask |= 1 << (c >> 2)
    flush = any(suits[s] == 4 and any(h & 3 == s for h in hole) for s in range(4))
    hole_mask = 1 << (hole[0] >> 2) | 1 << (hole[1] >> 2)
    outs = 0
    if not _has_straight(mask):
        for r in range(13):
            if not mask >> r & 1 and _has_straight(mask | 1 << r) and (mask | 1 << r) & hole_mask:
                outs += 1
    score = (2 if flush else 0) + (2 if outs >= 2 else 1 if outs == 1 else 0)
    return 0 if score == 0 else 1 if score <= 2 else 2


@cache
def _cutoffs(board_size: int) -> list[float]:
    rng = random.Random(4321 + board_size)
    values = []
    for _ in range(3000):
        cards = rng.sample(range(52), 2 + board_size)
        values.append(ehs((cards[0], cards[1]), tuple(cards[2:])))
    values.sort()
    n = EHS_BUCKETS[board_size]
    return [values[len(values) * k // n] for k in range(1, n)]


def web_constants() -> dict:
    """Data a re-implementation needs to reproduce the buckets without Python's RNG."""
    warm_up()
    return {"samples": {str(n): _SAMPLES[n] for n in (3, 4, 5)},
            "cutoffs": {str(n): _cutoffs(n) for n in (3, 4, 5)}, "decks": _DECKS}


def warm_up() -> None:
    """Build the cutoff tables (call before forking workers)."""
    for n in EHS_BUCKETS:
        _cutoffs(n)


def postflop_bucket(hole: tuple[int, int], board: tuple[int, ...]) -> int:
    n = len(board)
    strength = bisect.bisect_right(_cutoffs(n), ehs(hole, board))
    tex = texture(board)
    if n == 5:
        return strength * TEXTURES + tex
    return (strength * DRAW_LEVELS + draw_level(hole, board)) * TEXTURES + tex
