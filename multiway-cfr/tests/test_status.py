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


def test_started_at_only_moves_with_the_phase(tmp_path):
    status.set_phase(tmp_path, "trainer", "training", version=3)
    first = status.read_all(tmp_path)[0]
    status.set_phase(tmp_path, "trainer", "training", version=3, workers=1)
    assert status.read_all(tmp_path)[0]["started_at"] == first["started_at"]
    time.sleep(0.01)
    status.set_phase(tmp_path, "trainer", "merging")
    assert status.read_all(tmp_path)[0]["started_at"] > first["started_at"]


def test_unreadable_status_files_are_skipped(tmp_path):
    (tmp_path / "status").mkdir()
    (tmp_path / "status" / "bad.json").write_text("{nope")
    (tmp_path / "status" / "other.json").write_text('{"x": 1}')
    assert status.read_all(tmp_path) == []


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
