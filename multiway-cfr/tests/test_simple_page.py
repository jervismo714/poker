"""The short front page: scores against the goal, what is running now, and dated experiment notes."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from simple_page import read_experiments, simple_page, stamp  # noqa: E402

NOW = stamp("2026-12-30T12:00:00Z").timestamp()
NOTES = {"updated": "2026-12-30T10:00:00Z", "now": {"text": "A test <runs>.", "until": "2026-12-31T00:00:00Z"},
         "rows": [{"date": "2026-12-27", "title": "Self-play", "result": "+7.6", "verdict": "Short of goal"}]}


def cycle(*pairs):
    rows = [{"scored_utc": f"2026-12-29T{i:02d}:00:00Z", "candidate": {"bb100": c}, "frozen_r6a": {"bb100": f}}
            for i, (c, f) in enumerate(pairs)]
    return {"rows": rows, "last_attempt": {"status": "skipped", "reason": "trainer-not-running",
                                           "utc": "2026-12-30T06:00:00Z"}}


def test_scores_are_averaged_and_judged_against_the_goal():
    page = simple_page(cycle((10, 20), (16, 30)), NOTES, NOW)
    assert "+25" in page and "Above the goal" in page and "2 of 2 reached +15" in page
    assert "+13" in page and "below the goal" in page and "1 of 2 reached +15" in page
    assert "Training was paused" in page and "No new score since" in page
    assert "A test &lt;runs&gt;." in page and "Self-play" in page


def test_an_expired_note_is_dropped_and_missing_data_still_builds():
    assert "A test" not in simple_page(None, NOTES, NOW + 3 * 86400)
    assert "No score available yet" in simple_page(None, None, NOW)


def test_the_committed_notes_are_valid(tmp_path):
    assert read_experiments(Path(__file__).resolve().parents[2] / "dashboard/experiments.json")
    bad = tmp_path / "x.json"
    bad.write_text('{"rows": 1}')
    assert read_experiments(bad) is None
