"""Public dashboard presentation only: release fixtures, no training or network."""
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "monitor.py"
T0 = 1_800_000_000


@pytest.fixture
def monitor():
    spec = importlib.util.spec_from_file_location("focus_monitor", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def row(n, **extras):
    return {"series": "exploit6", "version": n, "at": T0 + n * 1800, "iterations": 1000 * n,
            "mean": 20.25, "se": 5.0, "hands": 2500, "field_version": 1, "bench": "6p|2500|a1b2c3",
            "settings": {"players": 6, "base": "tag"}, "tag_mean": 20.0 + n, "tag_se": 4.0, "tag_hands": 2500,
            "pool_mean": 27.77, "pool_se": 2.0, "pool_hands": 1000,
            "stats": {"vpip": 20.9, "pfr": 20.5, "threebet": 9}, **extras}


def group(monitor, rows):
    return monitor.collect_runs([("six.json", rows)])[6]


def test_focused_static_page(monitor):
    rows = [row(1, promoted=True, settings={"players": 6, "base": "rules"})]
    rows.extend(row(i) for i in range(2, 10))
    rows[-1].update(would_promote=True, field_mean=50, field_mix_mean=60,
                    raw_mean=24, rules_base_mean=0.25, rules_base_se=1.0, rules_base_hands=2500)
    page = monitor.static_page({"others": {"six.json": rows},
                                "nine": [row(1, series="exploit9", settings={"players": 9})]}, T0 + 30000)
    active, rest = page.split('<i id="now"></i>', 1)
    # R6 leads with a pending card; the R5-era scores must not stand in for an R6 score.
    assert '6人-R6-V1' in active and '首輪評分待核實' in active and '以下 R5 分數只作歷史參考' in active
    assert 'R2-v8' not in active and '+20.2' not in active and 'class="focus"' not in active
    history, legacy = rest.split('<div data-views="r9 r3" class="runs">', 1)
    assert history.startswith('<details data-views="overview r6" class="big focus-history">'
                              '<summary>R5 歷史評分同設定</summary>')
    assert history.endswith('</details>') and '6 人枱 · 歷史評分 · R2-v8' in history
    assert '今代 vs 現任冠軍' in history and 'R2-v8 對 R1-v1' in history
    assert '未有同牌結果' in history and '配對差額、95% 區間同局數：—' in history
    headline = history.split('<section class="card focus-trend"')[0]
    assert '+50.0' not in headline and '+60.0' not in headline and '+24.0' not in headline
    assert '+20.2 <small>bb/100</small>' in history and '2,500</b> / 10,000 局' in history
    assert '基準 A（唔係現任冠軍）：+0.2' in history
    assert '前版平均 · 唔計 R2-v8 <span>5 / 5 版</span><b>+26.0 bb/100</b>' in history
    assert '<details name="focus-opponent">' in history and '對 TAG 機械人' in history
    assert '<span class="pill off">歷史紀錄</span>' in history and '訓練緊</span>' not in history
    assert page.count('id="run-6"') == 1 and 'id="run-6"' in history
    assert page.count('id="run-9"') == 1 and 'id="run-9"' in legacy and '9人-' in legacy
    assert 'last-publish.json' in page and '上一次更新呢頁失敗' in page
    assert '舊紀錄' in legacy


def test_incumbent_is_score_time_same_history_only(monitor):
    rows = [row(1, promoted=True), row(2, would_promote=True), row(3, field_version=1)]
    groups = group(monitor, rows)
    assert monitor.focus_incumbent(groups[-1], groups) == "R1-v1"
    for field in (False, 0, "1", 2, 3, 10):
        groups = group(monitor, [*rows[:2], row(3, field_version=field, promoted=True)])
        assert monitor.focus_incumbent(groups[-1], groups) is None
    groups = monitor.collect_runs([("x.json", rows[:2]), ("y.json", rows[2:])])[6]
    assert monitor.focus_incumbent(groups[-1], groups) is None


def test_bench_and_actual_counts_prevent_mixed_averages(monitor):
    c = row(9)
    assert monitor.focus_comparable(row(8), c, "tag_")
    for change in ({"bench": "6p|2500|different"}, {"tag_hands": 1000}, {"score_protocol": "v2"},
                   {"settings": None}, {"settings": {"players": 9}}, {"tag_se": -1}, {"tag_mean": float("inf")}):
        assert not monitor.focus_comparable(row(8, **change), c, "tag_")
    replay = dict(replay_mean=0.0, replay_se=0.0, replay_hands=73, replay_set="same")
    assert monitor.focus_comparable(row(8, **replay), row(9, **replay), "replay_")
    assert not monitor.focus_comparable(row(8, **replay), row(9, **{**replay, "replay_set": "new"}), "replay_")
    assert monitor.focus_score(row(9, mix_mean=9.0, mix_se=1.0), "mix_")[2] is None
    assert not monitor.focus_comparable(row(8, tag_hands=17, mix_mean=3.0, mix_se=1.0),
                                        row(9, mix_mean=9.0, mix_se=1.0), "mix_")


def test_latest_interval_and_all_intervals_use_identical_domain(monitor):
    rows = group(monitor, [row(1, mean=-151.0, se=17.0), row(2, mean=57.0)])[0]["rows"]
    html = monitor.focus_chart(rows, rows[-1])
    all_view, last_view = html.split('<div class="focus-latest">', 1)
    assert all_view.count('<path class="err') == 4 and last_view.count('<path class="err') == 2
    assert '<polygon' not in html and '冇截短' in all_view and '只顯示最新版本' in last_view
    assert all_view.split('<path class="err')[0].split('<line class="grid"')[-1].split('</text>')[0] == (
        last_view.split('<path class="err')[0].split('<line class="grid"')[-1].split('</text>')[0])
    assert '2,500' in html and '-184.3 至 -117.7' in html
