import random

from multiway_cfr import hand_spots as hs
from multiway_cfr import playstats
from multiway_cfr.game import CALL, FOLD, Config, State
from multiway_cfr.session_bot import make_deal
from multiway_cfr.styles import RealPool

from test_session_bot import heads_up

CFG = Config(players=6)


def test_holdout_is_stable_and_about_the_share():
    hands = [dict(heads_up(), uid=f"u{i}", n=i) for i in range(400)]
    first = [hs.held_out(h, 0.2) for h in hands]
    assert first == [hs.held_out(h, 0.2) for h in hands]
    assert 50 < sum(first) < 110
    train, kept, left = hs.split(hands, 0.2)
    assert len(train) + len(kept) == 400 and not left


def test_spot_seats_the_player_and_empty_seats_fold():
    spot = hs.spot_of(heads_up())
    assert spot.hero == 2 and spot.present == frozenset({1, 2})
    state = State(make_deal(spot.hand, spot.hero, random.Random(1)), CFG)
    policy = hs.seated(lambda s, p: CALL, spot.present)
    assert policy(state, state.to_move) == FOLD  # UTG sat empty
    assert state.deal.hole[2] == make_deal(spot.hand, 2, random.Random(9)).hole[2]  # the player's own cards


def test_training_writes_rows_seeded_from_the_old_choice():
    spot = hs.spot_of(heads_up())
    state = State(make_deal(spot.hand, spot.hero, random.Random(1)), CFG)
    # walk to the player's first turn the way a traversal does
    policy = hs.seated(RealPool(seed=3).choose, spot.present)
    while state.to_move != spot.hero:
        state = state.apply(policy(state, state.to_move))
    key = state.infoset(spot.hero)
    n = len(state.legal_actions())
    old = {key: [1.0] + [0.0] * (n - 1)}  # the old bot folds there
    trainer = hs.SpotTrainer(CFG, [spot], [(1.0, "real")], old, prior_bb=1e6, seed=1)
    trainer.train(40)
    rows = trainer.learned(1)
    assert rows[key][0] == 1.0  # a huge prior keeps the old choice
    new, counts = hs.merge(old, rows)
    assert new[key] == rows[key] and counts.get("preflop_same", 0) >= 1


def test_real_pool_plays_loose_and_aggressive():
    stats = playstats.observe(RealPool(seed=3).choose, RealPool(seed=9).choose, CFG, 1200)
    assert 40 <= stats["vpip"] <= 62 and 15 <= stats["pfr"] <= 30
    assert 4 <= stats["threebet"] <= 14
    assert 40 <= stats["fold_to_half_pot"] <= 65


def test_villain_weights():
    assert hs.parse_villains("real=3,tag=1") == [(0.75, "real"), (0.25, "tag")]


def test_a_new_choice_must_lead_the_old_one_by_the_margin():
    spot = hs.spot_of(heads_up())
    trainer = hs.SpotTrainer(CFG, [spot], [(1.0, "real")], {}, prior_bb=0, seed=1)
    group, bucket = "2:x", 5
    _, off = trainer.nodes.locate(group, bucket, 3)
    name = f"2:{bucket}:x"
    trainer.visits[name] = 100
    trainer.nodes.regret[off:off + 3] = __import__("array").array("d", [100.0, 150.0, 0.0])
    assert trainer.confident(50, 0.0)[name] == [0.0, 1.0, 0.0]  # nothing to keep: the greedy row
    trainer.old = {name: [1.0, 0.0, 0.0]}
    # leads the old fold by 50 chips over 100 visits = 0.005 bb per visit
    assert trainer.confident(50, 0.01)[name] == [1.0, 0.0, 0.0]
    assert trainer.confident(50, 0.001)[name] == [0.0, 1.0, 0.0]
    assert name not in trainer.confident(101, 0.0)


def _pot_size_share(pool: RealPool, deals: int) -> dict[str, float]:
    """Share of RealPool's own first bets on a street that are pot sized, by how strong its hand is."""
    import random
    from collections import Counter

    from multiway_cfr.blackrain import strength
    from multiway_cfr.game import Deal, State

    counts = Counter()
    rng = random.Random(3)
    for _ in range(deals):
        state = State(Deal.random(rng, 6), CFG)
        while not state.is_terminal():
            player = state.to_move
            action = pool.choose(state, player)
            if state.street > 0 and action in ("h", "p") and state.top == state.bets[player]:
                label = strength(state.deal.hole[player], state.deal.board[: 2 + state.street])
                group = "bluff" if label in ("air", "high", "gutshot", "weak") else "value" if label in (
                    "monster", "flush", "top", "tptk") else "other"
                counts[group, action] += 1
            state = state.apply(action)
    return {g: counts[g, "p"] / max(1, counts[g, "p"] + counts[g, "h"]) for g in ("bluff", "value")}


def test_real_pool_bet_size_does_not_give_its_hand_away():
    legacy = _pot_size_share(RealPool(seed=800, legacy_sizes=True), 1500)
    assert legacy["bluff"] > 0.85 and legacy["value"] < 0.65  # the old tell: bluffs pot sized, value half pot
    fair = _pot_size_share(RealPool(seed=800), 3000)
    assert abs(fair["bluff"] - fair["value"]) < 0.12
    assert all(0.3 < share < 0.58 for share in fair.values())  # pot_share 0.4 either way
