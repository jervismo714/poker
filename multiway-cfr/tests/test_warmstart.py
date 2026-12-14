import pickle
import random
from dataclasses import replace

import pytest

from multiway_cfr import abstraction, warmstart
from multiway_cfr.bots import calling_station
from multiway_cfr.exploit import FIELD, Exploiter, checkpoint_path
from multiway_cfr.game import DEFAULT_CONFIG, FOLD, initial_state

NINE, SIX = replace(DEFAULT_CONFIG, players=9), replace(DEFAULT_CONFIG, players=6)


def test_seats_after_the_early_folds_move_down():
    assert warmstart.seat_map(9, 6) == {0: 0, 1: 1, 2: 2, 6: 3, 7: 4, 8: 5}
    assert warmstart.move_key("8:17:fffcc/h", 9, 6) == "5:17:cc/h"
    assert warmstart.move_key("0:4:ffffffc", 9, 6) == "0:4:fffc"
    assert warmstart.move_key("8:17:ffcc", 9, 6) is None   # the third early seat did not fold
    assert warmstart.move_key("4:1:f", 9, 6) is None       # a seat that folds first at the smaller table


def folder(state, player):
    """Folds whenever it can, so the early seats leave the hands the way the smaller table starts them."""
    actions = state.legal_actions()
    return FOLD if FOLD in actions and (state.street == 0 and player >= 3) else actions[1 if FOLD in actions else 0]


def test_moved_rows_are_the_same_spots_at_the_smaller_table(tmp_path):
    source, target = tmp_path / "nine", tmp_path / "six"
    source.mkdir()
    for seat in (0, 4, 8):
        me = Exploiter(NINE, folder, folder, seat, 0.0, seed=seat)
        me.train(150)
        me.save(checkpoint_path(source, seat))
    with (source / FIELD).open("wb") as f:
        pickle.dump({"strategy": {"8:3:fffc": [0.0, 1.0, 0.0], "3:3:": [1.0, 0.0]}, "version": 19,
                     "abstraction": abstraction.signature()}, f)
    lines = warmstart.warm_start(source, target, 6)
    assert len(lines) == 3 and not checkpoint_path(target, 1).exists()
    assert sorted(p.name for p in target.glob("seat*.ckpt")) == ["seat0.ckpt", "seat5.ckpt"]
    field = pickle.loads((target / FIELD).read_bytes())
    assert field["strategy"] == {"5:3:c": [0.0, 1.0, 0.0]} and field["version"] == 0

    six = Exploiter(SIX, calling_station, calling_station, 5, 0.0)
    six.load(checkpoint_path(target, 5))
    assert len(six.nodes) > 0 and six.iteration == 150
    rng = random.Random(1)
    checked = 0
    for key, (regret, _) in six.nodes.pairs():
        seat, _, history = key.split(":", 2)
        state = initial_state(rng, SIX)
        for action in history.partition("#")[0]:
            if action != "/":
                state = state.apply(action)
        assert state.to_move == int(seat) == 5
        if "#" not in history:
            assert len(state.legal_actions()) == len(regret)
        checked += 1
    assert checked == len(six.nodes)
    six.train(20)  # and it trains on from there


def test_refuses_a_target_that_already_trains(tmp_path):
    source, target = tmp_path / "nine", tmp_path / "six"
    source.mkdir()
    target.mkdir()
    Exploiter(NINE, calling_station, calling_station, 0, 0.0).save(checkpoint_path(source, 0))
    (target / "seat0.ckpt").write_bytes(b"x")
    with pytest.raises(SystemExit):
        warmstart.warm_start(source, target, 6)
