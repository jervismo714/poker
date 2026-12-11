import random
from array import array

import pytest

from multiway_cfr.game import DEFAULT_CONFIG, initial_state
from multiway_cfr.league import ANCHOR, League, Score, Snapshot, choose
from multiway_cfr.mccfr import MCCFR
from multiway_cfr.table import NodeTable
from multiway_cfr.warm_start import EVPrior


def trained(iterations=40, seed=1):
    rng = random.Random(seed)
    solver = MCCFR(lambda: initial_state(rng, DEFAULT_CONFIG), 3, seed=seed)
    solver.train(iterations)
    return solver


def stub_anchor(solver):
    state = initial_state(random.Random(3), DEFAULT_CONFIG)
    group, bucket = state.infoset_parts(state.to_move)
    return EVPrior({group: {bucket: [0.0] * (len(state.legal_actions()) - 1) + [1.0]}}), state, group, bucket


def test_snapshot_matches_average_strategy():
    solver = trained()
    snap = Snapshot.take(solver.nodes, "a")
    assert len(snap.probs) == len(solver.nodes.strat)
    for node, (name, avg) in zip(solver.nodes.nodes, solver.nodes.iter_average_strategies()):
        key = name.split(":", 2)
        off = solver.nodes.find(f"{key[0]}:{key[2]}", int(key[1]))
        assert list(snap.probs[off:off + len(avg)]) == pytest.approx(avg, abs=1e-6)
        break


def test_snapshot_choice_and_miss():
    solver = trained()
    snap = Snapshot.take(solver.nodes, "a")
    state = initial_state(random.Random(9), DEFAULT_CONFIG)
    group, bucket = state.infoset_parts(state.to_move)
    n = len(state.legal_actions())
    rng = random.Random(0)
    solver.nodes.locate(group, bucket, n)  # make sure it exists, then forget it in the snapshot
    picks = {choose(snap, state, state.to_move, group, bucket, n, solver.nodes, None, rng) for _ in range(50)}
    assert picks <= set(range(n))
    newer = Snapshot("old", array("f"))
    assert choose(newer, state, state.to_move, group, bucket, n, solver.nodes, None, rng) is None and newer.misses == 1


def test_anchor_plays_prior_row():
    prior, state, group, bucket = stub_anchor(None)
    n = len(state.legal_actions())
    picks = {choose(ANCHOR, state, state.to_move, group, bucket, n, NodeTable(), prior, random.Random(i)) for i in range(20)}
    assert picks == {n - 1}


def test_self_share_one_is_plain_self_play():
    league = League(3, self_share=1.0, anchor=EVPrior({}))
    assert league.draw(random.Random(0), 0, [1, 2]) == {}


def test_empty_pool_is_self_play():
    assert League(3, self_share=0.0).draw(random.Random(0), 0, [1, 2]) == {}


def test_round_robin_rotates_members_through_every_seat():
    solver = trained()
    league = League(2, "round-robin", 0.0, anchor=EVPrior({}))
    league.add_snapshot(solver.nodes, "s1")
    rng = random.Random(0)
    seen = {seat: set() for seat in (1, 2)}
    for c in range(60):
        for seat, member in league.draw(rng, c, [1, 2]).items():
            seen[seat].add(league.name(member))
    assert seen == {1: {ANCHOR, "s1"}, 2: {ANCHOR, "s1"}}


def test_round_robin_seats_get_distinct_members_when_pool_allows():
    league = League(2, "round-robin", 0.0, anchor=EVPrior({}))
    solver = trained()
    league.add_snapshot(solver.nodes, "s1")
    drawn = league.draw(random.Random(1), 0, [1, 2])
    assert league.name(drawn[1]) != league.name(drawn[2])


def test_pool_keeps_last_k_snapshots():
    solver = trained()
    league = League(2)
    for label in "abc":
        league.add_snapshot(solver.nodes, label)
    assert [s.label for s in league.snapshots] == ["b", "c"]


def test_weighted_favours_the_member_the_learner_loses_to():
    league = League(3, "weighted", 0.0, anchor=EVPrior({}))
    solver = trained()
    league.add_snapshot(solver.nodes, "s1")
    league.scores = {ANCHOR: Score(-500.0, 100.0), "s1": Score(500.0, 100.0)}
    rng = random.Random(0)
    names = [league.name(league.draw(rng, i, [1])[1]) for i in range(400)]
    assert names.count(ANCHOR) > 3 * names.count("s1")


def test_weighted_is_uniform_without_enough_evidence():
    league = League(3, "weighted", 0.0, anchor=EVPrior({}))
    assert league._weights([ANCHOR]) == [1.0]


def test_scores_decay_and_drop_departed_members():
    league = League(3, anchor=EVPrior({}))
    league.scores = {"gone": Score(1.0, 1.0)}
    league.absorb([{ANCHOR: [10.0, 5.0]}])
    assert "gone" not in league.scores and league.scores[ANCHOR].mean == 2.0


def test_invalid_settings_rejected():
    with pytest.raises(ValueError):
        League(3, policy="nope")
    with pytest.raises(ValueError):
        League(3, self_share=1.5)


def test_training_with_league_records_scores_and_keeps_opponent_nodes_unlearned():
    prior, *_ = stub_anchor(None)
    rng = random.Random(4)
    solver = MCCFR(lambda: initial_state(rng, DEFAULT_CONFIG), 3, seed=4)
    solver.train(30)
    league = solver.league = League(2, "round-robin", 0.0, anchor=prior)
    league.add_snapshot(solver.nodes, "s1")
    before = list(solver.nodes.strat)
    solver.train(40)
    after = solver.nodes.strat
    assert all(after[i] == before[i] for i in range(len(before)))  # no self-play traversal: average never moved
    assert {ANCHOR, "s1"} <= set(league.pending)


def test_training_without_league_unchanged():
    a, b = trained(60, 7), trained(60, 7)
    assert list(a.nodes.regret) == list(b.nodes.regret)


def test_scripted_exploit_members_are_drawn_and_play_legal_actions():
    from multiway_cfr.bots import exploit_bots
    from multiway_cfr.league import Scripted

    solver = trained()
    league = League(2, "round-robin", 0.0, scripted_share=1.0)
    league.scripted = [Scripted(n, p) for n, p in exploit_bots(random.Random(0)).items()]
    seen = set()
    rng = random.Random(0)
    for c in range(60):
        seen |= {league.name(m) for m in league.draw(rng, c, [1, 2]).values()}
    assert seen == {"station", "nit", "maniac"}
    solver.league = league
    solver.train(30)  # traversals against scripted seats finish and are recorded
    assert {"station", "nit", "maniac"} <= set(league.pending)


def test_scripted_personas_take_their_share_of_seat_draws():
    from multiway_cfr.bots import exploit_bots
    from multiway_cfr.league import Scripted

    league = League(2, "round-robin", 0.3, anchor=EVPrior({}), scripted_share=0.5)
    league.scripted = [Scripted(n, p) for n, p in exploit_bots(random.Random(0)).items()]
    rng, seats, scripted, total = random.Random(1), [1, 2], 0, 0
    for c in range(4000):
        for member in league.draw(rng, c, seats).values():
            scripted += isinstance(member, Scripted)
        total += len(seats)
    assert 0.46 < scripted / total < 0.54
