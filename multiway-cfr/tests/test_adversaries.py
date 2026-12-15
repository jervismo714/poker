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


def _six_max_turn_allin() -> State:
    """BTN AsKs all in on the turn of 2s 5s 8h Jd against QhQd, with eight more spades folded preflop."""
    from multiway_cfr.cards import parse_card
    from multiway_cfr.game import sized_config

    holes = ["AsKs", "3s4s", "QhQd", "6s7s", "8s9s", "TsJs"]
    hole = tuple((parse_card(h[:2]), parse_card(h[2:])) for h in holes)
    board = tuple(parse_card(c) for c in ["2s", "5s", "8h", "Jd", "Ac"])
    state = State(Deal(hole, board), sized_config(6))
    for action in "ffflflc" + "hc" + "ac":
        state = state.apply(action)
    assert state.is_terminal() and state.street == 2 and state.active() == [0, 2]
    return state


def test_all_in_settlement_keeps_folded_cards_out_of_the_deck():
    state = _six_max_turn_allin()
    bb = state.cfg.big_blind
    dead = set(state.deal.board[:4]) | {c for hole in state.deal.hole for c in hole}
    rivers = [c for c in range(52) if c not in dead]
    share = 0.0
    for r in rivers:
        mine, theirs = (evaluate.evaluate(state.deal.hole[p] + state.deal.board[:4] + (r,)) for p in (0, 2))
        share += 1.0 if mine > theirs else 0.5 if mine == theirs else 0.0
    truth = (share / len(rivers) * state.pot - state.invested[0]) / bb
    fixed = evaluate.final_utilities(state, random.Random(0), 32)[0] / bb
    old = evaluate.final_utilities(state, random.Random(0), 32, legacy_settle=True)[0] / bb
    assert abs(fixed - truth) < 1e-9
    assert abs(old - truth) > 25  # the old settlement handed the folded spades back to the deck


def test_exact_river_settles_a_turn_all_in_exactly_for_any_seed():
    state = _six_max_turn_allin()
    dead = set(state.deal.board[:4]) | {c for hole in state.deal.hole for c in hole}
    rivers = [c for c in range(52) if c not in dead]
    assert len(rivers) == 36  # more than 32 runouts: the old path samples
    share = 0.0
    for r in rivers:
        mine, theirs = (evaluate.evaluate(state.deal.hole[p] + state.deal.board[:4] + (r,)) for p in (0, 2))
        share += 1.0 if mine > theirs else 0.5 if mine == theirs else 0.0
    truth = share / len(rivers) * state.pot - state.invested[0]
    sampled, exact = set(), set()
    for seed in range(5):
        me = adversaries.Attacker(state.cfg, calling_station, seed=seed)
        me.runouts = 32
        sampled.add(round(me._terminal(state, 0), 9))
        me.exact_river = True
        exact.add(round(me._terminal(state, 0), 9))
    assert len(sampled) > 1  # the old path depends on the seed
    assert exact == {round(truth, 9)}
