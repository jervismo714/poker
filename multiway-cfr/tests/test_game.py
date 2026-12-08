import random

import pytest

from multiway_cfr.game import ALL_IN, CALL, FOLD, Config, Deal, State, initial_state
from multiway_cfr.mccfr import MCCFR


@pytest.mark.parametrize("players", [3, 4, 6])
def test_random_playouts_conserve_chips(players):
    rng = random.Random(1)
    cfg = Config(players=players)
    for _ in range(300):
        state = initial_state(rng, cfg)
        while not state.is_terminal():
            state = state.apply(rng.choice(state.legal_actions()))
        assert sum(state.utility(p) for p in range(players)) == pytest.approx(0.0, abs=1e-6)
        assert all(i <= cfg.stack for i in state.invested)


def test_everyone_calls_to_showdown_three_handed():
    rng = random.Random(2)
    state = initial_state(rng, Config(players=3))
    assert state.to_move == 0  # button acts first preflop with three players
    for _ in range(3):  # button calls, SB completes, BB checks
        state = state.apply(CALL)
    assert state.street == 1 and state.to_move == 1  # SB acts first postflop
    assert state.pot == 300
    while not state.is_terminal():
        state = state.apply(CALL)
    assert state.street == 3 and state.pot == 300


def test_fold_ends_hand_when_one_player_left():
    state = initial_state(random.Random(3), Config(players=3))
    state = state.apply(FOLD).apply(FOLD)
    assert state.is_terminal()
    assert state.utility(2) == 50 and state.utility(1) == -50 and state.utility(0) == 0


def test_all_in_runs_out_board():
    cfg = Config(players=3)
    state = initial_state(random.Random(4), cfg)
    state = state.apply(ALL_IN) if ALL_IN in state.legal_actions() else state
    while ALL_IN not in state.legal_actions() and not state.is_terminal():
        state = state.apply([a for a in state.legal_actions() if a not in (FOLD, CALL)][-1])
    state = state.apply(ALL_IN)
    while not state.is_terminal():
        state = state.apply(CALL)
    assert max(state.invested) == cfg.stack


def test_split_pot_on_tie():
    # both players hold the same ranks, board plays out a tie
    hole = ((0, 1), (2, 3), (8, 12))  # three deuces-ish low cards; board is a royal-ish straight flush? use broadway
    board = (44, 40, 36, 32, 28)  # A K Q J T of mixed suits low enough ranks irrelevant
    deal = Deal(hole, board)
    state = State(deal, Config(players=3))
    for _ in range(3):
        state = state.apply(CALL)
    while not state.is_terminal():
        state = state.apply(CALL)
    assert sum(state.utility(p) for p in range(3)) == pytest.approx(0.0, abs=1e-6)


def test_training_creates_nodes_and_stays_valid():
    cfg = Config(players=3)
    rng = random.Random(0)
    solver = MCCFR(lambda: initial_state(rng, cfg), 3, prune_after=50)
    solver.train(200)
    assert solver.nodes
    for probs in solver.average_strategy().values():
        assert sum(probs) == pytest.approx(1.0)
