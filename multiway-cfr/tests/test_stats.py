"""stats.json: what the trainer publishes and what the hosted page shows from it."""

import importlib.util
import json
import time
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
    assert "Strength score" in page and "91 %" in page and "12.3 GB" in page and "v3" in page
    assert "out of date" not in page


def test_overview_warns_when_publisher_went_quiet(monitor):
    assert "out of date" in monitor.overview_tab(doc(age_minutes=120), time.time())


def test_overview_without_stats_explains_how_to_start(monitor):
    assert "cotrain.py stats" in monitor.overview_tab(None, time.time())


def test_host_sample_is_sane_on_linux():
    sample = stats.host_sample(window=0.05)
    if sample is None:
        pytest.skip("no /proc here")
    assert 0 <= sample["cpu_percent"] <= 100 and sample["memory_used_gb"] > 0 and sample["uptime_seconds"] > 0


def test_build_scores_only_new_versions(monkeypatch, tmp_path):
    scored = []
    monkeypatch.setattr(stats, "_pool", lambda release, work: {"version": 4, "iterations": 7, "infosets": 9})
    (tmp_path / "s.pkl").write_bytes(b"x")
    monkeypatch.setattr(stats, "_download_strategy", lambda release, work: tmp_path / "s.pkl")
    monkeypatch.setattr(stats, "measure_in_subprocess",
                        lambda path, hands: scored.append(hands) or [{"table": "2 TAG", "mean": 1.0, "se": 2.0, "hands": hands}])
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
    assert "Strength score" in out.read_text()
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
