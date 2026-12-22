import sys
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated_status_dir(tmp_path, monkeypatch):
    """Service status files must never land in the real ~/.cotrain/status of the computer running the tests."""
    monkeypatch.setenv("COTRAIN_STATUS_DIR", str(tmp_path / "service-status"))

# Production runs monitor.py as a script, so its siblings in scripts/ import directly; tests load it by path.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
