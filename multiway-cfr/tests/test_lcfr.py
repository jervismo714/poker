"""Linear CFR with negative-regret pruning (the Pluribus recipe)."""

import array
import random
from types import SimpleNamespace

import pytest

from multiway_cfr.game import Config, initial_state
from multiway_cfr.mccfr import MCCFR
from multiway_cfr.merge import MergeError, check_compatible
from multiway_cfr.warm_start import EVPrior

CFG = Config(players=3)


def solver(seed: int = 1, **kwargs) -> MCCFR:
    rng = random.Random(seed)
    return MCCFR(lambda: initial_state(rng, CFG), 3, seed=seed, **kwargs)


def test_update_weight_is_one_for_cfr_plus_and_the_iteration_for_lcfr():
    plain, lin, capped = solver(), solver(lcfr=True), solver(lcfr=True, lcfr_until=50)
    for s in (plain, lin, capped):
        s.iteration = 200
    assert (plain.update_weight(), lin.update_weight(), capped.update_weight()) == (1.0, 200.0, 50.0)


def test_lcfr_keeps_negative_regrets_but_never_below_the_floor():
    s = solver(lcfr=True, prune_after=10**9, regret_floor=100.0)
    s.train(60)
    regrets = list(s.nodes.regret)
    assert min(regrets) < 0.0
    assert min(regrets) >= -100.0 * 60 - 1e-6


def test_cfr_plus_still_floors_at_zero():
    s = solver(prune_after=10**9)
    s.train(60)
    assert min(s.nodes.regret) >= 0.0


def test_pruning_skips_very_negative_actions_often_but_not_always():
    s = solver(lcfr=True, prune_after=0, prune_threshold=10.0, prune_prob=0.9)
    s.iteration = 100  # limit = 1000
    regrets = [-5_000.0, 50.0, -500.0]
    kept = [s._explored(list(regrets), 50.0, 3) for _ in range(2000)]
    assert all(1 in k and 2 in k for k in kept)  # positive and mildly negative actions are always walked
    share = sum(0 in k for k in kept) / len(kept)
    assert 0.0 < share < 0.2  # at 5x the limit the skip chance is the full 0.9


def test_no_pruning_during_the_warm_up():
    s = solver(lcfr=True, prune_after=1_000, prune_threshold=1.0)
    s.iteration = 10
    assert list(s._explored([-1e9, 5.0], 5.0, 2)) == [0, 1]


def test_all_actions_pruned_falls_back_to_walking_all():
    s = solver(lcfr=True, prune_after=0, prune_threshold=1.0, prune_prob=1.0)
    s.iteration = 10
    assert len(s._explored([-1e9, -1e9], 0.0, 2)) == 2


def test_prior_seed_scales_with_the_update_weight():
    p = EVPrior({"g": {3: [0.25, 0.75]}}, regret_scale=100.0, strategy_sum_scale=1.0, fallback_strength=0.0)
    regret, strat = array.array("d", [0.0] * 2), array.array("d", [0.0] * 2)
    p.seed(SimpleNamespace(), 0, "g", 3, 0, 2, regret, strat, iteration=7, regret_weight=7.0)
    assert list(regret) == pytest.approx([7 * 100 * 0.25, 7 * 100 * 0.75])


def test_merge_refuses_to_mix_regret_modes():
    a = {"cfg": CFG.__dict__ | {}, "regret_mode": "lcfr"}
    b = {"cfg": CFG.__dict__ | {}}
    with pytest.raises(MergeError):
        check_compatible(a, b, "b")
