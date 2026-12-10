"""Pseudo-harmonic action translation."""

import random

import pytest

from multiway_cfr.translation import harmonic_weight_low, translate_size

POINTS = [("h", 0.5), ("p", 1.0), ("a", 3.0)]


def test_weight_is_one_at_the_low_size_and_zero_at_the_high_size():
    assert harmonic_weight_low(0.5, 1.0, 0.5) == pytest.approx(1.0)
    assert harmonic_weight_low(0.5, 1.0, 1.0) == pytest.approx(0.0)


def test_weight_matches_the_published_formula():
    # (B - x)(1 + A) / ((B - A)(1 + x)) with A=0.5, B=1, x=0.75
    assert harmonic_weight_low(0.5, 1.0, 0.75) == pytest.approx(0.25 * 1.5 / (0.5 * 1.75))


def test_outside_the_range_snaps_to_the_end_sizes():
    rng = random.Random(0)
    assert translate_size(POINTS, 0.1, rng) == "h"
    assert translate_size(POINTS, 9.0, rng) == "a"


def test_inside_picks_both_neighbours_with_the_formula_frequency():
    rng = random.Random(1)
    picks = [translate_size(POINTS, 0.75, rng) for _ in range(20_000)]
    assert set(picks) == {"h", "p"}
    assert picks.count("h") / len(picks) == pytest.approx(harmonic_weight_low(0.5, 1.0, 0.75), abs=0.02)


def test_exact_tree_size_is_deterministic_and_input_order_is_irrelevant():
    rng = random.Random(2)
    assert {translate_size(list(reversed(POINTS)), 1.0, rng) for _ in range(50)} == {"p"}
