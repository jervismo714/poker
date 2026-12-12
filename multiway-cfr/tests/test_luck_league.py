import pickle
import random
from dataclasses import replace

from multiway_cfr import abstraction, evaluate, exploit, hybrid
from multiway_cfr.bots import standard_bots
from multiway_cfr.game import CALL, DEFAULT_CONFIG, FOLD, Deal

SIX = replace(DEFAULT_CONFIG, players=6)


def caller(state, player):
    return CALL if CALL in state.legal_actions() else state.legal_actions()[0]


def test_luck_adjustment_is_off_by_default_and_keeps_the_table_zero_sum():
    deal = Deal.random(random.Random(3), 6)
    raw, same = evaluate.play_adjusted(deal, [caller] * 6, SIX, random.Random(1), 32)
    assert raw == same == evaluate.play(deal, [caller] * 6, SIX, random.Random(1), 32)
    again, adjusted = evaluate.play_adjusted(deal, [caller] * 6, SIX, random.Random(1), 32, luck_samples=100, luck_seed=5)
    assert again == raw and abs(sum(adjusted)) < 1e-6 and adjusted != raw  # everyone sees every card


def test_checked_down_hands_lose_nearly_all_their_luck():
    rng, raw_results, adjusted_results = random.Random(2), [], []
    for i in range(30):  # nobody bets, so the result is the preflop equity plus board luck, which goes
        raw, adjusted = evaluate.play_adjusted(Deal.random(rng, 6), [caller] * 6, SIX, None, 0, 400, i)
        raw_results.append(raw[0])
        adjusted_results.append(adjusted[0])
    assert evaluate.summarise(adjusted_results)[1] < 0.5 * evaluate.summarise(raw_results)[1]


def test_no_board_no_adjustment():
    folder = lambda state, player: FOLD if FOLD in state.legal_actions() else CALL  # noqa: E731
    deal = Deal.random(random.Random(4), 6)
    raw, adjusted = evaluate.play_adjusted(deal, [folder] * 6, SIX, None, 0, luck_samples=100)
    assert raw == adjusted


def test_identical_play_still_scores_exactly_zero_with_the_adjustment():
    station = standard_bots(random.Random(7))["station"]
    raw, adjusted = hybrid.gains_adjusted(station, station, SIX, deals=5, seed=1, luck_samples=50)
    assert raw == adjusted == [0.0] * 5


def test_the_adjustment_averages_zero():
    bots = standard_bots(random.Random(7))
    policies = [bots["station"], bots["tag"], bots["station"]]
    rng, diffs = random.Random(9), []
    for i in range(400):
        raw, adjusted = evaluate.play_adjusted(Deal.random(rng, 3), policies, DEFAULT_CONFIG, None, 0, 60, i)
        diffs.append((raw[0] - adjusted[0]) / 100)
    mean, se = evaluate.summarise(diffs)
    assert abs(mean) < 3 * se


def test_luck_on_reports_adjusted_scores_with_the_raw_beside_them(monkeypatch):
    monkeypatch.setattr(exploit, "LUCK", 0)
    assert exploit._summary([1.0, 3.0], [2.0, 2.0], "tag_", 2) == {"tag_mean": 200.0, "tag_se": 100.0, "tag_hands": 2}
    assert "luck" not in exploit.bench_key(9, 10)
    monkeypatch.setattr(exploit, "LUCK", 200)
    out = exploit._summary([1.0, 3.0], [2.0, 2.0], "", 2)
    assert out["mean"] == 200.0 and out["se"] == 0.0 and out["raw_mean"] == 200.0 and out["raw_se"] == 100.0
    assert exploit.bench_key(9, 10).endswith("|luck200") and "luck" not in exploit.bench_key(3, 10)


def _promoted(workdir, version):
    (workdir / "strategy.pkl").write_bytes(pickle.dumps({"strategy": {f"0:{version}:": [1.0, 0.0]},
                                                         "abstraction": abstraction.signature()}))
    exploit.promote(workdir, version)


def test_league_keeps_the_newest_promoted_bots(tmp_path):
    for version in (2, 5, 9, 11):
        _promoted(tmp_path, version)
        exploit.add_to_league(tmp_path, version, keep=3)
    assert exploit.league_versions(tmp_path) == [5, 9, 11]


def test_field_is_a_league_of_the_champion_and_past_bots_when_on(tmp_path, monkeypatch):
    for version in (3, 7):
        _promoted(tmp_path, version)
        exploit.add_to_league(tmp_path, version, keep=4)
    monkeypatch.setattr(exploit, "champion_policy", lambda *a: (lambda state, player: "champion"))
    policy, version = exploit.field_policy({}, DEFAULT_CONFIG, DEFAULT_CONFIG, None, tmp_path, seed=1)
    assert version == 7 and policy.__self__.__class__ is not exploit.League  # off: the latest promoted bot
    monkeypatch.setattr(exploit, "LEAGUE", 4)
    policy, version = exploit.field_policy({}, DEFAULT_CONFIG, DEFAULT_CONFIG, None, tmp_path, seed=1)
    league = policy.__self__
    assert version == 7 and isinstance(league, exploit.League) and len(league.members) == 3


def test_league_picks_one_member_per_seat_and_deal():
    members = [lambda s, p, k=k: k for k in "abc"]
    league = exploit.League(members, seed=2)

    class Spot:
        def __init__(self, deal):
            self.deal = deal

    rng = random.Random(1)
    deals = [Deal.random(rng, 3) for _ in range(60)]
    picks = [league.choose(Spot(d), 0) for d in deals]
    assert picks == [league.choose(Spot(d), 0) for d in deals] and set(picks) == {"a", "b", "c"}
