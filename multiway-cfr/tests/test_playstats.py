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
