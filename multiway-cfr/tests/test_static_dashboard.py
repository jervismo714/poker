"""The hosted dashboard page is built from the GitHub ledger alone."""

import importlib.util
import json
from pathlib import Path

import pytest

from multiway_cfr.cotrain import ledger, workflow
from multiway_cfr.cotrain import github

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "monitor.py"


@pytest.fixture
def monitor():
    spec = importlib.util.spec_from_file_location("monitor_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fake_entries():
    return [ledger.entry("batch1.pkl", "c1a2b3c4", 3, 1000,
                         {"finished_at": "2026-12-08T10:00:00+00:00", "train_seconds": 3600})]


def test_static_page_lists_machines(monitor, monkeypatch, tmp_path):
    monkeypatch.setattr(github, "find_token", lambda: "x")
    monkeypatch.setattr(workflow, "ledger_snapshot", lambda release, workdir: fake_entries())
    out = tmp_path / "site" / "index.html"
    monitor.render_static(out, tmp_path / "ledger.json")
    page = out.read_text()
    assert "c1a2b3c4" in page and "Paris" in page and "Singapore" in page and "UTC" not in page and "location.reload" not in page
    assert json.loads((tmp_path / "ledger.json").read_text())[0]["who"] == "c1a2b3c4"
    assert 'id="stale" hidden' in page and "last-publish.json" in page


def test_static_page_not_written_when_github_unreachable(monitor, monkeypatch, tmp_path):
    monkeypatch.setattr(github, "find_token", lambda: "x")

    def fail(release, workdir):
        raise SystemExit("offline")

    monkeypatch.setattr(workflow, "ledger_snapshot", fail)
    with pytest.raises(SystemExit):
        monitor.render_static(tmp_path / "index.html")
    assert not (tmp_path / "index.html").exists()


def test_static_page_before_cotraining_started(monitor, monkeypatch, tmp_path):
    monkeypatch.setattr(github, "find_token", lambda: "x")

    def not_started(release, workdir):
        raise github.GitHubError("co-training has not been started yet: run `python cotrain.py init`")

    monkeypatch.setattr(workflow, "ledger_snapshot", not_started)
    monitor.render_static(tmp_path / "index.html")
    assert "No contributions yet" in (tmp_path / "index.html").read_text()


def test_both_shows_paris_and_singapore(monitor):
    from datetime import datetime, timezone
    winter = datetime(2026, 12, 9, 11, 15, tzinfo=timezone.utc)
    assert monitor.both(winter) == "12:15 Paris · 19:15 Singapore"
    assert monitor.both(datetime(2026, 12, 9, 20, 0, tzinfo=timezone.utc), date=True) == "Dec 09 21:00 Paris · Dec 10 04:00 Singapore"
    assert monitor.both(winter.timestamp()) == "12:15 Paris · 19:15 Singapore"


def test_warm_start_section_draws_both_streams(monitor):
    curve = {"streams": {
        "warm": [{"iterations": 1000, "botMinusRules": -3.0, "se": 10.0}, {"iterations": 5000, "botMinusRules": 4.0, "se": 9.0}],
        "cold": [{"iterations": 1000, "botMinusRules": -80.0, "se": 12.0}, {"iterations": 5000, "botMinusRules": -50.0, "se": 11.0}]}}
    page = monitor.warm_start_section(curve)
    assert page.count("<polyline") == 2 and "Warm start" in page and "Cold start" in page and "5,000 iterations" in page


def test_warm_start_section_without_data(monitor):
    assert "No warm-start run" in monitor.warm_start_section(None)
    assert "No warm-start run" in monitor.warm_start_section({"streams": {"warm": []}})


def nine_scores():
    return [{"series": "exploit9", "version": v, "iterations": v * 1000, "at": 1.8e9 + v * 3600, "mean": m,
             "se": 3.0, "hands": 2500, "spots_overridden": v * 10} for v, m in ((0, 11.8), (1, 13.6), (8, 20.7))]


def test_nine_max_card_shows_latest_score_and_history(monitor):
    page = monitor.nine_max_card(nine_scores(), 1.8e9 + 8 * 3600 + 60)
    assert "At a 9-player table" in page and "21 big blinds per 100 hands better" in page
    assert "+20.7 ± 5.9 bb/100" in page and "v8" in page and "scored +12" in page
    assert page.count('class="end"') == 3 and "<polyline" in page and "⚠" not in page


def test_nine_max_card_warns_when_stale_and_hides_without_scores(monitor):
    assert "⚠ The last 9-player score" in monitor.nine_max_card(nine_scores(), 1.8e9 + 8 * 3600 + 5 * 3600)
    assert monitor.nine_max_card([], 1.8e9) == "" and monitor.nine_max_card(None, 1.8e9) == ""
    assert monitor.nine_max_card([{"version": 0, "mean": "bad", "se": 1, "at": 1.8e9}], 1.8e9) == ""
    assert "Level with" in monitor.nine_max_card([{**nine_scores()[0], "mean": 2.0}], 1.8e9)


def test_static_page_reads_the_nine_seat_history_from_the_release(monitor, monkeypatch, tmp_path):
    from multiway_cfr import exploit

    monkeypatch.setattr(github, "find_token", lambda: "x")
    monkeypatch.setattr(workflow, "ledger_snapshot", lambda release, workdir: fake_entries())
    asked = []

    def history(release, workdir, players=3, name=None):
        asked.append(players)
        return nine_scores() if players == 9 else []

    monkeypatch.setattr(exploit, "fetch_history", history)
    out = tmp_path / "index.html"
    monitor.render_static(out)
    assert 9 in asked and "At a 9-player table" in out.read_text()
