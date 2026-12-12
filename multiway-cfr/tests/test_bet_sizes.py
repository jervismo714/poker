import json
import random
from dataclasses import asdict

from multiway_cfr import adversaries
from multiway_cfr.evaluate import play
from multiway_cfr.game import BET_SIZES, CALL, DEFAULT_CONFIG, FOLD, Deal, State, size_menu, sized_config


def test_wide_menu_bets_a_third_two_thirds_pot_and_overbet_after_the_flop():
    wide = sized_config(3, "wide")
    assert sized_config(3) == DEFAULT_CONFIG and set(BET_SIZES) >= {"default", "wide"}
    state = State(Deal.random(random.Random(1), 3), wide)
    for action in (CALL, CALL, CALL):  # limp, limp, check: the flop
        state = state.apply(action)
    assert state.street == 1 and state.legal_actions()[:5] == [CALL, "t", "w", "p", "o"]
    assert all(label not in (FOLD, CALL, "a") for label, _ in wide.postflop_sizes)


def test_menu_survives_a_json_round_trip_and_tells_menus_apart():
    wide = sized_config(3, "wide")
    stored = json.loads(json.dumps(asdict(wide)))
    assert size_menu(stored) == size_menu(wide) != size_menu(DEFAULT_CONFIG)


def test_offtree_sizes_do_not_duplicate_labels_the_wide_menu_already_has():
    real = adversaries.offtree_config(sized_config(3, "wide"))
    labels = [label for label, _ in real.postflop_sizes]
    assert len(labels) == len(set(labels)) and dict(real.postflop_sizes)["o"] == 1.5


def test_a_wide_table_plays_to_the_end():
    wide = sized_config(6, "wide")
    rng = random.Random(3)
    bettor = lambda s, p: s.legal_actions()[-1] if rng.random() < 0.3 else CALL  # noqa: E731
    for _ in range(20):
        assert abs(sum(play(Deal.random(rng, 6), [bettor] * 6, wide))) < 1e-6
