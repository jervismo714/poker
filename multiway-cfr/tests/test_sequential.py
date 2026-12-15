import math
import random

from multiway_cfr.hybrid import gains_adjusted
from multiway_cfr.sequential import OBF_005, Sequential, constant


def false_stop_rate(looks: int, paths: int, seed: int = 5) -> float:
    """Share of null random walks (mean 0) that cross the boundary at some look: should be about 5%."""
    rng = random.Random(seed)
    c = constant(looks)
    wrong = 0
    for _ in range(paths):
        total = 0.0
        for k in range(1, looks + 1):
            total += rng.gauss(0.0, 1.0)  # one look's worth of deals, scaled to unit variance
            if abs(total / math.sqrt(k)) > c * math.sqrt(looks / k):
                wrong += 1
                break
    return wrong / paths


def test_constants_keep_the_overall_error_at_five_percent():
    for looks in (4, 10):
        rate = false_stop_rate(looks, 40_000)
        assert 0.04 < rate < 0.06, (looks, rate)
    # peeking with a plain 1.96 at each of 10 looks would call far more coin flips decided
    rng = random.Random(1)
    naive = 0
    for _ in range(10_000):
        total = 0.0
        for k in range(1, 11):
            total += rng.gauss(0.0, 1.0)
            if abs(total / math.sqrt(k)) > 1.96:
                naive += 1
                break
    assert naive / 10_000 > 0.15


def test_stops_only_on_looks_and_before_the_cap():
    stop = Sequential(1000, 250)
    assert stop.looks == 4 and stop.c == OBF_005[4]
    clear = [1.0 + 0.01 * (i % 3) for i in range(250)]
    assert stop(clear) and not stop(clear[:249]) and not stop(clear * 4)
    noise = [(-1) ** i * 1.0 for i in range(250)]
    assert not stop(noise)
    assert abs(stop.boundary(250) - OBF_005[4] * 2) < 1e-12 and abs(stop.boundary(1000) - OBF_005[4]) < 1e-12
    assert constant(13) == OBF_005[15] and constant(40) > OBF_005[20]


def test_an_early_stop_plays_the_first_deals_of_the_full_score():
    from dataclasses import replace

    from multiway_cfr.game import DEFAULT_CONFIG

    cfg = replace(DEFAULT_CONFIG, players=3)
    always_raise = lambda s, p: s.legal_actions()[-1]  # noqa: E731
    always_fold = lambda s, p: s.legal_actions()[0]  # noqa: E731
    full_raw, full_adj = gains_adjusted(always_raise, always_fold, cfg, 40, 7, 4)
    raw, adj = gains_adjusted(always_raise, always_fold, cfg, 40, 7, 4, stop=lambda values: len(values) == 20)
    assert len(raw) == 20 and raw == full_raw[:20] and adj == full_adj[:20]


def test_scorer_records_the_deals_played_and_the_cap(monkeypatch):
    from multiway_cfr import exploit

    monkeypatch.setattr(exploit, "LUCK", 0)
    out = exploit._summary([1.0, 2.0, 3.0], [1.0, 2.0, 3.0], "tag_", 1000)
    assert out["tag_hands"] == 3 and out["tag_planned"] == 1000
    assert "tag_planned" not in exploit._summary([1.0, 2.0], [1.0, 2.0], "tag_", 2)
    monkeypatch.setattr(exploit, "SEQUENTIAL", 0)
    assert exploit._stop(1000) is None
    monkeypatch.setattr(exploit, "SEQUENTIAL", 250)
    stop = exploit._stop(2500, center=40.0)
    assert stop.looks == 10 and stop.center == 40.0
