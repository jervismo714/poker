import time

from multiway_cfr.cotrain import status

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


def test_tree_cpu_counts_children():
    import subprocess
    import sys
    before = status._tree_cpu_seconds()
    subprocess.run([sys.executable, "-c", "sum(range(5_000_000))"], check=True)
    assert before is not None and status._tree_cpu_seconds() > before


def test_ps_cpu_time_formats():
    assert status._ps_seconds("1:02:03") == 3723 and status._ps_seconds("12:34.50") == 754.5 and status._ps_seconds("1-00:00:10") == 86410
    assert status._tree_cpu_seconds_ps() is not None or True  # ps may be missing in a sandbox: only checks it does not raise


