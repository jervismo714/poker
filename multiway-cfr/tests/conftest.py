import pytest


@pytest.fixture(autouse=True)
def isolated_status_dir(tmp_path, monkeypatch):
    """Service status files must never land in the real ~/.cotrain/status of the computer running the tests."""
    monkeypatch.setenv("COTRAIN_STATUS_DIR", str(tmp_path / "service-status"))
