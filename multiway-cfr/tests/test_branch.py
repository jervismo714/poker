import random
from dataclasses import replace

from multiway_cfr import branch
from multiway_cfr.blackrain import BlackRainTag
from multiway_cfr.game import DEFAULT_CONFIG, FOLD, Deal, State
from multiway_cfr.styles import CounterTag

CFG3 = replace(DEFAULT_CONFIG, players=3)


def _swap_others(state: State, player: int, rng: random.Random) -> State:
    """The same spot with every other player's hole cards replaced by unseen ones (board and own hand kept)."""
    deal = state.deal
    used = set(deal.board) | set(deal.hole[player])
    rest = [c for c in range(52) if c not in used]
    rng.shuffle(rest)
    hole = [h if p == player else (rest.pop(), rest.pop()) for p, h in enumerate(deal.hole)]
    new = State(Deal(tuple(hole), deal.board), state.cfg)
    for a in state.history:
        if a != "/":
            new = new.apply(a)
    return new


def test_no_policy_reads_another_players_cards():
    rng = random.Random(5)
    bot = branch.SeededBot({}, {}, 1)
    for policy in (BlackRainTag(seed=7).choose, CounterTag(seed=7).choose, bot.choose):
        for _ in range(150):
            state = State(Deal.random(rng, 3), CFG3)
            while not state.is_terminal() and rng.random() < 0.8:
                p = state.to_move
                assert policy(state, p) == policy(_swap_others(state, p, rng), p)
                state = state.apply(policy(state, p))


def test_every_branch_is_played_and_folding_costs_exactly_the_blind():
    bot = branch.SeededBot({}, {}, branch.SEED)
    rows = branch.spots(bot, BlackRainTag(seed=7).choose, CFG3, 0, 40, luck_samples=8)
    assert rows and {r["seat"] for r in rows} == {1, 2}
    for r in rows:
        assert set(r["q"]) == set(r["actions"]) and {FOLD, "c", "s", "l"} <= set(r["actions"])
        assert r["q"][FOLD] == (-0.5 if r["seat"] == 1 else -1.0) == r["q_adj"][FOLD]
        assert r["infoset"].endswith(branch.SPOTS[r["seat"]])


def test_branches_replay_identically_whatever_ran_before():
    bot = branch.SeededBot({}, {}, branch.SEED)
    table = BlackRainTag(seed=7).choose
    alone = branch.spots(bot, table, CFG3, 7, 1, luck_samples=8)
    after = branch.spots(bot, table, CFG3, 0, 8, luck_samples=8)
    assert alone == [r for r in after if r["deal"] == 7]


def test_value_is_the_stored_mix_and_the_holdout_scores_unseen_deals():
    rows = [{"deal": d, "seat": 1, "group": "g", "actions": [FOLD, "c", "s", "l"], "probs": [0.0, 0.0, 1.0, 0.0],
             "q_adj": {FOLD: -0.5, "c": 1.0, "s": 2.0, "l": -3.0}, "q": {FOLD: -0.5, "c": 1.0, "s": 2.0, "l": -3.0}}
            for d in range(4)]
    summary = branch.summarise(rows, 4)
    assert summary["actions"]["3bet small"]["bb_per_decision"] == 0.0
    assert summary["actions"]["call"]["bb_per_decision"] == -1.0
    assert summary["reraise_vs_not"]["bb_per_decision"] == 2.5  # never folds or calls: against folding
    assert branch.holdout(rows[:2], rows[2:], 2)["bb_per_decision"] == 0.0


def test_hand_groups_cover_the_169_hands():
    assert branch.hand_group("AA") == branch.hand_group("AKo") == "premium (QQ+)"
    assert branch.hand_group("72o") == "offsuit trash" and branch.hand_group("Q4o") == "offsuit king/queen"
    assert branch.hand_group("KTs") == "suited broadway" and branch.hand_group("65s") == "suited connector/gapper"
