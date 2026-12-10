"""stats.json: what the trainer publishes and what the hosted page shows from it."""

import importlib.util
import json
import time
from datetime import datetime
from pathlib import Path

import pytest

from multiway_cfr.cotrain import github, stats, workflow

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "monitor.py"


@pytest.fixture
def monitor():
    spec = importlib.util.spec_from_file_location("monitor_stats_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def doc(age_minutes: float = 1.0) -> dict:
    now = time.time()
    return {
        "updated": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now - age_minutes * 60)),
        "pool": {"version": 3, "iterations": 5_000_000, "infosets": 2_100_000},
        "strength": {"version": 3, "tables": [{"table": "2 TAG", "mean": -40.0, "se": 10.0, "hands": 400}],
                     "history": [{"version": 2, "iterations": 3_000_000, "at": now - 7200, "mean": -80.0, "se": 12.0},
                                 {"version": 3, "iterations": 5_000_000, "at": now, "mean": -40.0, "se": 10.0}]},
        "host": {"cpu_percent": 91.0, "memory_used_gb": 12.3, "memory_total_gb": 24.0, "swap_used_gb": 0.0,
                 "uptime_seconds": 90_000, "cores": 4},
        "host_history": [{"at": now - 600 + i * 300, "cpu_percent": 90.0, "memory_used_gb": 12.0, "swap_used_gb": 0.0}
                         for i in range(3)],
    }


def test_overview_shows_strength_and_host(monitor):
    page = monitor.overview_tab(doc(), time.time())
    assert "Older composite index" in page and "91 %" in page and "12.3 GB" in page and "v3" in page
    assert "out of date" not in page


def test_shared_bot_tile_says_when_the_bot_last_changed(monitor):
    d = doc()
    d["pool"] = {**d.get("pool", {}), "version": 3, "iterations": 5_000_000, "created": "2026-12-09T13:00:00+00:00"}
    now = datetime.fromisoformat("2026-12-09T13:30:00+00:00").timestamp()
    assert "updated 14:00 Paris · 21:00 Singapore (30 min ago)" in monitor.overview_tab(d, now)


def test_overview_warns_when_publisher_went_quiet(monitor):
    assert "out of date" in monitor.overview_tab(doc(age_minutes=120), time.time())


def test_overview_without_stats_explains_how_to_start(monitor):
    assert "cotrain.py stats" in monitor.overview_tab(None, time.time())


def test_host_sample_is_sane_on_linux():
    sample = stats.host_sample(window=0.05)
    if sample is None:
        pytest.skip("no /proc here")
    assert 0 <= sample["cpu_percent"] <= 100 and sample["memory_used_gb"] > 0 and sample["uptime_seconds"] > 0


@pytest.fixture(autouse=True)
def no_slumbot(monkeypatch):
    monkeypatch.setattr(stats, "fetch_slumbot", lambda release, workdir: None)


def test_build_scores_only_new_versions(monkeypatch, tmp_path):
    scored = []
    monkeypatch.setattr(stats, "ensure_anchor", lambda release, work, path, version: {"version": 1, "source": "test"})
    monkeypatch.setattr(stats, "_pool", lambda release, work: {"version": 4, "iterations": 7, "infosets": 9})
    (tmp_path / "s.pkl").write_bytes(b"x")
    monkeypatch.setattr(stats, "_download_strategy", lambda release, work: tmp_path / "s.pkl")
    monkeypatch.setattr(stats, "measure_in_subprocess",
                        lambda path, hands, rivals: scored.append(hands) or [{"table": "2 TAG", "mean": 1.0, "se": 2.0, "hands": hands}])
    monkeypatch.setattr(stats, "host_sample", lambda: {"at": 1.0, "cpu_percent": 5.0, "memory_used_gb": 1.0,
                                                       "swap_used_gb": 0.0})
    first = stats.build(doc(), None, tmp_path, hands=10)
    assert scored == [10] and first["strength"]["version"] == 4 and len(first["strength"]["history"]) == 3
    again = stats.build(first, None, tmp_path, hands=10)
    assert scored == [10] and len(again["host_history"]) == len(first["host_history"]) + 1


def test_build_keeps_host_history_bounded(monkeypatch, tmp_path):
    monkeypatch.setattr(stats, "_pool", lambda release, work: {"version": 3, "iterations": 1, "infosets": 1})
    monkeypatch.setattr(stats, "host_sample", lambda: {"at": 1.0, "cpu_percent": 5.0, "memory_used_gb": 1.0,
                                                       "swap_used_gb": 0.0})
    old = doc()
    old["host_history"] = old["host_history"] * 200
    assert len(stats.build(old, None, tmp_path, hands=10)["host_history"]) == stats.HOST_KEEP


def test_static_page_includes_stats(monitor, monkeypatch, tmp_path):
    monkeypatch.setattr(github, "find_token", lambda: "x")
    monkeypatch.setattr(workflow, "ledger_snapshot", lambda release, workdir: [])
    monkeypatch.setattr(stats, "fetch", lambda release, workdir: doc())
    out = tmp_path / "index.html"
    monitor.render_static(out, None, tmp_path / "stats.json")
    assert "Older composite index" in out.read_text()
    assert json.loads((tmp_path / "stats.json").read_text())["pool"]["version"] == 3


VM_STAT = """Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                               1000.
Pages inactive:                           2000.
Pages speculative:                         500.
"""


def test_host_sample_on_macos_without_psutil(monkeypatch):
    answers = {"ps": "50.0\n150.0\n", "sysctl -n hw.memsize": str(16 * 2**30), "vm_stat": VM_STAT,
               "sysctl -n vm.swapusage": "total = 2048.00M  used = 1024.00M  free = 1024.00M",
               "sysctl -n kern.boottime": "{ sec = 1000, usec = 0 } Tue"}
    monkeypatch.setattr(stats, "_psutil_sample", lambda window: None)
    monkeypatch.setattr(stats.sys, "platform", "darwin")
    monkeypatch.setattr(stats.os, "cpu_count", lambda: 4)
    monkeypatch.setattr(stats, "_run", lambda *cmd: answers["ps" if cmd[0] == "ps" else " ".join(cmd)])
    sample = stats.host_sample()
    assert sample["cpu_percent"] == 50.0 and sample["swap_used_gb"] == 1.0 and sample["memory_total_gb"] == 16.0
    assert sample["memory_used_gb"] == pytest.approx(16 - 3500 * 16384 / 2**30, abs=0.01)


def test_strategy_not_scored_until_it_matches_the_latest_base(monkeypatch, tmp_path):
    class Release:
        def __init__(self, label):
            self.label = label

        def assets(self):
            return {"base-v0004.ckpt.xz": {"label": "new"}, stats.store.STRATEGY: {"label": self.label}}

    assert stats._download_strategy(Release("old"), tmp_path) is None


def test_loop_survives_missing_shared_data(monkeypatch, tmp_path):
    calls = []

    def publish(release, workdir, hands):
        calls.append(1)
        if len(calls) == 1:
            raise stats.CoTrainError("there is no shared checkpoint yet")
        raise KeyboardInterrupt

    monkeypatch.setattr(stats, "publish", publish)
    monkeypatch.setattr(stats.time, "sleep", lambda s: None)
    with pytest.raises(KeyboardInterrupt):
        stats.run(None, tmp_path, 10, every_minutes=1)
    assert len(calls) == 2


def test_history_survives_a_failed_upload(monkeypatch, tmp_path):
    class Release:
        def assets(self):
            return {}

        def upload(self, *args, **kwargs):
            raise stats.GitHubError("down")

    monkeypatch.setattr(stats, "build", lambda previous, release, work, hands: {"n": (previous or {}).get("n", 0) + 1})
    with pytest.raises(stats.GitHubError):
        stats.publish(Release(), tmp_path, 10)
    with pytest.raises(stats.GitHubError):
        stats.publish(Release(), tmp_path, 10)
    assert json.loads((tmp_path / "stats.json").read_text())["n"] == 2


@pytest.mark.parametrize("bad", [{"pool": {"version": 2}, "host": {"cpu_percent": 5}}, {"strength": None}])
def test_partial_stats_never_stop_the_page(monitor, monkeypatch, tmp_path, bad):
    monkeypatch.setattr(github, "find_token", lambda: "x")
    monkeypatch.setattr(workflow, "ledger_snapshot", lambda release, workdir: [])
    monkeypatch.setattr(stats, "fetch", lambda release, workdir: bad)
    out = tmp_path / "index.html"
    monitor.render_static(out, None, None)
    assert "Contributions by machine" in out.read_text()


def test_index_is_not_pinned_by_a_strong_result_against_tag():
    from multiway_cfr.cotrain import strength_index as si
    assert si.index(64.0) == pytest.approx(0.4 * si.vs_tag_points(64) + 30)  # no anchor yet: counts as break-even
    assert si.index(64.0, 0.0) < 100 and si.index(64.0, 20.0) > si.index(64.0, 0.0) > si.index(64.0, -20.0)
    assert si.index(1000.0, 1000.0) == 100 and si.index(-1000.0, -1000.0) == 0
    assert si.index(64.0, 0.0) == pytest.approx(si.index(64.0, None))


def test_slumbot_index_bounds():
    from multiway_cfr.cotrain import strength_index as si
    assert si.slumbot_points(-62) == pytest.approx(55.0) and si.slumbot_points(50) == 100 and si.slumbot_points(-300) == 0


def test_anchor_is_chosen_once_and_kept(monkeypatch, tmp_path):
    monkeypatch.setattr(stats, "_anchor_from_oldest_base", lambda release, work, target: None)
    (tmp_path / "now.pkl").write_bytes(b"v3")
    first = stats.ensure_anchor(None, tmp_path, tmp_path / "now.pkl", 3)
    (tmp_path / "now.pkl").write_bytes(b"v4")
    again = stats.ensure_anchor(None, tmp_path, tmp_path / "now.pkl", 4)
    assert first["version"] == again["version"] == 3 and (tmp_path / stats.ANCHOR_FILE).read_bytes() == b"v3"


def test_anchor_prefers_oldest_shared_version(monkeypatch, tmp_path):
    def build(release, work, target):
        target.write_bytes(b"v1")
        return {"version": 1, "source": "oldest shared version"}

    monkeypatch.setattr(stats, "_anchor_from_oldest_base", build)
    (tmp_path / "now.pkl").write_bytes(b"v3")
    assert stats.ensure_anchor(None, tmp_path, tmp_path / "now.pkl", 3)["version"] == 1


def test_opponents_skip_the_version_itself(tmp_path):
    (tmp_path / stats.PREVIOUS_FILE).write_bytes(b"x")
    anchor = {"version": 3}
    assert stats._opponents(tmp_path, anchor, 3, 2) == (("previous", "vs previous (v2)", tmp_path / stats.PREVIOUS_FILE),)
    labels = [r[1] for r in stats._opponents(tmp_path, {"version": 1}, 3, 2)]
    assert labels == ["vs anchor (v1)", "vs previous (v2)"]


def test_build_records_anchor_result_and_keeps_cached_slumbot(monkeypatch, tmp_path):
    monkeypatch.setattr(stats, "_pool", lambda release, work: {"version": 4, "iterations": 7, "infosets": 9})
    (tmp_path / "s.pkl").write_bytes(b"x")
    monkeypatch.setattr(stats, "_download_strategy", lambda release, work: tmp_path / "s.pkl")
    monkeypatch.setattr(stats, "ensure_anchor", lambda release, work, path, version: {"version": 1, "source": "test"})
    rows = [{"table": "2 TAG", "role": "rule", "mean": 60.0, "se": 5.0, "hands": 10},
            {"table": "vs anchor (v1)", "role": "anchor", "mean": 8.0, "se": 4.0, "hands": 10}]
    monkeypatch.setattr(stats, "measure_in_subprocess", lambda path, hands, rivals: rows)
    monkeypatch.setattr(stats, "host_sample", lambda: None)
    cached = {"at": 1.0, "bb100": -62.0, "se": 20.0, "hands": 500, "bot": "v2"}
    out = stats.build({**doc(), "slumbot": cached}, None, tmp_path, hands=10)
    assert out["slumbot"] == cached and out["strength"]["history"][-1]["anchor_mean"] == 8.0
    assert (tmp_path / stats.PREVIOUS_FILE).exists()


def test_slumbot_result_must_be_complete(tmp_path):
    assert stats.validate_slumbot({"at": 1, "bb100": "-62.5", "se": 20, "hands": 800})["bb100"] == -62.5
    assert stats.validate_slumbot({"at": 1, "bb100": 1}) is None and stats.validate_slumbot(None) is None


def test_overview_shows_slumbot_age_and_anchor_rows(monitor):
    d = doc()
    d["slumbot"] = {"at": time.time() - 3 * 3600, "bb100": -62.0, "se": 20.0, "hands": 1000, "bot": "holdem v2"}
    d["strength"]["tables"].append({"table": "vs anchor (v1)", "role": "anchor", "mean": 8.0, "se": 4.0, "hands": 400})
    d["strength"]["anchor"] = {"version": 1, "source": "oldest shared version"}
    page = monitor.overview_tab(d, time.time())
    assert "Against Slumbot" in page and "-62" in page and "3 h 00 min ago" in page and "vs anchor (v1)" in page
    assert "heads-up" in page


def test_second_strategy_is_not_loaded_without_free_memory(monkeypatch, tmp_path):
    big = tmp_path / "old.pkl"
    big.write_bytes(b"x" * 1024)
    monkeypatch.setattr(stats.machine, "available_ram_gb", lambda: 0.5)
    assert "low memory" in stats._low_memory(big)
    monkeypatch.setattr(stats.machine, "available_ram_gb", lambda: 16.0)
    assert stats._low_memory(big) is None


def test_history_records_which_anchor_it_used(monkeypatch, tmp_path):
    monkeypatch.setattr(stats, "_pool", lambda release, work: {"version": 4, "iterations": 7, "infosets": 9})
    (tmp_path / "s.pkl").write_bytes(b"x")
    monkeypatch.setattr(stats, "_download_strategy", lambda release, work: tmp_path / "s.pkl")
    monkeypatch.setattr(stats, "ensure_anchor", lambda release, work, path, version: {"version": 1, "source": "test"})
    monkeypatch.setattr(stats, "fetch_slumbot", lambda release, work: None)
    monkeypatch.setattr(stats, "host_sample", lambda: None)
    rows = [{"table": "2 TAG", "role": "rule", "mean": 1.0, "se": 2.0, "hands": 10},
            {"table": "vs anchor (v1)", "role": "anchor", "mean": 8.0, "se": 4.0, "hands": 10}]
    monkeypatch.setattr(stats, "measure_in_subprocess", lambda path, hands, rivals=(): rows)
    assert stats.build(doc(), None, tmp_path, 10)["strength"]["history"][-1]["anchor_version"] == 1


def test_skipped_anchor_is_explained_not_counted(monitor):
    d = doc()
    d["strength"]["tables"].append({"table": "vs anchor (v1)", "role": "anchor", "skipped": "low memory (1.0 GB free)"})
    d["strength"]["anchor"] = {"version": 1, "source": "test"}
    page = monitor.overview_tab(d, time.time())
    assert "anchor was not played" in page and "skipped: low memory" in page and "stays comparable" not in page


def test_index_ignores_anchor_results_from_another_anchor(monitor):
    row = {"mean": 0.0, "se": 1.0, "anchor_mean": 40.0, "anchor_se": 1.0, "anchor_version": 1}
    assert monitor.score_range(row, 1)[0] > monitor.score_range(row, 2)[0]


def test_old_slumbot_result_is_marked_and_future_clock_has_no_negative_age(monitor):
    d = doc()
    d["slumbot"] = {"at": time.time() - 9 * 86400, "bb100": -62.0, "se": 20.0, "hands": 1000, "bot": "b"}
    assert "OLD" in monitor.overview_tab(d, time.time())
    d["slumbot"]["at"] = time.time() + 7200
    page = monitor.overview_tab(d, time.time())
    assert "-" not in monitor.ago(-150) and "OLD" not in page
