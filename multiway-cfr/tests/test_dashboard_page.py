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
    assert "訓練緊" in top and "TAG 底層" in top and "對 TAG 好玩家" in top and "入池率（VPIP）" in top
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
