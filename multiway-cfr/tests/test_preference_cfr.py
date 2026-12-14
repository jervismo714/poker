import argparse

from multiway_cfr import exploit
from multiway_cfr.bots import calling_station
from multiway_cfr.exploit import Exploiter, Preference
from multiway_cfr.game import DEFAULT_CONFIG


def test_preference_covers_only_postflop_bets_of_its_sizes():
    pref = Preference(3.0, 0.0, "h")
    assert pref.applies("rcc/h")
    assert pref.applies("rcc/hc/ch#4")
    assert not pref.applies("rcc/p")
    assert not pref.applies("rcc/c")
    assert not pref.applies("rh")  # preflop
    assert Preference(3.0, 0.0, "hp").applies("rcc/p")
    assert not Preference().active() and Preference(1.0, 0.1).active()


def test_preference_from_args_is_off_by_default_and_a_run_setting_when_on(tmp_path):
    assert exploit.preference_of(argparse.Namespace()) is None
    on = exploit.preference_of(argparse.Namespace(prefer_call=3.0, call_slack=0.1, prefer_call_sizes="h"))
    assert on == Preference(3.0, 0.1, "h")


def _row(me, regret, visits, history="rcc/h"):
    _, off = me.nodes.locate(f"0:{history}", 5, len(regret))
    for i, r in enumerate(regret):
        me.nodes.regret[off + i] = r
    me.visits[f"0:5:{history}"] = visits
    return f"0:5:{history}"


def test_degree_and_slack_turn_a_close_fold_into_a_call_only_where_covered():
    me = Exploiter(DEFAULT_CONFIG, calling_station, calling_station, 0, 0.0)
    close = _row(me, [120.0, 50.0, 0.0], 100)                # fold leads call by 0.7 chips per visit
    far = _row(me, [900_000.0, 10.0, 0.0], 100, "rcc/hc/h")  # fold leads by 9,000 chips (90 bb) per visit
    other = _row(me, [120.0, 50.0, 0.0], 100, "rcc/p")       # a pot bet: not covered
    assert me.strategy()[close] == [1.0, 0.0, 0.0]
    me.preference = Preference(3.0, 0.0, "h")                # 50 * 3 = 150 beats 120
    assert me.strategy()[close] == [0.0, 1.0, 0.0]
    me.preference = Preference(1.0, 0.01, "h")               # 0.7 chips per visit is within 1 chip (0.01 bb)
    play = me.strategy()
    assert play[close] == [0.0, 1.0, 0.0]
    assert play[far] == [1.0, 0.0, 0.0] and play[other] == [1.0, 0.0, 0.0]


def test_training_with_a_preference_still_runs_and_resumes(tmp_path):
    me = Exploiter(DEFAULT_CONFIG, calling_station, calling_station, 0, 0.0, seed=2)
    me.preference = Preference(3.0, 0.0, "hpa")
    me.train(100)
    path = tmp_path / "seat0.pkl"
    me.save(path)
    again = Exploiter(DEFAULT_CONFIG, calling_station, calling_station, 0, 0.0, seed=2)
    again.load(path)
    assert again.iteration == 100 and again.preference is None


def test_tag_preflop_slack_plays_the_tags_action_unless_another_leads_by_more():
    me = Exploiter(DEFAULT_CONFIG, calling_station, calling_station, 0, 0.0)
    close = _row(me, [0.0, 300.0, 0.0, 0.0], 100, "ff")      # limping leads folding by 3 chips per visit
    far = _row(me, [0.0, 90_000.0, 0.0, 0.0], 100, "fff")   # by 900 chips (9 bb) per visit
    me.tag_rows = {close: 0, far: 0}                          # the TAG folds both
    me.preference = Preference(tag_slack=1.0)                 # up to 1 bb per visit
    play = me.strategy()
    assert play[close] == [1.0, 0.0, 0.0, 0.0]
    assert play[far] == [0.0, 1.0, 0.0, 0.0]
    me.preference = Preference(tag_degree=400.0)              # weighs the fold's regret up: 0 stays 0
    assert me.strategy()[close] == [0.0, 1.0, 0.0, 0.0]


def test_training_with_the_tag_preference_remembers_the_tags_actions_and_resumes(tmp_path):
    me = Exploiter(DEFAULT_CONFIG, calling_station, calling_station, 0, 0.0, seed=2)
    me.preference = Preference(tag_degree=2.0, tag_slack=0.5)
    me.train(60)
    assert me.tag_rows and all(key.count("/") == 0 for key in me.tag_rows)  # preflop rows only
    path = tmp_path / "seat0.pkl"
    me.save(path)
    again = Exploiter(DEFAULT_CONFIG, calling_station, calling_station, 0, 0.0, seed=2)
    again.load(path)
    assert again.tag_rows == me.tag_rows


def test_tag_preference_is_a_run_setting_only_when_on():
    call_only = exploit._preference_setting(Preference(3.0, 0.1, "h"))
    assert call_only == {"degree": 3.0, "slack": 0.1, "sizes": "h"}
    both = exploit._preference_setting(Preference(3.0, 0.1, "h", 2.0, 1.0))
    assert both["tag_degree"] == 2.0 and both["tag_slack"] == 1.0
    args = argparse.Namespace(prefer_tag_preflop=2.0, tag_preflop_slack=1.0)
    assert exploit.preference_of(args) == Preference(1.0, 0.0, "h", 2.0, 1.0)
