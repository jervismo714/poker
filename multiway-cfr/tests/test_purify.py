"""Purification of near-zero action probabilities."""

import random

import pytest

from multiway_cfr.agent import StrategyAgent, purify
from multiway_cfr.game import DEFAULT_CONFIG, Deal, State


def test_small_probabilities_are_dropped_and_the_rest_renormalised():
    assert purify([0.02, 0.58, 0.40], 0.05) == pytest.approx([0.0, 0.58 / 0.98, 0.40 / 0.98])


def test_threshold_zero_is_a_no_op_and_too_high_keeps_the_top_action():
    probs = [0.2, 0.5, 0.3]
    assert purify(probs, 0.0) == probs
    assert purify(probs, 0.9) == [0.0, 1.0, 0.0]


def test_agent_never_samples_a_purified_action():
    state = State(Deal.random(random.Random(1), 3), DEFAULT_CONFIG)
    actions = state.legal_actions()
    probs = [0.01] + [(0.99 / (len(actions) - 1))] * (len(actions) - 1)
    agent = StrategyAgent({state.infoset(state.to_move): probs}, seed=3, purify_below=0.05)
    assert all(agent.choose(state, state.to_move) != actions[0] for _ in range(300))
    raw = StrategyAgent({state.infoset(state.to_move): probs}, seed=3)
    assert any(raw.choose(state, state.to_move) == actions[0] for _ in range(3000))
