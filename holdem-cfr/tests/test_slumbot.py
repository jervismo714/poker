import pytest

from holdem_cfr.games.cards import parse_card
from holdem_cfr.slumbot import replay, to_slumbot
from holdem_cfr.games.nlhe import CALL

HOLE = (parse_card("As"), parse_card("Kd"))


def test_preflop_limp_then_check_moves_to_flop():
    rp = replay("cc/", seat=0, hole=HOLE, board=(parse_card("2c"), parse_card("7d"), parse_card("9h")))
    assert rp.state.street == 1 and rp.state.player() == 1
    assert rp.real_bets == (100, 100) and rp.street_base == 100


def test_raise_translation_and_amount_format():
    # small blind (seat 0) opens to 300, big blind to act: abstract raise mapped, real bets tracked
    rp = replay("b300", seat=1, hole=HOLE, board=())
    assert rp.real_bets == (300, 100)
    assert rp.state.player() == 1
    assert to_slumbot(CALL, rp, 1) == "c"


def test_postflop_bet_amounts_are_per_street():
    flop = tuple(parse_card(c) for c in ("2c", "7d", "9h"))
    rp = replay("b300c/kb200", seat=1, hole=HOLE, board=flop)
    assert rp.real_bets == (500, 300) and rp.street_base == 300
    assert rp.state.player() == 1
    assert to_slumbot(CALL, rp, 1) == "c"


def test_all_in_call_with_empty_streets():
    rp = replay("b20000c///", seat=0, hole=HOLE, board=tuple(range(8, 13)))
    assert rp.over or rp.off_tree


def test_min_raise_respected():
    from holdem_cfr.agent import real_raise_target
    rp = replay("b1000", seat=1, hole=HOLE, board=())
    label = next(a for a in rp.state.legal_actions() if a not in ("f", "c", "a"))
    assert real_raise_target(rp.state, label, rp.real_bets, 1, rp.min_raise) >= 1000 + 900


def test_raise_beyond_abstract_cap_goes_off_tree():
    flop = tuple(parse_card(c) for c in ("2c", "7d", "9h"))
    rp = replay("cc/b100b400b1200b3000b8000", seat=0, hole=HOLE, board=flop)
    assert rp.off_tree and not rp.over
    assert to_slumbot(CALL, rp, 0) == "c"


def test_normal_line_stays_on_tree():
    assert not replay("b300", seat=1, hole=HOLE, board=()).off_tree


def test_no_raise_against_all_in():
    rp = replay("b20000", seat=1, hole=HOLE, board=())
    assert to_slumbot(CALL, rp, 1) == "c"


def test_near_all_in_call_keeps_playing():
    flop = tuple(parse_card(c) for c in ("2c", "7d", "9h"))
    rp = replay("b19279c/", seat=1, hole=HOLE, board=flop)
    assert rp.off_tree and not rp.over


def test_summarise_gives_bb_per_100_and_error():
    from math import sqrt

    from holdem_cfr.slumbot import summarise

    result = summarise([100, -100, 300, -300], 100, "bot", now=5.0)
    assert result["bb100"] == 0 and result["hands"] == 4 and result["at"] == 5.0
    assert result["se"] == pytest.approx(100 * sqrt(20 / 3 / 4))


def test_harmonic_translation_is_a_probability_between_neighbours():
    from holdem_cfr.agent import harmonic_pick
    assert harmonic_pick(0.5, 0.5, 1.0, 0.0) and not harmonic_pick(1.0, 0.5, 1.0, 0.0)
    mid = sum(harmonic_pick(0.7, 0.5, 1.0, i / 1000) for i in range(1000)) / 1000
    assert 0.0 < mid < 1.0


def test_salted_replay_is_deterministic_and_maps_between_sizes():
    flop = tuple(parse_card(c) for c in ("2c", "7d", "9h"))
    labels = {replay("cc/b130", seat=1, hole=HOLE, board=flop, salt=f"s{i}").state.history
              for i in range(40)}
    assert labels == {"cc/h", "cc/p"}
    a = replay("cc/b130", seat=1, hole=HOLE, board=flop, salt="x")
    assert a.state.history == replay("cc/b130", seat=1, hole=HOLE, board=flop, salt="x").state.history
