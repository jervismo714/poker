"""Stopping a duplicate score early once its sign is clear (a group-sequential test).

For a side score the question is whether the bot wins or loses against that table (``center`` 0); for the rules + EV
score of a run that promotes, whether it beats the field's own score (``center`` = the field's mean), which is the
decision the score feeds. A score plays its deals in a fixed order, so the first ``n`` deals of a long score are exactly a short score. Every
``step`` deals the scorer looks at the running result; it stops when ``|mean / se|`` passes an O'Brien-Fleming
boundary, ``C(K) * sqrt(K / k)`` at look ``k`` of ``K``, else it plays on to the cap (today's deal count). The
constant ``C(K)`` makes the chance of stopping on the wrong sign at most ``alpha`` (two-sided 5%) over all the looks
together, as one test at the cap would; looking without it (stop at the first |z| > 2) would call a coin flip
decided far more often. The boundary is very strict at the first looks (|z| > 6.6 at the first of 10) and close to
an ordinary test at the last one, so only scores that are clearly far from zero stop early.

What stops early is reported as it is: the mean and standard error of the deals actually played, and their count in
``<prefix>hands``; the standard error is then larger than at the cap. A mean taken at an early stop leans a little
away from zero (it stopped because it was far out); with the strict early boundary this is small next to the
standard error.
"""

from __future__ import annotations

import math

from .evaluate import summarise

# O'Brien-Fleming constants C(K) for K equally spaced looks, two-sided alpha 0.05 (Jennison and Turnbull 2000,
# table 2.3); tests/test_sequential.py checks them by simulation.
OBF_005 = {1: 1.960, 2: 1.977, 3: 2.004, 4: 2.024, 5: 2.040, 6: 2.053, 7: 2.063, 8: 2.072, 9: 2.080, 10: 2.087,
           11: 2.092, 12: 2.098, 15: 2.110, 20: 2.126}
STEP = 250


def constant(looks: int) -> float:
    """``C(K)``: the table's value, or the next larger K's (slightly stricter) where K is not in the table."""
    for k in sorted(OBF_005):
        if k >= looks:
            return OBF_005[k]
    return OBF_005[max(OBF_005)] + 0.003 * (looks - max(OBF_005))  # far past the table: a little stricter still


class Sequential:
    """``stop(values)``: whether a score of at most ``cap`` deals, looked at every ``step`` deals, can stop now:
    whether its mean (bb/100) is clearly above or below ``center`` (0, or the field's score for the main one)."""

    def __init__(self, cap: int, step: int = STEP, center: float = 0.0) -> None:
        self.cap, self.step, self.center = cap, max(1, step), center
        self.looks = max(1, math.ceil(cap / self.step))
        self.c = constant(self.looks)

    def boundary(self, n: int) -> float:
        k = math.ceil(n / self.step)
        return self.c * math.sqrt(self.looks / k)

    def __call__(self, values: list[float]) -> bool:
        n = len(values)
        if n >= self.cap or n % self.step:
            return False
        mean, se = summarise(values)
        return se > 0 and abs(mean - self.center) / se > self.boundary(n)
