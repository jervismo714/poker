"""Equity scoring, the best attacker and the off-tree sizers."""

import random
from dataclasses import replace

from multiway_cfr import adversaries, evaluate
from multiway_cfr.agent import StrategyAgent
from multiway_cfr.bots import calling_station
from multiway_cfr.game import ALL_IN, CALL, DEFAULT_CONFIG, Deal, State


def allin_preflop(seed: int) -> State:
    state = State(Deal.random(random.Random(seed), 3), replace(DEFAULT_CONFIG, shove_threshold=0.0))
    while not state.is_terminal():
        actions = state.legal_actions()
        state = state.apply(ALL_IN if ALL_IN in actions else CALL)
    return state


def test_equity_matches_actual_result_when_the_board_is_complete():
    state = State(Deal.random(random.Random(3), 3), DEFAULT_CONFIG)
    while not state.is_terminal():
        state = state.apply(CALL)
    assert state.street == 3
    assert evaluate.final_utilities(state, random.Random(0), 16) == [state.utility(p) for p in range(3)]


def test_equity_is_zero_sum_and_independent_of_the_fallen_board():
    state = allin_preflop(5)
    assert state.street == 0 and len(state.active()) >= 2
    shares = evaluate.final_utilities(state, random.Random(1), 64)
    assert abs(sum(shares)) < 1e-6
    other = State.__new__(State)
    for name in State.__slots__:
        setattr(other, name, getattr(state, name))
    other.deal = Deal(state.deal.hole, tuple(reversed(state.deal.board)))
    assert evaluate.final_utilities(other, random.Random(1), 64) == shares


def test_equity_lowers_the_spread_of_a_hand_result():
    spread = {}
    for samples in (0, 48):
        results = [evaluate.final_utilities(allin_preflop(s), random.Random(s), samples)[0] for s in range(60)]
        mean = sum(results) / len(results)
        spread[samples] = sum((r - mean) ** 2 for r in results)
    assert spread[48] < spread[0]


def test_attacker_exploits_a_calling_station():
    cfg = DEFAULT_CONFIG
    strategy = adversaries.train_attacker(cfg, calling_station, 1500, seed=1)
    assert strategy
    attacker = StrategyAgent(strategy, seed=3)
    mean, se = evaluate.match(attacker.choose, [calling_station] * 2, 300, cfg, seed=2)
    assert mean > 3 * se


def test_translate_maps_off_tree_raises_to_the_nearest_known_size():
    cfg = DEFAULT_CONFIG
    real_cfg = adversaries.offtree_config(cfg)
    deal = Deal.random(random.Random(2), 3)
    real, shadow = State(deal, real_cfg), State(deal, cfg)
    assert "x" in real.legal_actions() and "x" not in shadow.legal_actions()
    assert adversaries.translate(real, shadow, "x", "nearest") == "s"
    assert adversaries.translate(real, shadow, "b", "nearest") == "l"
    assert adversaries.translate(real, shadow, CALL) == CALL


def test_offtree_match_runs_and_never_desyncs():
    strategy = adversaries.train_attacker(DEFAULT_CONFIG, calling_station, 300, seed=1)
    mean, se, fallback = adversaries.match_offtree(strategy, DEFAULT_CONFIG, 60, equity_samples=8)
    assert se > 0 and 0.0 <= fallback <= 1.0


def test_hard_rows_have_both_roles():
    strategy = adversaries.train_attacker(DEFAULT_CONFIG, calling_station, 300, seed=1)
    rows = adversaries.hard_rows(strategy, DEFAULT_CONFIG, 40, 200, 8)
    assert [r["role"] for r in rows] == ["attacker", "offtree"]
    assert abs(rows[0]["mean"] + rows[0]["attacker_gain"] / 2) < 0.01


def test_attacker_beats_a_weak_trained_target():
    from multiway_cfr.mccfr import MCCFR
    from multiway_cfr.game import initial_state

    rng = random.Random(1)
    solver = MCCFR(lambda: initial_state(rng, DEFAULT_CONFIG), 3, seed=1)
    solver.train(600)
    target = StrategyAgent(solver.average_strategy(), seed=11)
    strategy = adversaries.train_attacker(DEFAULT_CONFIG, target.choose, 6000, seed=4)
    gain, se, _ = adversaries.match_attacker(solver.average_strategy(), strategy, 600, DEFAULT_CONFIG, equity_samples=16)
    assert gain > 2 * se


def test_nearest_legal_turns_a_missing_size_into_a_raise_not_a_check():
    cfg = DEFAULT_CONFIG
    real = State(Deal.random(random.Random(2), 3), adversaries.offtree_config(cfg))
    assert adversaries.nearest_legal(real, "h", cfg) not in (CALL,)
    assert adversaries.nearest_legal(real, CALL, cfg) == CALL


def test_harmonic_translate_picks_only_bracketing_sizes():
    real_cfg = adversaries.offtree_config(DEFAULT_CONFIG)
    deal = Deal.random(random.Random(2), 3)
    real, shadow = State(deal, real_cfg), State(deal, DEFAULT_CONFIG)
    rng = random.Random(0)
    # "m" (1.0x pot-ish) lies between the tree's "s" (0.5) and "l" (1.5) preflop, so it may read as either
    picks = {adversaries.translate(real, shadow, "m", "harmonic", rng) for _ in range(100)}
    assert picks == {"s", "l"}
    assert {adversaries.translate(real, shadow, "x", "harmonic", rng) for _ in range(20)} == {"s"}
    assert {adversaries.translate(real, shadow, "b", "harmonic", rng) for _ in range(20)} <= {"l", ALL_IN}
