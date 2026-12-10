import importlib.util
import time
from pathlib import Path

from multiway_cfr.cotrain import status, stats

MONITOR = Path(__file__).resolve().parent.parent / "scripts" / "monitor.py"


def load_monitor():
    spec = importlib.util.spec_from_file_location("monitor_status_test", MONITOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_started_at_only_moves_with_the_phase():
    status.set_phase("trainer", "training", version=3)
    first = status.read_all()[0]
    status.set_phase("trainer", "training", version=3, workers=1)
    assert status.read_all()[0]["started_at"] == first["started_at"]
    time.sleep(0.01)
    status.set_phase("trainer", "merging")
    assert status.read_all()[0]["started_at"] > first["started_at"]


def test_unreadable_status_files_are_skipped(tmp_path, monkeypatch):
    monkeypatch.setenv("COTRAIN_STATUS_DIR", str(tmp_path))
    (tmp_path / "bad.json").write_text("{nope")
    (tmp_path / "other.json").write_text('{"x": 1}')
    assert status.read_all() == []


def test_panel_shows_phase_and_flags_a_silent_service():
    monitor = load_monitor()
    now = time.time()
    doc = {"now_running": [
        {"service": "rulesets", "phase": "rules bot: slow best-attacker", "detail": {"bot": 7}, "started_at": now - 7200, "updated_at": now - 30},
        {"service": "champion", "phase": "scoring challenger v8", "detail": {"challenger": 8, "champion": 5}, "started_at": now - 4000, "updated_at": now - 3600}]}
    html = monitor.now_running(doc, now)
    assert "slow best-attacker" in html and "bot v7" in html and "challenger v8 vs champion v5" in html
    assert html.count("no sign of life") == 1
    assert monitor.now_running({}, now) == ""


def test_silence_is_measured_up_to_the_stats_snapshot():
    from datetime import datetime, timezone
    monitor = load_monitor()
    now = time.time()
    written = now - 3600  # stats.json an hour old: the publisher was busy, the service was fine when it was written
    doc = {"updated": datetime.fromtimestamp(written, timezone.utc).isoformat(timespec="seconds"),
           "now_running": [{"service": "trainer", "phase": "training", "started_at": written - 600, "updated_at": written - 30}]}
    assert "no sign of life" not in monitor.now_running(doc, now)


def test_cpu_column_and_warm_start_wording():
    monitor = load_monitor()
    now = time.time()
    row = {"service": "trainer", "phase": "Training", "detail": {"warm_start": False}, "started_at": now - 60, "updated_at": now - 5,
           "cpu_percent": 170, "cores": 2}
    html = monitor.now_running({"now_running": [row]}, now)
    assert "~85% of the machine" in html and "1.7 of 2 cores" in html and "not warm-started" in html
    assert "measuring" in monitor.now_running({"now_running": [{**row, "cpu_percent": None}]}, now)
    assert "warm-started from the rules + EV model" in monitor.now_running({"now_running": [{**row, "detail": {"warm_start": True}}]}, now)


def test_tree_cpu_counts_children():
    import subprocess
    import sys
    before = status._tree_cpu_seconds()
    subprocess.run([sys.executable, "-c", "sum(range(5_000_000))"], check=True)
    assert before is not None and status._tree_cpu_seconds() > before


def test_ps_cpu_time_formats_and_unavailable_wording():
    assert status._ps_seconds("1:02:03") == 3723 and status._ps_seconds("12:34.50") == 754.5 and status._ps_seconds("1-00:00:10") == 86410
    monitor = load_monitor()
    now = time.time()
    row = {"service": "trainer", "phase": "x", "detail": {}, "started_at": now, "updated_at": now, "cores": 8, "cpu_unavailable": True}
    assert "not measured" in monitor.now_running({"now_running": [row]}, now)
    assert status._tree_cpu_seconds_ps() is not None or True  # ps may be missing in a sandbox: only checks it does not raise


def test_overview_leads_with_plain_verdict_and_hides_the_rest():
    monitor = load_monitor()
    now = time.time()
    assert monitor.verdict({"mean": -33, "se": 12})[1] == "bad" and "Losing 33" in monitor.verdict({"mean": -33, "se": 12})[0]
    assert monitor.verdict({"mean": 20, "se": 5})[1] == "good" and monitor.verdict({"mean": 3, "se": 12})[1] == ""
    doc = {"updated": "2026-12-10T00:00:00+00:00", "pool": {"version": 7, "iterations": 7_000_000, "infosets": 2_000_000},
           "strength": {}, "host": None, "host_history": [], "now_running": []}
    compare = {"version": 7, "head_to_head": {"edge": {"mean": -33, "se": 12}, "hands": 6000}, "edge_history": []}
    page = monitor.overview_tab(doc, now, compare)
    order = [page.index(x) for x in ("How strong is the bot", "Losing 33 big blinds", "What is running now", "Behind the scenes")]
    assert order == sorted(order) and '<details class="more">' in page and "<details class=\"more\" open" not in page
