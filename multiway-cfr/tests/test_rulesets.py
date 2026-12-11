"""The advisor's rules + EV model as a bot, the comparison harness and the Rulesets tab."""

import importlib.util
import json
import random
import shutil
from pathlib import Path

import pytest

from multiway_cfr import compare
from multiway_cfr.cotrain import rulesets
from multiway_cfr.game import ALL_IN, CALL, DEFAULT_CONFIG, FOLD, Deal, State
from multiway_cfr.rules_bot import RulesBot, advisor_spot, resolve

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "monitor.py"


def state_after(seed: int, actions: str) -> State:
    state = State(Deal.random(random.Random(seed), 3), DEFAULT_CONFIG)
    for action in actions:
        state = state.apply(action)
    return state


def first_raise(state: State) -> str:
    return next(a for a in state.legal_actions() if a not in (FOLD, CALL, ALL_IN))


# -- engine state -> advisor input ---------------------------------------------------------------------------------
def test_unopened_preflop_spot():
    kind, inp = advisor_spot(state_after(1, ""), 0)
    assert kind == "pre"
    assert (inp["facing"], inp["posIndex"], inp["bb"], inp["stack"], inp["posted"]) == ("none", 0, 100, 10_000, 0)


def test_limp_and_raise_spots_count_limpers_and_callers():
    limped = state_after(1, "c")  # the button limps; the small blind acts
    assert advisor_spot(limped, 1)[1]["facing"] == "limp" and advisor_spot(limped, 1)[1]["limpers"] == 1
    opened = state_after(1, "")
    raised = opened.apply(first_raise(opened))
    inp = advisor_spot(raised, 1)[1]
    assert (inp["facing"], inp["raiseTo"], inp["callers"], inp["posted"]) == ("raise", raised.top, 0, 50)
    called = raised.apply(CALL)  # the small blind calls; the big blind now faces a raise with one caller
    assert advisor_spot(called, 2)[1]["callers"] == 1
    reraised = raised.apply(first_raise(raised))
    assert advisor_spot(reraised, 2)[1]["facing"] in ("raise", "threebet")


def test_postflop_spot_has_pot_to_call_and_whether_preflop_was_raised():
    limped = state_after(2, "ccc")
    kind, inp = advisor_spot(limped, limped.to_move)
    assert kind == "post" and inp["preflopRaised"] is False and inp["toCall"] == 0
    assert len(inp["board"]) == 3 and inp["opponents"] == 2 and inp["pot"] == 300 and inp["stack"] == 9_900
    opened = state_after(2, "")
    raised = opened.apply(first_raise(opened))
    flop = raised.apply(CALL).apply(CALL)
    assert advisor_spot(flop, flop.to_move)[1]["preflopRaised"] is True


# -- advisor headline -> engine action -----------------------------------------------------------------------------
def test_resolve_basic_actions():
    state = state_after(1, "")
    assert resolve(state, {"action": "FOLD"}) == FOLD
    assert resolve(state, {"action": "CALL"}) == CALL
    assert resolve(state, {"action": "ALL-IN"}) == ALL_IN or ALL_IN not in state.legal_actions()
    checking = state_after(1, "cc")  # the big blind may check: a fold headline there is just a check
    assert resolve(checking, {"action": "FOLD"}) == CALL


def test_resolve_raise_picks_nearest_size():
    state = state_after(1, "")
    targets = dict(state.raise_targets())
    small, big = min(targets.items(), key=lambda t: t[1]), max((t for t in targets.items() if t[0] != ALL_IN), key=lambda t: t[1])
    assert resolve(state, {"action": "RAISE", "amount": small[1] + 1}) == small[0]
    assert resolve(state, {"action": "RAISE", "amount": big[1] * 0.99}) == big[0]


def test_resolve_bet_uses_fraction_of_pot():
    flop = state_after(2, "ccc")
    pick = resolve(flop, {"action": "BET", "betFrac": 1.0})
    targets = dict(flop.raise_targets())
    assert abs(targets[pick] - flop.pot) <= abs(targets[next(a for a in targets if a != pick)] - flop.pot) or len(targets) == 1


# -- the worker --------------------------------------------------------------------------------------------------
@needs_node
def test_rules_bot_plays_legal_hands_and_is_stateless():
    bot = RulesBot(iterations=300)
    try:
        rng = random.Random(4)
        for _ in range(8):
            state = State(Deal.random(rng, 3), DEFAULT_CONFIG)
            while not state.is_terminal():
                action = bot.choose(state, state.to_move)
                assert action in state.legal_actions()
                twin = RulesBot(iterations=300, cache=False)
                try:
                    assert twin.choose(state, state.to_move) == action  # same spot, fresh bot: same answer
                finally:
                    twin.close()
                state = state.apply(action)
        assert bot.decisions > 0 and bot.ms_per_decision() > 0
    finally:
        bot.close()


@needs_node
def test_cache_answers_repeated_spots_without_the_worker():
    bot = RulesBot(iterations=300)
    try:
        state = state_after(3, "")
        first = bot.headline(state, 0)
        before = bot.worker_ms
        assert bot.headline(state, 0) == first and bot.hits == 1 and bot.worker_ms == before
    finally:
        bot.close()


# -- statistics --------------------------------------------------------------------------------------------------
def test_pooled_weights_by_deals():
    mean, se = compare.pooled([(10.0, 4.0, 100), (20.0, 4.0, 300)])
    assert mean == pytest.approx(17.5) and se == pytest.approx((4 * 4 * 100 ** 2 + 4 * 4 * 300 ** 2) ** 0.5 / 400)


def chunk(a: float, b: float, hands: int = 100) -> dict:
    d = compare.Disagreement()
    d.observe(state_after(1, ""), "c", {"c": 0.7, "f": 0.3}, "f")
    d.observe(state_after(1, ""), "f", None, "f")
    return {"hands": hands, "seed": 1, "trained_subject": {"mean": a, "se": 10.0}, "rules_subject": {"mean": b, "se": 10.0},
            "disagreement": d.to_json(), "trained_seconds": 0.5, "trained_decisions": 1000, "rules_decisions": 400,
            "rules_hits": 100, "rules_worker_ms": 3000.0}


def test_edge_favours_the_trained_bot_when_it_wins_both_ways():
    result = compare.edge([chunk(20.0, -10.0), chunk(30.0, -20.0)])
    assert result["edge"]["mean"] == pytest.approx(30.0)  # subject +25 against two fillers is +37.5 per seat; rules subject -15 is +22.5
    assert result["hands"] == 200 and result["edge"]["se"] > 0


def test_disagreement_counts_and_merges():
    d = compare.Disagreement()
    state = state_after(1, "")
    d.observe(state, "c", {"c": 0.7, "f": 0.3}, "f")
    d.observe(state, "f", None, "f")
    doc = d.to_json()
    assert (doc["spots"], doc["exact"], doc["same_category"], doc["unseen"]) == (2, 1, 1, 1)
    assert doc["mixed_agreement"] == pytest.approx(0.3 + 1.0)
    merged = compare.Disagreement.merge([doc, doc])
    assert merged["spots"] == 4 and merged["confusion"]["fold|call"] == 2 and merged["by_street"]["preflop"][0] == 4


# -- document and tab ---------------------------------------------------------------------------------------------
def rows(shift: float) -> list[dict]:
    out = [{"table": t, "role": "field", "mean": m + shift, "se": 20.0, "hands": 2000}
           for t, m in (("2 TAG", 50.0), ("TAG + maniac", 80.0), ("2 stations", 200.0), ("2 maniacs", 150.0))]
    out.append({"table": "2 off-tree sizers", "role": "offtree", "mean": 30.0 + shift, "se": 25.0, "hands": 2000})
    out.append({"table": "vs best attacker", "role": "attacker", "mean": -20.0 + shift, "se": 8.0, "hands": 2000, "attack_iterations": 30000})
    return out


def doc() -> dict:
    return rulesets.build_doc({"version": 7, "iterations": 7_000_000}, rows(10.0),
                              {"rows": rows(-5.0), "timing": {"benchmark_iterations": 1500, "benchmark_ms": 9.0, "page_iterations": 8000, "page_ms": 26.0}},
                              [chunk(20.0, -10.0), chunk(30.0, -20.0)],
                              {"hands": 2000, "attack_iterations": 30000, "rules_code": "abc"})


def test_document_holds_composites_edge_disagreement_and_timings():
    d = doc()
    assert d["trained"]["composite_ev"] > d["rules"]["composite_ev"]
    assert d["head_to_head"]["hands"] == 200 and d["disagreement"]["spots"] == 4
    assert d["trained"]["ms_per_decision"] == pytest.approx(0.5) and d["rules"]["ms_per_decision"] == pytest.approx(10.0)
    json.dumps(d)


@pytest.fixture
def monitor():
    spec = importlib.util.spec_from_file_location("monitor_rulesets", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_tab_renders_both_bots_and_the_empty_state(monitor):
    page = monitor.rulesets_tab(doc(), 1.8e9)
    for text in ("Trained bot", "Rules + EV", "Head-to-head", "Where they disagree", "Time per decision", "2 off-tree sizers", "<svg"):
        assert text in page
    assert "No comparison published yet" in monitor.rulesets_tab(None, 0)
    partial = doc() | {"head_to_head": None, "disagreement": None}
    assert "Head-to-head" not in monitor.rulesets_tab(partial, 1.8e9)


def test_champion_rows_are_reused_only_for_the_same_settings(tmp_path):
    (tmp_path / "champion").mkdir()
    entry = {"version": 7, "rows": rows(0.0)}
    (tmp_path / "champion" / "history.jsonl").write_text(json.dumps(entry) + "\n")
    assert rulesets._champion_rows(tmp_path, 7, 2000, 30000)
    assert rulesets._champion_rows(tmp_path, 7, 1000, 30000) is None
    assert rulesets._champion_rows(tmp_path, 7, 2000, 5000) is None
    assert rulesets._champion_rows(tmp_path, 8, 2000, 30000) is None


def test_snapshot_is_a_private_copy_that_survives_a_promotion(tmp_path):
    held = tmp_path / "champion"
    held.mkdir()
    (held / "champion.pkl").write_bytes(b"v3")
    (held / "champion.json").write_text(json.dumps({"version": 3, "iterations": 10}))  # written after the file, as the runner does
    out = tmp_path / "rulesets"
    out.mkdir()
    path, info = rulesets._snapshot_champion(tmp_path, out)
    assert info == {"version": 3, "iterations": 10} and path.read_bytes() == b"v3"
    (held / "champion.pkl").write_bytes(b"v4")  # the champion runner promotes in place
    (held / "champion.json").write_text(json.dumps({"version": 4, "iterations": 20}))
    assert path.read_bytes() == b"v3"


def test_snapshot_retries_when_the_version_moves_during_the_copy(tmp_path, monkeypatch):
    held = tmp_path / "champion"
    held.mkdir()
    (held / "champion.pkl").write_bytes(b"v3")
    info = held / "champion.json"
    info.write_text(json.dumps({"version": 3, "iterations": 10}))
    out = tmp_path / "rulesets"
    out.mkdir()
    real, calls = rulesets.shutil.copyfile, []

    def promoting_copy(src, dst):
        real(src, dst)
        if not calls:  # the promotion lands right after the first copy
            (held / "champion.pkl").write_bytes(b"v4")
            info.write_text(json.dumps({"version": 4, "iterations": 20}))
        calls.append(1)

    monkeypatch.setattr(rulesets.shutil, "copyfile", promoting_copy)
    path, found = rulesets._snapshot_champion(tmp_path, out)
    assert found["version"] == 4 and path.read_bytes() == b"v4" and len(calls) == 2


def test_rules_bot_maps_engine_seats_to_advisor_positions_at_nine_seats():
    from dataclasses import replace
    state = State(Deal.random(random.Random(1), 9), replace(DEFAULT_CONFIG, players=9))
    assert advisor_spot(state, 3)[1]["posIndex"] == 0  # UTG acts first
    for _ in range(6):
        state = state.apply("f")
    kind, inp = advisor_spot(state, 0)
    assert (kind, inp["players"], inp["posIndex"], inp["facing"]) == ("pre", 9, 6, "none")  # BTN, folded to


def test_snapshot_waits_while_a_promotion_is_half_done(tmp_path, monkeypatch):
    import os
    held = tmp_path / "champion"
    held.mkdir()
    pkl, info = held / "champion.pkl", held / "champion.json"
    info.write_text(json.dumps({"version": 3, "iterations": 10}))
    pkl.write_bytes(b"v4")  # the new file landed, the version file still says 3
    os.utime(info, ns=(1, 1))
    out = tmp_path / "rulesets"
    out.mkdir()

    def finish(_seconds):
        info.write_text(json.dumps({"version": 4, "iterations": 20}))

    monkeypatch.setattr(rulesets.time, "sleep", finish)
    path, found = rulesets._snapshot_champion(tmp_path, out)
    assert found["version"] == 4 and path.read_bytes() == b"v4"


def test_composites_leave_the_attacker_out_until_the_rules_bot_has_one():
    base = [r for r in rows(-5.0) if r["role"] != "attacker"]
    d = rulesets.build_doc({"version": 7, "iterations": 1}, rows(10.0), {"rows": base, "timing": {}}, [], {"hands": 2000})
    assert d["rules"]["partial"] is True
    same_tests = [r for r in rows(10.0) if r["role"] != "attacker"]
    from multiway_cfr.cotrain import champion
    assert d["trained"]["composite_ev"] == pytest.approx(round(champion.composite_ev(same_tests)[0], 2))
    assert any(r["role"] == "attacker" for r in d["trained"]["rows"])  # still shown in the table
    assert doc()["rules"]["partial"] is False


def test_saved_rows_are_read_back_whether_list_or_object(tmp_path):
    (tmp_path / "a.json").write_text(json.dumps([{"x": 1}]))
    (tmp_path / "b.json").write_text(json.dumps({"x": 1}))
    assert rulesets._load(tmp_path / "a.json") == [{"x": 1}] and rulesets._load(tmp_path / "b.json") == {"x": 1}
    assert rulesets._load(tmp_path / "none.json") is None


def test_edge_history_keeps_one_entry_per_version(tmp_path):
    path = tmp_path / rulesets.HISTORY
    head = lambda m: {"edge": {"mean": m, "se": 5.0}, "hands": 100}
    rulesets.update_history(path, {"version": 7, "iterations": 7}, head(-30.0))
    rulesets.update_history(path, {"version": 8, "iterations": 8}, head(-10.0))
    out = rulesets.update_history(path, {"version": 8, "iterations": 8}, head(-12.0))
    assert [(h["version"], h["mean"]) for h in out] == [(7, -30.0), (8, -12.0)]
    assert rulesets.update_history(path, {"version": 9, "iterations": 9}, None) == out


def test_overview_headline_is_edge_over_rules_and_older_rows_stay(monitor):
    d = doc() | {"edge_history": [{"version": v, "iterations": v * 10, "at": 1.8e9, "mean": -30.0 + v, "se": 8.0, "hands": 100} for v in (6, 7)]}
    page = monitor.headline_card(d, 2)
    assert "Versus the rules + EV bot" in page and "bb/100 (95% range)" in page and "2 workers" in page and "same number of workers" in page
    assert "<svg" in page
    assert "No comparison yet" in monitor.headline_card(None)


def test_edge_chart_has_band_zero_line_and_both_colors_and_works_with_one_point(monitor):
    rows = [{"version": v, "iterations": v, "at": 1.8e9 + v * 86400, "mean": m, "se": 8.0, "hands": 100} for v, m in ((1, -30.0), (2, 5.0))]
    page = monitor.edge_chart(rows)
    assert "<polygon" in page and 'class="zero"' in page and "var(--c2)" in page and "var(--c1)" in page
    one = monitor.edge_chart(rows[:1])
    assert "<circle" in one and "Only one version" in one and "<polygon" not in one
    assert monitor.edge_chart([]) == ""


def test_head_to_head_is_published_before_the_slow_attacker(tmp_path, monkeypatch):
    """On a shared VM the attacker takes hours: the headline edge must already be out when it starts."""
    calls, published = [], []
    subject = tmp_path / "s.pkl"
    subject.write_text("x")
    monkeypatch.setattr(rulesets, "_subject", lambda release, workdir, out: (subject, {"version": 7, "iterations": 1}, False))
    monkeypatch.setattr(rulesets, "rules_code_hash", lambda: "abc")
    monkeypatch.setattr(rulesets.stats, "_low_memory", lambda path: None)
    monkeypatch.setattr(rulesets, "publish", lambda release, out, doc: published.append((len(calls), doc["head_to_head"] is not None)))

    def phase(name, *args, memory_path=None):
        calls.append(name)
        return {"trained": rows(10.0), "rules": {"rows": [r for r in rows(-5.0) if r["role"] != "attacker"], "timing": {}},
                "attacker": rows(-5.0)[-1], "chunk": chunk(20.0, -10.0, hands=5000)}[name]

    monkeypatch.setattr(rulesets, "_run_phase", phase)
    monkeypatch.setattr(rulesets, "_champion_rows", lambda *a: None)
    rulesets.step(None, tmp_path, hands=2000, target_se=1000.0, max_hands=5000)
    assert calls == ["trained", "rules", "chunk", "attacker"]
    assert (3, True) in published  # an edge was published when only trained, rules and chunk had run
    assert published[-1][1] is True
