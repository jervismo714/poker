import gzip
import json
import random
from dataclasses import asdict

import pytest

from multiway_cfr import abstraction
from multiway_cfr.game import DEFAULT_CONFIG, initial_state
from multiway_cfr.mccfr import MCCFR
from multiway_cfr.warm_start import EVPrior, PriorMismatch


def write_prior(path, nodes, signature=None, cfg=None):
    doc = {"abstraction": signature or abstraction.signature(), "cfg": cfg or asdict(DEFAULT_CONFIG),
           "hands": 1, "decisions": 1, "nodes": nodes}
    path.write_bytes(gzip.compress(json.dumps(doc).encode()))
    return path


def first_infoset(seed=3):
    state = initial_state(random.Random(seed), DEFAULT_CONFIG)
    group, bucket = state.infoset_parts(state.to_move)
    return state, group, bucket, len(state.legal_actions())


def test_new_infoset_starts_at_prior(tmp_path):
    state, group, bucket, n = first_infoset()
    counts = [0] * n
    counts[-1] = 40
    prior = EVPrior.load(write_prior(tmp_path / "p.json.gz", {group: {str(bucket): counts}}), asdict(DEFAULT_CONFIG))
    solver = MCCFR(lambda: state, 3)
    solver.prior = prior
    solver.train(1)
    node, off = solver.nodes.locate(group, bucket, n)
    regrets = solver.nodes.regret[off:off + n]
    assert max(range(n), key=lambda i: regrets[i]) == n - 1
    assert prior.seeded >= 1


def test_unknown_infoset_stays_uniform(tmp_path):
    state, group, bucket, n = first_infoset()
    prior = EVPrior.load(write_prior(tmp_path / "p.json.gz", {}), asdict(DEFAULT_CONFIG))
    solver = MCCFR(lambda: state, 3)
    solver.prior = prior
    solver.train(1)
    assert prior.seeded == 0 and prior.fallbacks > 0


def test_unknown_infoset_without_fallback_stays_uniform(tmp_path):
    state, group, bucket, n = first_infoset()
    prior = EVPrior.load(write_prior(tmp_path / "p.json.gz", {}), asdict(DEFAULT_CONFIG), fallback_strength=0.0)
    solver = MCCFR(lambda: state, 3)
    solver.prior = prior
    solver.train(1)
    assert prior.fallbacks == 0 and prior.skipped > 0


def test_equity_policy_folds_trash_and_raises_monsters():
    from multiway_cfr.game import Deal, State
    from multiway_cfr.warm_start import equity_policy
    aces = Deal(((51, 50), (0, 5), (9, 14)), (20, 24, 28, 32, 36))
    state = State(aces, DEFAULT_CONFIG)  # button acts first, facing the big blind
    actions = state.legal_actions()
    probs = equity_policy(state, state.to_move)
    assert sum(probs) == pytest.approx(1.0) and min(probs) > 0
    assert probs[actions.index("f")] < 0.3
    weak = State(Deal(((0, 5), (51, 50), (9, 14)), (20, 24, 28, 32, 36)), DEFAULT_CONFIG)
    assert equity_policy(weak, weak.to_move)[weak.legal_actions().index("f")] > 0.5


def test_prior_probabilities_are_smoothed_and_normalised(tmp_path):
    prior = EVPrior.load(write_prior(tmp_path / "p.json.gz", {"0:": {"5": [3, 0, 1]}}))
    probs = prior.rows["0:"][5]
    assert sum(probs) == pytest.approx(1.0)
    assert min(probs) > 0 and probs[0] > probs[2] > probs[1]


def test_seed_skips_a_row_with_the_wrong_action_count(tmp_path):
    prior = EVPrior.load(write_prior(tmp_path / "p.json.gz", {"0:": {"5": [3, 1]}}))
    regret, strat = [0.0] * 3, [0.0] * 3
    prior.fallback_strength = 0.0
    prior.seed(None, 0, "0:", 5, 0, 3, regret, strat)
    assert regret == [0.0] * 3 and prior.skipped == 1


def test_refuses_other_abstraction_or_game(tmp_path):
    with pytest.raises(PriorMismatch):
        EVPrior.load(write_prior(tmp_path / "a.json.gz", {}, signature="deadbeef0000"))
    other = {**asdict(DEFAULT_CONFIG), "big_blind": 200}
    with pytest.raises(PriorMismatch):
        EVPrior.load(write_prior(tmp_path / "b.json.gz", {}), other)
