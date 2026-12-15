import random

from multiway_cfr import leaks
from multiway_cfr.game import CALL, FOLD, DEFAULT_CONFIG, Deal, State
from dataclasses import replace


def test_first_difference_finds_the_first_changed_move():
    mine = [(0, "first in", "AKs", "raise"), (1, "facing a bet, 1 opp", "top pair", "fold")]
    base = [(0, "first in", "AKs", "raise"), (1, "facing a bet, 1 opp", "top pair", "call")]
    assert leaks.first_difference(mine, base) == (1, "facing a bet, 1 opp", "top pair", "fold", "call")
    assert leaks.first_difference(mine, mine) is None


def test_groups_add_up_to_the_gap():
    players, deals = 6, 2
    where = (0, "first in", "72o", "raise", "fold")
    rows = [(seat, (-3.0 if seat == 0 else 0.0), where if seat == 0 else None)
            for _ in range(deals) for seat in range(players)]
    out = leaks.summarise_rows(rows, deals, players)
    assert out["gap"] == -50.0  # -3 bb per deal over 6 seats = -50 bb/100
    assert abs(sum(g["bb100"] for g in out["spot"]) - out["gap"]) < 1e-9
    assert out["spot"][0]["key"] == "BTN preflop first in: bot raise, base fold"
    assert out["hand"][0]["key"].endswith("[72o]")
    assert "Biggest losses" in leaks.report(out)


def test_recorder_keeps_only_its_seat():
    cfg = replace(DEFAULT_CONFIG, players=6)
    state = State(Deal.random(random.Random(3), 6), cfg)
    seat = state.to_move
    rec = leaks.Recorder(lambda s, p: CALL, seat)
    rec(state, seat)
    rec(state, (seat + 1) % 6)
    assert len(rec.moves) == 1 and rec.moves[0][0] == 0 and rec.moves[0][3] == "call"
    assert leaks.action_name(state, FOLD) == "fold"


def test_a_bot_compared_with_itself_never_disagrees():
    champion_cfg3 = DEFAULT_CONFIG
    cfg = replace(DEFAULT_CONFIG, players=6)
    out = leaks.compare({}, {}, champion_cfg3, cfg, 4, 1, luck=0, iterations=50, base="tag")
    assert out["gap"] == 0.0 and [g["key"] for g in out["street"]] == ["same play"]
