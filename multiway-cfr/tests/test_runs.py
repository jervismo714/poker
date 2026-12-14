from multiway_cfr import runs


def legacy(version, **extra):
    return {"series": "exploit9", "version": version, "at": 1.8e9 + version, "mean": 1.0, "se": 1.0, **extra}


SETTINGS = {"players": 9, "base": "tag", "rules_share": 0.6, "tag_share": 0.4, "pool_share": 0.0, "promote": True,
            "league": 0, "luck": 0, "bet_sizes": "default", "score_deals": 2500, "tag_deals": 10000, "pool_deals": 0,
            "champion": "abc"}


def nine_max_history():
    old = [legacy(v) for v in range(10)]  # 11 Dec: rules + EV only
    old += [legacy(v, tag_hands=2500) for v in range(10, 13)]  # TAG share 0.2 added: still the first run
    old += [legacy(13, tag_hands=10000, bench="9p|2500|v2"), legacy(14, tag_hands=10000, bench="9p|2500|v2")]
    return old


def test_old_history_is_mapped_not_rewritten():
    history = nine_max_history()
    before = [dict(e) for e in history]
    labels = [e["label"] for e in runs.assign(history, "exploit9-history.json")]
    assert labels[:13] == [f"9人-R1-v{v}" for v in range(13)]
    assert labels[13:] == ["9人-R2-v1", "9人-R2-v2"]
    assert history == before


def test_recorded_settings_continue_a_run_and_a_change_starts_the_next():
    history = nine_max_history()
    history.append({**legacy(15, tag_hands=10000, bench="9p|2500|v2"), "settings": SETTINGS})
    history.append({**legacy(16, tag_hands=10000, bench="9p|2500|v2"), "settings": SETTINGS})
    luck = {**SETTINGS, "luck": 200, "league": 4}
    history.append({**legacy(17, tag_hands=10000, bench="9p|2500|v2|luck200"), "settings": luck})
    history.append({**legacy(18, tag_hands=10000, bench="9p|2500|v2|luck200"), "settings": luck})
    labels = [e["label"] for e in runs.assign(history)]
    assert labels[13:] == ["9人-R2-v1", "9人-R2-v2", "9人-R2-v3", "9人-R2-v4", "9人-R3-v1", "9人-R3-v2"]
    grouped = runs.runs(history)
    assert [runs.run_name(g[0]) for g in grouped] == ["9人-R1", "9人-R2", "9人-R3"]
    assert [len(g) for g in grouped] == [13, 4, 2]


def test_a_new_history_counts_from_v1_and_a_side_history_starts_after_the_main_one():
    fresh = [{"series": "exploit", "version": v, "settings": {**SETTINGS, "players": 3}} for v in range(3)]
    assert [e["label"] for e in runs.assign(fresh)] == ["3人-R1-v1", "3人-R1-v2", "3人-R1-v3"]
    side = [{"series": "exploit", "version": v} for v in range(3)]
    assert [e["label"] for e in runs.assign(side, "exploit3-tag-history.json")] == ["3人-R2-v0", "3人-R2-v1", "3人-R2-v2"]


def test_champion_is_the_last_promoted_version():
    history = nine_max_history()
    history[11]["promoted"] = True
    assert runs.champion(history)["label"] == "9人-R1-v11"
    assert runs.champion(nine_max_history()) is None


def test_describe_and_shared_label():
    words = runs.describe(SETTINGS)
    assert "TAG 底層" in words and "TAG 40%" in words and "會升級" in words
    assert runs.describe(None) == "未有記錄設定（舊版）"
    assert "減運氣評分" in runs.describe({**SETTINGS, "luck": 200}) and "聯賽 4" in runs.describe({**SETTINGS, "league": 4})
    assert runs.shared_label(34) == "3人-共用-v34"


def load_monitor():
    import importlib.util
    from pathlib import Path
    script = Path(__file__).resolve().parent.parent / "scripts" / "monitor.py"
    spec = importlib.util.spec_from_file_location("monitor_runs", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_new_rules_version_starts_a_new_short_table_run_only(tmp_path):
    import argparse

    from multiway_cfr.exploit import run_settings
    from multiway_cfr.game import Config
    from multiway_cfr.rules_bot import VERSION

    champion = tmp_path / "champion.pkl"
    champion.write_bytes(b"one")
    args = argparse.Namespace(base="tag", rules_share=1.0, tag_share=0.0, pool_share=0.0, promote=False, league=0,
                              luck_samples=0, score_deals=2500, champion=champion)
    three = run_settings(args, Config(players=3), 0, 0)
    assert three["rules_version"] == VERSION >= 2 and "新 rules + EV" in runs.describe(three)
    assert not runs.same_run({"settings": {k: v for k, v in three.items() if k != "rules_version"}}, {"settings": three})
    assert "rules_version" not in run_settings(args, Config(players=9), 0, 0)  # 9-max rules + EV play is unchanged


def test_side_histories_are_found_by_name():
    from multiway_cfr.exploit import other_histories

    class Release:
        def assets(self):
            return dict.fromkeys(["exploit-history.json", "exploit9-history.json", "exploit3-tag-history.json",
                                  "exploit-strategy.pkl.xz", "stats.json"])

    assert other_histories(Release()) == ["exploit3-tag-history.json"]


def test_run_settings_name_the_bet_menu_and_the_champion(tmp_path):
    import argparse

    from multiway_cfr.exploit import run_settings
    from multiway_cfr.game import Config, sized_config

    champion = tmp_path / "champion.pkl"
    champion.write_bytes(b"one")
    args = argparse.Namespace(base="tag", rules_share=0.6, tag_share=0.4, pool_share=0.0, promote=True, league=4,
                              luck_samples=200, score_deals=2500, champion=champion)
    first = run_settings(args, Config(players=9), 10000, 0)
    assert first["bet_sizes"] == "default" and first["league"] == 4 and first["base"] == "tag"
    assert run_settings(args, sized_config(9, "wide"), 10000, 0)["bet_sizes"] == "wide"
    assert run_settings(args, Config(players=3), 10000, 0)["base"] is None  # the base only plays at bigger tables
    champion.write_bytes(b"two")
    assert run_settings(args, Config(players=9), 10000, 0)["champion"] != first["champion"]


def test_a_new_tag_version_starts_a_new_run():
    before = {"settings": {"players": 9, "tag_share": 0.4, "tag_version": None}}
    after = {"settings": {"players": 9, "tag_share": 0.4, "tag_version": 2}}
    assert not runs.same_run(before, after)
    assert "新 TAG" in runs.describe(after["settings"]) and "新 TAG" not in runs.describe({"players": 9})


def test_tag_version_three_is_its_own_run_and_label():
    v2 = {"settings": {"players": 9, "tag_share": 0.4, "tag_version": 2}}
    v3 = {"settings": {"players": 9, "tag_share": 0.4, "tag_version": 3}}
    assert not runs.same_run(v2, v3)
    assert "新 TAG v3" in runs.describe(v3["settings"]) and "v3" not in runs.describe(v2["settings"])


def test_lag_and_counter_shares_are_settings_only_when_used(tmp_path):
    import argparse

    from multiway_cfr.exploit import run_settings
    from multiway_cfr.game import Config

    champion = tmp_path / "champion.pkl"
    champion.write_bytes(b"one")
    args = argparse.Namespace(base="tag", rules_share=0.35, tag_share=0.4, pool_share=0.15, promote=True, league=4,
                              luck_samples=200, score_deals=2500, champion=champion, lag_share=0.0, counter_share=0.0)
    old = run_settings(args, Config(players=9), 10000, 2500)
    assert "lag_share" not in old and "counter_share" not in old  # an unchanged restart stays in the same run
    args.tag_share, args.lag_share, args.counter_share = 0.2, 0.15, 0.15
    new = run_settings(args, Config(players=9), 10000, 2500)
    assert new["lag_share"] == 0.15 and new["counter_share"] == 0.15
    assert not runs.same_run({"settings": old}, {"settings": new})
    assert "LAG 15%" in runs.describe(new) and "識反擊 TAG 15%" in runs.describe(new)


def test_aggro_share_is_a_setting_only_when_used(tmp_path):
    import argparse

    from multiway_cfr.exploit import run_settings
    from multiway_cfr.game import Config

    champion = tmp_path / "champion.pkl"
    champion.write_bytes(b"one")
    args = argparse.Namespace(base="tag", rules_share=0.35, tag_share=0.2, pool_share=0.15, promote=True, league=4,
                              luck_samples=200, score_deals=2500, champion=champion, lag_share=0.1,
                              counter_share=0.1, aggro_share=0.0)
    old = run_settings(args, Config(players=9), 2500, 1000)
    assert "aggro_share" not in old
    args.aggro_share = 0.1
    new = run_settings(args, Config(players=9), 2500, 1000)
    assert new["aggro_share"] == 0.1 and not runs.same_run({"settings": old}, {"settings": new})
    assert "大注詐唬跟注站 10%" in runs.describe(new)


def test_shover_share_is_a_setting_only_when_used(tmp_path):
    import argparse

    from multiway_cfr.exploit import run_settings
    from multiway_cfr.game import Config

    champion = tmp_path / "champion.pkl"
    champion.write_bytes(b"one")
    args = argparse.Namespace(base="tag", rules_share=0.35, tag_share=0.2, pool_share=0.15, promote=True, league=4,
                              luck_samples=200, score_deals=2500, champion=champion, shover_share=0.0)
    old = run_settings(args, Config(players=6), 2500, 1000)
    assert "shover_share" not in old
    args.shover_share = 0.05
    new = run_settings(args, Config(players=6), 2500, 1000)
    assert new["shover_share"] == 0.05 and not runs.same_run({"settings": old}, {"settings": new})
    assert "全押狂人 5%" in runs.describe(new)
