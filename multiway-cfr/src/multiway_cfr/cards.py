"""Card helpers and a 7-card hand evaluator.

Cards are ints 0-51: ``rank = card // 4`` (0 = deuce ... 12 = ace) and
``suit = card % 4``. ``evaluate`` returns an int; larger beats smaller.
"""

from __future__ import annotations

RANKS = "23456789TJQKA"
SUITS = "cdhs"


def card_name(card: int) -> str:
    return RANKS[card // 4] + SUITS[card % 4]


def parse_card(text: str) -> int:
    return RANKS.index(text[0].upper()) * 4 + SUITS.index(text[1].lower())


def _build_tables() -> tuple[list[int], list[int]]:
    straight = [-1] * 8192  # top rank of the best straight in a rank mask, or -1
    top5 = [0] * 8192  # five highest ranks of a mask, packed 4 bits each
    for mask in range(8192):
        ranks = [r for r in range(12, -1, -1) if mask >> r & 1]
        packed = 0
        for r in (ranks + [0] * 5)[:5]:
            packed = packed << 4 | r
        top5[mask] = packed
        for high in range(12, 3, -1):  # ace-high ... six-high
            if all(mask >> (high - k) & 1 for k in range(5)):
                straight[mask] = high
                break
        else:
            if mask & 0b1000000001111 == 0b1000000001111:  # wheel: A2345
                straight[mask] = 3
    return straight, top5


_STRAIGHT, _TOP5 = _build_tables()


def _pack(ranks: list[int]) -> int:
    packed = 0
    for r in (ranks + [0] * 5)[:5]:
        packed = packed << 4 | r
    return packed


def evaluate(cards) -> int:
    """Score the best five-card hand among 5-7 cards."""
    counts = [0] * 13
    suit_masks = [0, 0, 0, 0]
    for c in cards:
        r = c >> 2
        counts[r] += 1
        suit_masks[c & 3] |= 1 << r
    mask = suit_masks[0] | suit_masks[1] | suit_masks[2] | suit_masks[3]

    flush_mask = 0
    for sm in suit_masks:
        if sm.bit_count() >= 5:
            flush_mask = sm
    if flush_mask:
        high = _STRAIGHT[flush_mask]
        if high >= 0:
            return 8 << 20 | high

    quads, trips, pairs = [], [], []
    for r in range(12, -1, -1):
        n = counts[r]
        if n == 4:
            quads.append(r)
        elif n == 3:
            trips.append(r)
        elif n == 2:
            pairs.append(r)

    if quads:
        kicker = max((r for r in range(13) if counts[r] and r != quads[0]), default=0)
        return 7 << 20 | _pack([quads[0], kicker])
    if trips and (len(trips) > 1 or pairs):
        pair = max(trips[1:] + pairs)
        return 6 << 20 | _pack([trips[0], pair])
    if flush_mask:
        return 5 << 20 | _TOP5[flush_mask]
    high = _STRAIGHT[mask]
    if high >= 0:
        return 4 << 20 | high
    if trips:
        kickers = [r for r in range(12, -1, -1) if counts[r] and r != trips[0]][:2]
        return 3 << 20 | _pack([trips[0]] + kickers)
    if len(pairs) >= 2:
        kicker = max((r for r in range(13) if counts[r] and r not in pairs[:2]), default=0)
        return 2 << 20 | _pack([pairs[0], pairs[1], kicker])
    if pairs:
        kickers = [r for r in range(12, -1, -1) if counts[r] and r != pairs[0]][:3]
        return 1 << 20 | _pack([pairs[0]] + kickers)
    return _TOP5[mask]
