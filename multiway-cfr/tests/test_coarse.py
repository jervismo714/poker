import random
from dataclasses import replace

import pytest

from multiway_cfr import coarse, exploit
from multiway_cfr.bots import standard_bots
from multiway_cfr.game import DEFAULT_CONFIG, Deal, State

SIX = replace(DEFAULT_CONFIG, players=6)


def _play(cfg, actions, deal=None):
    state = State(deal or Deal.random(random.Random(1), cfg.players), cfg)
    for a in actions:
        state = state.apply(a)
    return state


def _first_flop(cfg, rng):
    """A random betting line that reaches the flop with a player to act."""
    while True:
        state = State(Deal.random(rng, cfg.players), cfg)
        while not state.is_terminal() and state.street == 0:
            state = state.apply(rng.choice(state.legal_actions()))
        if not state.is_terminal():
            return state


def test_preflop_keys_are_exact_and_postflop_keys_keep_this_street():
    state = _play(SIX, "ffs")
    assert coarse.coarse_history(SIX, state.history, state.to_move) == state.history
    flop = _first_flop(SIX, random.Random(3))
    key = coarse.coarse_history(SIX, flop.history, flop.to_move)
    assert "/" in key and key.rsplit("/", 1)[1] == flop.history.rsplit("/", 1)[1]
    assert "#" not in key and ":" not in key
    assert key.split(".")[2].startswith("".join(flop.legal_actions())[:1])


def test_different_preflop_orders_with_the_same_shape_share_a_flop_row():
    rng = random.Random(5)
    seen = {}
    for _ in range(400):
        flop = _first_flop(SIX, rng)
        key = coarse.coarse_history(SIX, flop.history, flop.to_move)
        seen.setdefault((flop.to_move, key), set()).add(flop.history)
    assert any(len(histories) > 1 for histories in seen.values())


def test_coarse_trainer_rows_are_found_by_the_overlay_and_checkpoints_keep_their_keys(tmp_path):
    bots = standard_bots(random.Random(7))
    me = exploit.Exploiter(SIX, bots["station"], bots["tag"], seat=1, rules_share=0.5, seed=3)
    me.spot_keys = coarse.KIND
    me.train(60)
    rows = me.learned(min_visits=1)
    post = [k for k in rows if "/" in k]
    assert post and all("." in k.split(":", 2)[2] for k in post)
    me.save(exploit.checkpoint_path(tmp_path, 1))
    with pytest.raises(SystemExit):
        exploit.Exploiter(SIX, None, None, 1, 0.0).load(exploit.checkpoint_path(tmp_path, 1), exploit.EXACT)
    reader = exploit.Exploiter(SIX, None, None, 1, 0.0)
    reader.load(exploit.checkpoint_path(tmp_path, 1))
    assert reader.spot_keys == coarse.KIND and reader.learned(min_visits=1) == rows

    # postflop states met by random play: where a coarse row exists, the overlay plays it, not the base
    overlay, rng, hits = exploit.Overlay(rows, lambda s, p: "never"), random.Random(11), 0
    for _ in range(400):
        state = State(Deal.random(rng, 6), SIX)
        while not state.is_terminal():
            acts = state.legal_actions()
            if state.street > 0 and state.to_move == 1 and len(acts) > 1:
                row = coarse.row_for(rows, state, 1, len(acts))
                if row is not None:
                    hits += 1
                    assert overlay.choose(state, 1) == acts[row.index(max(row))]
                else:
                    assert overlay.choose(state, 1) == "never"
            state = state.apply(rng.choice(acts))
    assert hits > 0


def test_runouts_average_the_cards_still_to_come_exactly_on_the_turn():
    cfg = replace(DEFAULT_CONFIG, players=3, stack=600)  # short stacks: all in is offered on the turn
    rng = random.Random(2)
    for _ in range(200):
        state = State(Deal.random(rng, 3), cfg)
        while not state.is_terminal():
            acts = state.legal_actions()
            state = state.apply("a" if "a" in acts and state.street == 2 else "c" if "c" in acts else acts[0])
        if state.street == 2 and len(state.active()) > 1:
            break
    else:
        pytest.skip("no all-in on the turn")
    me = exploit.Exploiter(cfg, None, None, 0, 0.0)
    me.runouts = 64
    expected = me._terminal(state, 0)
    dead = set(state.deal.board[:4]) | {c for h in state.deal.hole for c in h}
    total = n = 0
    for card in range(52):
        if card in dead:
            continue
        other = State(Deal(state.deal.hole, state.deal.board[:4] + (card,)), cfg)
        for a in state.history:
            if a != "/":
                other = other.apply(a)
        total += other.utility(0)
        n += 1
    assert expected == pytest.approx(total / n)
    me.runouts = 0
    assert me._terminal(state, 0) == state.utility(0)


def test_margin_drops_near_ties_but_keeps_clear_rows():
    bots = standard_bots(random.Random(7))
    me = exploit.Exploiter(DEFAULT_CONFIG, bots["station"], bots["tag"], seat=0, rules_share=0.7, seed=4)
    me.train(80)
    loose, strict = me.learned(min_visits=2), me.learned(min_visits=2, margin=0.5)
    assert set(strict) <= set(loose) and len(strict) < len(loose)
    assert all(strict[k] == loose[k] for k in strict)


def test_mix_promotion_weighs_the_scores_by_the_training_shares():
    shares = {"rules": 0.2, "real": 0.3, "tag": 0.1}
    entry = {"mean": -5.0, "se": 5.0, "real_mean": 120.0, "real_se": 5.0, "tag_mean": 60.0, "tag_se": 5.0}
    field = {"mean": 70.0, "se": 5.0, "real_mean": 40.0, "real_se": 5.0, "tag_mean": 50.0, "tag_se": 5.0}
    mean, se = exploit.mix_score(entry, shares)
    assert mean == pytest.approx((0.2 * -5 + 0.3 * 120 + 0.1 * 60) / 0.6)
    assert exploit.should_promote_mix(entry, [], field, shares, field_guard=False)  # the old rule
    assert not exploit.should_promote_mix(entry, [], field, shares)  # far worse than the field on rules + EV
    assert not exploit.should_promote(entry, [], field=field)
    worse = {**entry, "real_mean": 45.0}
    assert not exploit.should_promote_mix(worse, [], field, shares, field_guard=False)
    # a score only one side has is left out of both mixes
    assert exploit.should_promote_mix({**entry, "aggro_mean": -500.0, "aggro_se": 1.0}, [], field,
                                      {**shares, "aggro": 0.1}, field_guard=False)


def test_training_shares_name_the_scored_opponents():
    import argparse
    args = argparse.Namespace(rules_share=0.2, tag_share=0.1, pool_share=0.0, lag_share=0.05, counter_share=0.0,
                              aggro_share=0.1, shover_share=0.05, real_share=0.3)
    assert exploit.training_shares(args) == {"rules": 0.2, "tag": 0.1, "lag": 0.05, "aggro": 0.1, "shover": 0.05,
                                             "real": 0.3}


def test_live_key_matches_replayed_key():
    """The fast key (read from the live state, earlier streets cached) is the same string as the full replay."""
    import random
    from dataclasses import replace as _replace
    from multiway_cfr.game import DEFAULT_CONFIG as _CFG, Deal as _Deal, State as _State
    rng = random.Random(5)
    for players in (3, 6):
        cfg = _replace(_CFG, players=players)
        for _ in range(300):
            deck = list(range(52))
            rng.shuffle(deck)
            state = _State(_Deal(tuple((deck[2 * i], deck[2 * i + 1]) for i in range(players)),
                                 tuple(deck[2 * players:2 * players + 5])), cfg)
            while not state.done:
                for seat in range(players if "/" in state.history else 0):
                    assert coarse._live_history(state, seat) == coarse._summary(cfg, state.history, seat)
                state = state.apply(rng.choice(state.legal_actions()))
