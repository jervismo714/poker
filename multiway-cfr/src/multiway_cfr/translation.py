"""Action translation: map a bet size outside the abstraction onto the sizes the tree has.

Snapping to the nearest size is exploitable (an opponent bets just past the midpoint and is read as the
bigger size). Pseudo-harmonic mapping (Ganzfried and Sandholm, 2013) picks one of the two bracketing sizes
at random with weights that change smoothly with the bet, so no size is a reliable disguise.

Sizes are raise fractions of ``pot + amount_to_call``, the same unit as the tree's size labels.
"""

from __future__ import annotations

import random


def harmonic_weight_low(low: float, high: float, bet: float) -> float:
    """Probability of reading ``bet`` as ``low`` when ``low < bet < high`` (all sizes as fractions of the pot)."""
    return (high - bet) * (1 + low) / ((high - low) * (1 + bet))


def translate_size(points: list[tuple[str, float]], bet: float, rng: random.Random) -> str:
    """Label of the tree size that stands for ``bet``; ``points`` are (label, fraction), any order, non-empty."""
    ordered = sorted(points, key=lambda p: p[1])
    if bet <= ordered[0][1]:
        return ordered[0][0]
    if bet >= ordered[-1][1]:
        return ordered[-1][0]
    for (low_label, low), (high_label, high) in zip(ordered, ordered[1:]):
        if low <= bet <= high:
            if high == low:
                return low_label
            return low_label if rng.random() < harmonic_weight_low(low, high, bet) else high_label
    return ordered[-1][0]
