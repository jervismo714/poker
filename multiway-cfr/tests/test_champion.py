"""Champion selection: promote only a version that wins head-to-head without a clearly worse field EV."""

from multiway_cfr.cotrain import champion


def rows(*means):
    return [{"table": f"t{i}", "role": "field", "mean": m, "se": 3.0} for i, m in enumerate(means)]


def test_field_ev_is_mean_with_combined_error():
    ev, se = champion.field_ev(rows(10.0, 20.0, 30.0, 40.0) + [{"role": "champion", "mean": 99.0, "se": 1.0}])
    assert ev == 25.0
    assert abs(se - 1.5) < 1e-9  # equal weights: 3 / sqrt(4)


def test_first_version_becomes_champion():
    assert champion.should_promote(None, -5.0, 3.0, None)[0]


def test_promotion_needs_head_to_head_win():
    champ = {"field_ev": 10.0, "field_se": 3.0}
    assert not champion.should_promote(champ, 50.0, 3.0, None)[0]
    assert not champion.should_promote(champ, 50.0, 3.0, {"mean": -1.0, "se": 5.0})[0]
    assert champion.should_promote(champ, 12.0, 3.0, {"mean": 40.0, "se": 15.0})[0]


def test_head_to_head_win_with_clearly_worse_field_is_refused():
    champ = {"field_ev": 40.0, "field_se": 3.0}
    ok, why = champion.should_promote(champ, 20.0, 3.0, {"mean": 40.0, "se": 15.0})
    assert not ok and "trails" in why
    assert champion.should_promote(champ, 37.0, 3.0, {"mean": 40.0, "se": 15.0})[0]  # within one standard error


def test_noisy_head_to_head_lead_is_not_a_win():
    champ = {"field_ev": 10.0, "field_se": 3.0}
    ok, why = champion.should_promote(champ, 12.0, 3.0, {"mean": 20.0, "se": 15.0})
    assert not ok and "clear win" in why


def test_field_ev_weights_by_precision():
    ev, _ = champion.field_ev([{"role": "field", "mean": 0.0, "se": 1.0}, {"role": "field", "mean": 400.0, "se": 50.0}])
    assert ev < 1.0  # the noisy station table barely moves it


def test_different_hands_blocks_promotion():
    champ = {"field_ev": 10.0, "field_se": 3.0, "hands": 1000}
    assert not champion.should_promote(champ, 50.0, 3.0, {"mean": 90.0, "se": 15.0}, hands=2000)[0]


def test_composite_blends_parts_and_skips_missing_ones():
    base = [{"role": "field", "mean": 20.0, "se": 3.0}]
    assert champion.composite_ev(base) == champion.field_ev(base)
    full = base + [{"role": "offtree", "mean": 40.0, "se": 4.0}, {"role": "attacker", "mean": -60.0, "se": 4.0}]
    ev, se = champion.composite_ev(full)
    assert abs(ev - (0.5 * 20 + 0.25 * 40 - 0.25 * 60)) < 1e-9
    assert se < 3.0
    skipped = base + [{"role": "attacker", "skipped": "low memory"}]
    assert abs(champion.composite_ev(skipped)[0] - 20.0) < 1e-9


def test_gate_uses_composite_when_champion_has_one():
    champ = {"field_ev": 10.0, "field_se": 3.0, "composite_ev": 40.0, "composite_se": 3.0}
    ok, why = champion.should_promote(champ, 10.0, 3.0, {"mean": 40.0, "se": 15.0})
    assert not ok and "composite" in why
    assert champion.should_promote(champ, 39.0, 3.0, {"mean": 40.0, "se": 15.0})[0]


def test_legacy_champion_is_compared_on_field_ev_with_the_candidates_field():
    legacy = {"field_ev": 30.0, "field_se": 3.0}
    head = {"mean": 60.0, "se": 15.0}
    assert champion.should_promote(legacy, 8.8, 3.0, head, field=(40.0, 3.0))[0]  # composite is lower by design
    ok, why = champion.should_promote(legacy, 8.8, 3.0, head, field=(10.0, 3.0))
    assert not ok and "field" in why
