"""The hosted page: one plain-Cantonese page, current training up top, stopped work folded away."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "monitor.py"
NOW = 1.8e9 + 20 * 3600
SETTINGS = {"players": 9, "base": "tag", "tag_share": 0.4, "promote": True}


@pytest.fixture
def monitor():
    spec = importlib.util.spec_from_file_location("monitor_page_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def score(version, mean, hours, **extra):
    return {"series": "exploit9", "version": version, "iterations": version * 1000, "at": 1.8e9 + hours * 3600,
            "mean": mean, "se": 3.0, "hands": 2500, **extra}


def nine():
    """Run 1 (no settings recorded, v11 promoted), then run 2 with settings: three scores, the last one recent."""
    old = [score(v, 10.0 + v, v, bench="9p|2500|a") for v in range(12)]
    old[11]["promoted"] = True
    new = [score(12 + i, 30.0 + i, 18 + i * 0.5, bench="9p|2500|b", settings=SETTINGS,
                 tag_mean=-0.2, tag_se=6.0, tag_hands=10000) for i in range(3)]
    new[-1]["stats"] = {"hands": 1000, "vpip": 24.0, "pfr": 18.0, "threebet": 6.0, "cbet": 55.0, "wtsd": 28.0, "wsd": 51.0}
    return old + new


def three_old():
    return [{"series": "exploit", "version": v, "iterations": v, "at": 1.8e9 + v * 3600, "mean": 150.0 + v, "se": 14.0,
             "hands": 2500} for v in range(3)]


def test_page_leads_with_the_current_run_of_each_table(monitor):
    page = monitor.static_page({"nine": nine(), "exploit": three_old(), "entries": []}, NOW)
    top, rest = page.split('<h2 class="group">舊紀錄</h2>')
    assert "撲克 AI 訓練進度" in top and "9人-R2-v3" in top and "比規則機械人坐同一個位，每 100 手多贏 32" in top
    assert "訓練緊" in top and "TAG 底層" in top and "對 TAG 機械人" in top and "每個 bot 點打？" in top and "VPIP" in top
    assert "點睇啲數字？" in top and "bb/100" in top and "± 誤差" in top
    assert "3人-R1-v2" in top and "之後冇新分數" in top  # the 3-player run stopped 18 hours ago
    assert "9人-R1" in rest and "冠軍 9人-R1-v11" in rest and "舊系統" in rest
    assert top.index("9 人枱") < top.index("3 人枱")
    assert "Older composite index" not in page and "Warm start" not in page and "location.reload" not in page


def test_a_score_whose_range_covers_zero_is_too_close_to_call(monitor):
    assert monitor.judge(10.0, 3.0)[0] == "good" and monitor.judge(-10.0, 3.0)[0] == "bad"
    assert monitor.judge(-0.2, 6.0) == ("even", "未分勝負")
    assert monitor.whole(-0.2) == "0" and monitor.whole(19.2) == "+19" and monitor.whole(-13.4) == "-13"
    assert "-0" not in monitor.score_box("x", -0.22, 6.38, 2500)


def test_bad_histories_and_missing_data_never_stop_the_page(monitor):
    page = monitor.static_page({"nine": [{"version": 0, "mean": "bad", "se": 1, "at": 1.8e9}], "doc": None,
                                "compare": None, "others": {"x-history.json": None}, "entries": []}, NOW)
    assert "暫時未有評分" in page and "訓練電腦" not in page
    assert monitor.collect_runs([("a.json", [{"mean": 1.0}]), ("b.json", None)]) == {}


def test_computer_tiles_and_a_quiet_computer(monitor):
    doc = {"updated": "2027-01-15T08:00:00+00:00",
           "host": {"cpu_percent": 100.0, "cores": 2, "memory_used_gb": 7.0, "memory_total_gb": 12.0, "uptime_seconds": 86400}}
    now = 1_800_000_000 + 0.0  # 2027-01-15T08:00Z
    assert "100%" in monitor.computer_tiles(doc, now) and "7.0 / 12 GB" in monitor.computer_tiles(doc, now)
    assert "冇再報告" not in monitor.computer_tiles(doc, now)
    assert "冇再報告" in monitor.computer_tiles(doc, now + 3 * 3600)
    assert monitor.computer_tiles({"host": None}, now) == ""


def test_times_are_in_chinese_and_never_negative(monitor):
    assert monitor.zh_when(1_800_000_000) == "1月15日 09:00 巴黎 · 16:00 新加坡"
    assert monitor.zh_ago(-30) == "0 分鐘前" and monitor.zh_ago(150) == "2 小時前" and monitor.zh_ago(3 * 1440) == "3 日前"


def test_each_current_table_shows_its_training_speed(monitor):
    rows = nine()[12:]  # three versions half an hour apart, 1,000 iterations each
    assert monitor.per_hour(rows) == pytest.approx(2000.0)
    assert monitor.per_hour(rows[:1]) is None and monitor.per_hour([]) is None
    assert monitor.per_hour([dict(r, iterations=5) for r in rows]) is None  # the count never grew
    assert monitor.rate_words(21734.0) == "每小時大約訓練 21,700 次"
    page = monitor.static_page({"nine": nine(), "exploit": three_old(), "entries": []}, NOW)
    top = page.split('<h2 class="group">舊紀錄</h2>')[0]
    assert "每小時大約訓練 2,000 次" in top


def bot_doc():
    one = {"hands": 999, "vpip": 15.0, "pfr": 12.0, "won": 9.0, "threebet": 3.0, "cbet": 60.0, "wtsd": 25.0, "wsd": 50.0}
    return {"code": "x", "deals": 999, "at": NOW - 600,
            "tables": {"9": {"rules": dict(one, vpip=26.0), "tag": one, "raiser": dict(one, vpip=100.0, pfr=100.0)},
                       "3": {"tag": one}}}


def test_every_bot_gets_a_row_of_play_stats_with_odd_numbers_marked(monitor):
    page = monitor.static_page({"nine": nine(), "exploit": three_old(), "entries": [], "bots": bot_doc()}, NOW)
    section = page.split('<h2 class="group">每個 bot 點打？</h2>')[1].split("點睇啲數字？")[0]
    assert '<span class="aitag">AI</span><b>9人-R2-v3</b>' in section and "未有冠軍" in section  # picked by its scores
    assert "<b>TAG 機械人</b><small>緊兇 · 999 局</small>" in section and "狂加注機械人" in section and "規則機械人" in section
    assert '<span class="v hi">100.0%</span>' in section  # far above a regular's VPIP
    assert '<span class="v lo">15.0%</span>' in section  # TAG's 15% VPIP at 3 seats is far below
    assert '<span class="v">26.0%</span>' in section  # inside the range: no colour
    assert "常見 18–28%" in section and "贏" in section and "對手機械人" in section
    assert section.index('class="ai"') < section.index("<b>規則機械人</b>")  # the AI row comes first
    assert section.index("9 人枱") < section.index("3 人枱")


def test_the_champion_wins_over_a_better_scored_version(monitor):
    rows = [score(1, 50.0, 1, stats={"vpip": 20.0}, label="9人-R1-v1"),
            score(2, 10.0, 2, stats={"vpip": 30.0}, label="9人-R1-v2")]
    picked, why = monitor.strongest([{"rows": rows, "champion": "9人-R1-v2"}])
    assert picked["label"] == "9人-R1-v2" and why == "冠軍"
    picked, _ = monitor.strongest([{"rows": rows, "champion": None}])
    assert picked["label"] == "9人-R1-v1"
    assert monitor.strongest([{"rows": [score(1, 5.0, 1)], "champion": None}]) is None


def test_missing_or_broken_bot_stats_leave_the_page_standing(monitor):
    for bots in (None, {}, {"tables": "x"}, {"tables": {"9": {"tag": {"vpip": "x"}}}, "at": "y"}):
        page = monitor.static_page({"nine": nine(), "exploit": three_old(), "entries": [], "bots": bots}, NOW)
        assert "撲克 AI 訓練進度" in page


def test_replace_checklist_for_every_table_size(monitor):
    page = monitor.static_page({"nine": nine(), "exploit": three_old(), "entries": []}, NOW)
    section = page[page.index("幾時可以取代 rules+EV"):page.index("每個 bot 點打")]
    assert section.index("<h3>6 人枱") < section.index("<h3>9 人枱") < section.index("<h3>3 人枱")
    assert "7 人枱" not in page
    assert "呢個枱未有訓練" in section  # no 6-seat run in this sample
    assert "未有混合枱分數" in section and "全部喺範圍內" in section and "未量" in section


def test_a_version_passes_all_five_only_with_enough_deals_and_a_streak(monitor):
    settings = SETTINGS
    good = dict(mean=12.0, hands=10000, pool_mean=20.0, pool_se=3.0, pool_hands=10000, raiser_mean=-30.0, raiser_se=5.0, own_share=0.97,
                stats={"vpip": 24.0, "pfr": 18.0, "threebet": 6.0})
    rows = [score(v, **{**good, "mean": 12.0}, hours=v, settings=settings) for v in range(3)]
    checks = monitor.replace_checks(rows[-1], 9)
    assert all(ok for _, ok, _ in checks)
    card = monitor.replace_card(9, {"rows": rows})
    assert "達標" in card and "5/5" not in card and "而家連續 3 個" in card
    short = monitor.replace_checks({**rows[-1], "hands": 2500}, 9)
    assert short[0][1] is False and "2,500" in short[0][2]
    loose = monitor.replace_checks({**rows[-1], "stats": {"vpip": 90.0, "pfr": 60.0, "threebet": 27.0}}, 9)
    assert loose[2][1] is False and "3-bet 27%" in loose[2][2]
    beaten = monitor.replace_checks({**rows[-1], "raiser_mean": 40.0}, 9)
    assert beaten[1][1] is False
    assert monitor.replace_checks({**rows[-1], "own_share": 0.6}, 9)[3][1] is False
    card = monitor.replace_card(9, {"rows": rows[:2]})
    assert "4/5 項達標" in card and "而家連續 2 個" in card


def test_lag_score_and_leak_columns_show(monitor):
    row = score(1, 5.0, 1, tag_mean=2.0, tag_se=3.0, tag_hands=10000, lag_mean=-4.0, lag_se=5.0, lag_hands=2500)
    boxes = monitor.score_boxes(row)
    assert "對 LAG 機械人" in boxes and "2,500 局" in boxes
    assert "對 LAG 機械人" in monitor.reference_chart([row, score(2, 6.0, 2, lag_mean=1.0, lag_se=5.0)])
    row["stats"] = {"hands": 900, "vpip": 24.0, "pfr": 18.0, "blind_threebet": 12.5, "fold_to_threebet": 61.0,
                    "fold_to_half_pot": 48.0, "river_bluff": 35.0}
    table = monitor.bot_table(9, (row, "冠軍"), None)
    for words in ("盲位 3-bet", "被 3-bet 棄牌", "對半池注棄牌", "河牌詐唬", "12.5%", "61.0%", "48.0%", "35.0%"):
        assert words in table
    assert '<span class="v hi">61.0%' not in table and '<span class="v lo">' not in table.split("61.0%")[0][-40:]


def test_rules_is_the_only_headline_score_and_scripted_bots_are_reference(monitor):
    """TAG, LAG, the mixed table and the TAG that fights back (preflop only) all play fixed lines after the flop, so a
    version can farm them; they sit in a labelled reference row and a folded chart, and never squash the rules line."""
    row = score(1, 5.0, 1, tag_mean=470.0, tag_se=12.0, tag_hands=3000, lag_mean=700.0, lag_se=30.0,
                counter_mean=260.0, counter_se=9.0, counter_hands=3000)
    boxes = monitor.score_boxes(row)
    main, ref = boxes.split('<div class="ref">')
    assert "對規則機械人" in main and "+5" in main
    for name in ("對識反擊嘅 TAG", "對 TAG 機械人", "對 LAG 機械人"):
        assert name not in main and name in ref
    assert "反映呢啲測試枱嘅表現" in ref
    rows = [row, score(2, 6.0, 2, tag_mean=480.0, tag_se=12.0, counter_mean=270.0, counter_se=9.0, label="9人-R3-v2")]
    chart = monitor.run_chart(rows)
    assert "對規則機械人" in chart and "對 TAG 機械人" not in chart and "對識反擊嘅 TAG" not in chart and "+480" not in chart
    reference = monitor.reference_chart(rows)
    assert "對 TAG 機械人" in reference and "對識反擊嘅 TAG" in reference and "<details>" in reference
    band = monitor.headline({"rows": rows})
    assert "+6" in band and "TAG" not in band


def test_no_reference_row_without_scripted_scores_and_three_seat_rules_score_is_flagged_unpaired(monitor):
    boxes = monitor.score_boxes(score(1, 5.0, 1))
    assert 'class="ref"' not in boxes and "冇配對" not in boxes and "未有分數" not in boxes
    three = {"series": "exploit", "version": 1, "at": 1.8e9, "mean": -7.0, "se": 22.0, "hands": 2500,
             "tag_mean": 475.0, "tag_se": 13.0}
    assert "冇配對" in monitor.score_boxes(three)
    assert monitor.reference_chart([score(1, 5.0, 1)]) == ""


def test_strongest_without_a_champion_ignores_scripted_bot_scores(monitor):
    rows = [score(1, 10.0, 1, stats={"vpip": 20.0}, label="a", tag_mean=500.0, counter_mean=300.0),
            score(2, 12.0, 2, stats={"vpip": 30.0}, label="b", tag_mean=0.0, counter_mean=0.0)]
    picked, _ = monitor.strongest([{"rows": rows, "champion": None}])
    assert picked["label"] == "b"


def test_aggro_score_and_sizing_tells_show(monitor):
    sizing = {"river": {"pot": {"uses": 40, "share": 60.0, "bluff": 85.0, "showdowns": 35, "wsd": 20.0, "bet_fold": 0.0},
                        "half": {"uses": 30, "share": 40.0, "bluff": 3.0, "showdowns": 31, "wsd": 75.0, "bet_fold": 5.0}}}
    row = score(5, 20.0, 1, aggro_mean=-12.0, aggro_se=4.0, aggro_hands=1000, label="9人-R4-v1",
                stats={"hands": 1000, "vpip": 25.0, "sizing": sizing})
    assert "對大注詐唬跟注站" in monitor.score_boxes(row) and "對大注詐唬跟注站" in monitor.reference_chart([row, score(6, 1.0, 2, aggro_mean=-5.0, aggro_se=4.0)])
    card = monitor.sizing_card(9, (row, "冠軍"))
    assert "注碼有冇露底" in card and "落注 一池" in card and "85%" in card
    assert "見呢個注就跟" in card and "見呢個注就棄牌" in card and "注碼大細透露咗牌力" in card
    assert monitor.sizing_card(9, (score(6, 1.0, 1, stats={"hands": 10}), "冠軍")) == ""  # older versions: no card
    quiet = {"river": {"pot": {"uses": 5, "share": 100.0, "bluff": 100.0, "showdowns": 2, "wsd": 0.0, "bet_fold": 0.0}}}
    assert monitor.sizing_tells(quiet) == []  # too few bets to judge


def test_shover_score_shows_as_reference(monitor):
    row = score(5, 20.0, 1, shover_mean=-8.0, shover_se=5.0, shover_hands=1000, label="6人-R1-v1")
    assert "對全押狂人" in monitor.score_boxes(row)
    assert "對全押狂人" in monitor.reference_chart([row, score(6, 1.0, 2, shover_mean=3.0, shover_se=4.0)])


def test_paired_rules_and_replay_scores_are_headline_with_a_totals_note(monitor):
    row = score(5, 20.0, 1, real_mean=98.0, real_se=14.5, real_hands=1000, replay_mean=-150.0, replay_se=60.0,
                replay_hands=290, replay_advisor_mean=13.0, replay_notfold=55.0, replay_you_notfold=30.0,
                replay_agree=61.0, rules_base_mean=-33.3, rules_base_se=6.0, rules_base_hands=2500, tag_mean=220.0, tag_se=12.0, label="6人-R3-v3")
    main, ref = monitor.score_boxes(row).split('<div class="ref">')
    assert monitor.BASE_COMPARISON in main and "2,500 局" in main
    assert monitor.REALPOOL_SCORE in ref and monitor.REALPOOL_SCORE not in main
    assert "重播你嘅真實手牌" in main and "290 局" in main
    assert "bot 55%，你 30%" in main and "同你揀同一類動作 61%" in main and "跟足建議打就係 +13" in main
    chart = monitor.run_chart([row, score(6, 10.0, 2, real_mean=90.0, real_se=14.0, replay_mean=-120.0, replay_se=60.0)])
    assert monitor.BASE_COMPARISON in chart and monitor.REALPOOL_SCORE not in chart and "重播你嘅真實手牌" in chart and "對 TAG 機械人" not in chart
    assert "重播" not in monitor.score_boxes(score(1, 5.0, 1))


def six_runs():
    """6人-R1 (hourly) then 6人-R2 (new settings, starts lower): the reset dip must not read as a drop."""
    r3 = {"players": 6, "base": "tag", "rules_share": 0.2}
    r4 = dict(r3, spot_keys="coarse", runouts=32, row_margin=0.2, promote_on="mix")
    old = [score(i + 1, 20.0 - i, i, series="exploit6", settings=r3) for i in range(14)]
    new = [score(i + 1, -60.0 + 10 * i, 16 + 2 * i, series="exploit6", settings=r4) for i in range(2)]
    return old + new


def test_a_new_run_is_charted_after_the_old_one_faded_with_a_start_line(monitor):
    hist = six_runs()
    start = 1.8e9 + 14.2 * 3600  # trainer restarted after R3's last score, before R4's first
    doc = {"now_running": [{"service": "exploit", "phase": "Training the 6-player bot against the rules + EV bot",
                            "started_at": start}]}
    data = {"others": {"exploit6-history.json": hist}, "entries": [], "doc": doc}
    page = monitor.static_page(data, 1.8e9 + 19 * 3600)
    assert data["starts_out"] == {"6人-R2": round(start)}
    card = page.split('id="run-6"')[1].split('<p class="meta">最後評分')[0]
    assert "6人-R2-v2" in card and '<g class="prev">' in card and 'class="runmark"' in card
    assert "6人-R1 → 6人-R2" in card and "6人-R2 開始" in card and "淡色 = 上一輪 6人-R1" in card
    assert "唔代表退步" in card and monitor.zh_when(round(start)).split(" · ")[0] in card
    # the R3 and R4 lines are drawn apart: no polyline point lies on both sides of the start line
    assert card.count("<polyline") >= 2
    # a start kept from an earlier build wins, and a start outside the gap between the runs is ignored
    kept = monitor.run_starts(monitor.collect_runs([("exploit6-history.json", hist)]), doc, {"6人-R2": 123.0})
    assert kept == {"6人-R2": 123.0}
    late = {"now_running": [{"service": "exploit", "phase": "6-player", "started_at": 1.8e9 + 30 * 3600}]}
    assert monitor.run_starts(monitor.collect_runs([("exploit6-history.json", hist)]), late, {}) == {}


def test_a_single_run_keeps_its_version_axis(monitor):
    chart = monitor.run_chart([score(1, 5.0, 1, label="6人-R2-v1"), score(2, 6.0, 3, label="6人-R2-v2")])
    assert "runmark" not in chart and 'class="prev"' not in chart and ">v1<" in chart and ">v2<" in chart


def test_run_starts_are_kept_between_builds(monitor, tmp_path, monkeypatch):
    hist = six_runs()
    doc = {"now_running": [{"service": "exploit", "phase": "6-player", "started_at": 1.8e9 + 15 * 3600}]}
    monkeypatch.setattr(monitor, "fetch_static", lambda: {"others": {"exploit6-history.json": hist}, "entries": [], "doc": doc})
    starts = tmp_path / "run-starts.json"
    monitor.render_static(tmp_path / "index.html", starts_file=starts)
    assert '"6人-R2": 1800054000' in starts.read_text()
    doc["now_running"][0]["started_at"] = 1.8e9 + 40 * 3600  # restarted later in R4: the first start stays
    monitor.render_static(tmp_path / "index.html", starts_file=starts)
    assert '"6人-R2": 1800054000' in starts.read_text()
