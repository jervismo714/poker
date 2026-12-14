import random
from dataclasses import replace

from multiway_cfr import playstats
from multiway_cfr.blackrain import BlackRainTag
from multiway_cfr.game import CALL, DEFAULT_CONFIG
from multiway_cfr.styles import CallingStation, LooseAggressive


def test_positions_are_counted_from_the_button():
    assert [playstats.position(9, s) for s in range(9)] == ["BTN", "SB", "BB", "UTG", "UTG+1", "UTG+2", "LJ", "HJ", "CO"]
    assert [playstats.position(7, s) for s in range(7)] == ["BTN", "SB", "BB", "UTG", "LJ", "HJ", "CO"]
    assert [playstats.position(3, s) for s in range(3)] == ["BTN", "SB", "BB"]


def test_counts_tell_an_aggressive_regular_from_a_passive_one():
    cfg = replace(DEFAULT_CONFIG, players=6)
    lag = playstats.observe(LooseAggressive(seed=1), BlackRainTag(seed=2), cfg, 600)
    station = playstats.observe(CallingStation(seed=1), BlackRainTag(seed=2), cfg, 600)
    assert lag["pfr"] > station["pfr"] and lag["cbet"] > 50 and station["threebet"] < lag["threebet"]
    assert station["wtsd"] > lag["wtsd"]
    assert set(lag["by_position"]) == {"BTN", "SB", "BB", "UTG", "HJ", "CO"}
    assert "c-bet" in playstats.line(lag)


def test_a_bot_that_never_bets_never_cbets_or_threebets():
    cfg = replace(DEFAULT_CONFIG, players=3)
    passive = lambda s, p: CALL  # noqa: E731
    stats = playstats.observe(passive, BlackRainTag(seed=2), cfg, 300)
    assert stats["pfr"] == 0 and stats["threebet"] == 0 and stats["cbet"] is None


def test_leak_checks_are_counted():
    from multiway_cfr.botstats import always_raise
    from multiway_cfr.blackrain import BlackRainTag
    from multiway_cfr.game import Config
    from multiway_cfr import playstats
    tag = BlackRainTag(seed=3).choose
    s = playstats.observe(tag, always_raise, Config(players=3), 300)
    for key in ("blind_threebet", "fold_to_threebet", "fold_to_half_pot", "river_bluff"):
        assert key in s
    assert s["blind_threebet"] is not None and 0 <= s["blind_threebet"] <= 100
    raiser = playstats.observe(always_raise, tag, Config(players=3), 300)
    assert raiser["river_bluff"] is None or 0 <= raiser["river_bluff"] <= 100


def test_a_half_pot_bet_and_a_river_bluff_are_recognised():
    from multiway_cfr import playstats
    from multiway_cfr.cards import parse_card
    from multiway_cfr.game import Config, Deal, State
    cards = lambda t: tuple(parse_card(x) for x in t.split())  # noqa: E731
    deal = Deal(hole=(cards("Ah Kd"), cards("2c 3c"), cards("Qs Qd")), board=cards("7h 7d 9s Jc 4h"))
    state = State(deal, Config(players=3))
    for a in "ccc":  # limp, limp, check: to the flop
        state = state.apply(a)
    assert not playstats.facing_half_pot(state)
    state = state.apply("h")
    assert playstats.facing_half_pot(state)
    assert playstats.is_bluff(state, 0)  # AK on 77-9-J-4: only the board's pair
    assert not playstats.is_bluff(state, 2)  # QQ makes two pair


def test_sizing_tells_count_each_bet_size_by_street():
    from multiway_cfr.game import ALL_IN, initial_state

    cfg = replace(DEFAULT_CONFIG, players=3)
    stats = playstats.observe(BlackRainTag(seed=1), BlackRainTag(seed=2), cfg, 600)
    sizing = stats["sizing"]
    assert set(sizing) <= {"flop", "turn", "river"} and "flop" in sizing
    for street, sizes in sizing.items():
        assert abs(sum(s["share"] for s in sizes.values()) - 100) < 1
        for name, s in sizes.items():
            assert s["uses"] > 0 and ("bluff" in s) == (street == "river")
            assert name.removeprefix("raise-") in ("half", "pot", "allin")
    state = initial_state(random.Random(1), cfg)
    assert playstats.size_name(state, ALL_IN).endswith("allin")
