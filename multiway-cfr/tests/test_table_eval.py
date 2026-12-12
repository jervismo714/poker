import random
from dataclasses import replace

from multiway_cfr import table_eval
from multiway_cfr.blackrain import BlackRainTag
from multiway_cfr.game import DEFAULT_CONFIG, initial_state


def test_a_seven_seat_spot_is_the_nine_seat_spot_after_two_early_folds():
    seven, nine = (replace(DEFAULT_CONFIG, players=n) for n in (7, 9))
    asked = []

    def nine_seat_bot(state, player):
        assert state.cfg.players == 9 and state.history.startswith("ff") and state.to_move == player
        asked.append(player)
        return BlackRainTag(seed=1)(state, player)

    bot = table_eval.BiggerTable(nine_seat_bot, nine)
    rng = random.Random(3)
    for _ in range(40):
        state = initial_state(rng, seven)
        while not state.is_terminal():
            p = state.to_move
            action = bot(state, p)
            assert action in state.legal_actions()
            state = state.apply(action)
    assert set(asked) <= {0, 1, 2, 5, 6, 7, 8} and 8 in asked  # the 7-seat cutoff (6) plays as the 9-seat cutoff (8)
    assert [table_eval.big_seat(s, 7, 9) for s in range(7)] == [0, 1, 2, 5, 6, 7, 8]


def test_same_size_passes_straight_through():
    nine = replace(DEFAULT_CONFIG, players=9)
    bot = table_eval.BiggerTable(lambda s, p: "sentinel", nine)
    state = initial_state(random.Random(1), nine)
    assert bot(state, state.to_move) == "sentinel"
