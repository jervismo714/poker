from dataclasses import replace

from multiway_cfr import review_chart
from multiway_cfr.game import DEFAULT_CONFIG


def test_spots_reach_their_seat_and_cover_first_in_and_one_open():
    cfg = replace(DEFAULT_CONFIG, players=6)
    found = list(review_chart.spots(6))
    assert len(found) == 5 + 2 * (5 + 4 + 3 + 2 + 1)
    for key, history, seat in found:
        state = review_chart.spot_state(cfg, history, seat, (48, 44))
        assert state.to_move == seat and state.street == 0
    assert ("open|0|s|2", "fffsf", 2) in found
    assert len(review_chart.hands()) == 169 and review_chart.hands()["AKs"] == (48, 44)


def test_chart_uses_learned_rows_and_marks_the_rest_as_base(monkeypatch):
    monkeypatch.setattr(review_chart, "SAMPLES", 2)
    cfg = replace(DEFAULT_CONFIG, players=6)
    state = review_chart.spot_state(cfg, "fff", 0, (48, 44))  # AKs first in on the button
    learned = {state.infoset(0): [0.0, 0.0, 0.25, 0.75]}
    chart = review_chart.chart(learned, {}, replace(DEFAULT_CONFIG, players=3), cfg)
    spot = chart["first|0"]
    assert spot["names"] == ["fold", "call 1bb", "raise to 3bb", "raise to 4.75bb"]
    assert spot["hands"]["AKs"] == {"p": [0.0, 0.0, 0.25, 0.75], "src": "learned"}
    assert spot["hands"]["72o"]["src"] == "base" and abs(sum(spot["hands"]["72o"]["p"]) - 1) < 1e-9


def test_newest_label_comes_from_the_history(tmp_path):
    import json
    history = tmp_path / "exploit6-history.json"
    history.write_text(json.dumps([{"settings": {"players": 6}, "at": 1.0}, {"settings": {"players": 6}, "at": 2.0}]))
    assert review_chart.newest_label(history).== "6人-R1-v2"
    history.write_text("[]")
    assert review_chart.newest_label(history) == ""
