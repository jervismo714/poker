"""The rule bots' play stats for the dashboard: the test bot, the won share, and the code-hash cache."""

import json

from multiway_cfr import botstats, playstats
from multiway_cfr.blackrain import BlackRainTag
from multiway_cfr.game import Config


def test_play_stats_count_the_share_of_hands_won():
    tag = BlackRainTag(seed=7).choose
    stats = playstats.observe(botstats.always_raise, tag, Config(players=3), 60)
    assert stats["vpip"] > 70 and stats["pfr"] == stats["vpip"]  # it only ever raises preflop (or folds to a 4th bet)
    assert 0 < stats["won"] <= 100


def test_an_up_to_date_file_is_not_measured_again(tmp_path, monkeypatch, capsys):
    out = tmp_path / "bot-stats.json"
    out.write_text(json.dumps({"code": botstats.code_hash(), "deals": botstats.DEALS, "tables": {"3": {}}}))
    monkeypatch.setattr(botstats, "measure", lambda *a, **k: (_ for _ in ()).throw(AssertionError("measured")))
    monkeypatch.setattr("sys.argv", ["botstats", "--out", str(out)])
    botstats.main()
    assert "up to date" in capsys.readouterr().out


def test_a_stale_file_is_replaced(tmp_path, monkeypatch):
    out = tmp_path / "bot-stats.json"
    out.write_text(json.dumps({"code": "old", "deals": botstats.DEALS, "tables": {}}))
    monkeypatch.setattr(botstats, "measure", lambda deals, sizes=botstats.SIZES, workers=1: {"3": {"tag": {"vpip": 15.0}}})
    monkeypatch.setattr("sys.argv", ["botstats", "--out", str(out)])
    botstats.main()
    doc = json.loads(out.read_text())
    assert doc["code"] == botstats.code_hash() and doc["tables"]["3"]["tag"]["vpip"] == 15.0
