import random

from multiway_cfr import session_bot as sb
from multiway_cfr.game import CALL, FOLD, Config


def seat(k, order, hero=False, post=0.0, gone=None, allin=None):
    return {"k": k, "hero": hero, "order": order, "post": post, "gone": gone, "allin": allin}


def heads_up(did="FOLD", advised="FOLD", net=-1.0):
    """The opponent on the button (small blind) opens to 2.5bb; the player in the big blind folds or calls."""
    return {
        "file": "t.jsonl", "n": 1, "uid": "u", "hole": "7c2d", "board": [], "boardSeen": 0, "street": 0,
        "folded": 0 if did == "FOLD" else None, "allIn": None, "position": "BB", "startStack": 100.0, "pot": 3.5,
        "streets": [{"faced": 2.5, "bet": 1.0, "raised": False, "did": did, "advised": advised, "best": None, "stale": False}],
        "seats": [seat("1,1", 0, post=0.5), seat("hero", 1, hero=True, post=1.0, gone=[0, 9] if did == "FOLD" else None)],
        "events": [[{"k": "1,1", "to": 2.5}] + ([{"k": "hero", "fold": True}] if did == "FOLD" else []), [], [], []],
        "net": net,
    }


class Fixed:
    """A stand-in bot: the same probabilities for every kind of action at every turn."""

    def __init__(self, cfg, want):
        self.cfg, self.want = cfg, want
        self.from_rows = self.from_base = 0

    def probs(self, state, seat):
        actions = state.legal_actions()
        hit = [a for a in actions if sb.kind(a) == self.want]
        return {a: (1.0 / len(hit) if a in hit else 0.0) for a in actions}


CFG = Config(players=6)


def test_kinds():
    assert [sb.kind(a) for a in ("f", "c", "a", "s", "BET, CALL", "RAISE", "CHECK", None)] == [
        "fold", "passive", "aggressive", "aggressive", "passive", "aggressive", "passive", None]


def test_seats_map_by_players_behind_and_a_seventh_folder_leaves():
    assert sb.engine_seats(heads_up()) == {0: 1, 1: 2}  # small blind and big blind
    hand = heads_up()
    hand["seats"] = [seat(f"{i},0", i, gone=[0, i]) for i in range(5)] + [seat("6,0", 5, post=0.5), seat("hero", 6, True, 1.0)]
    hand["events"] = [[{"k": f"{i},0", "fold": True} for i in range(5)] + [{"k": "6,0", "to": 3}], [], [], []]
    # the first folder (order 0) leaves; the rest keep their order on the six seats
    assert sb.engine_seats(hand) == {1: 3, 2: 4, 3: 5, 4: 0, 5: 1, 6: 2}


def test_replay_reads_the_players_turn():
    turns = sb.replay(heads_up(), CFG, random.Random(1))
    assert len(turns) == 1
    t = turns[0]
    assert t.did == FOLD and t.street == 0 and t.invested == 1.0 and t.opponents == 1
    assert t.to_call == 2.0  # the 2.5bb open mapped to the engine's 3bb open, less the blind; nearest size wins
    called = sb.replay(heads_up("CALL", "CALL", net=-3.0), CFG, random.Random(1))
    assert called[0].did == CALL


def test_same_action_keeps_the_real_result_and_a_fold_loses_what_was_in():
    hand = heads_up("CALL", "FOLD", net=-30.0)
    turns = sb.replay(hand, CFG, random.Random(1))
    est = sb.Estimator(hand, random.Random(2))
    hero = turns[0].state.to_move
    same, fair, _ = sb.bot_line(turns, -30.0, Fixed(CFG, "passive"), est, hero)
    assert same == -30.0 and fair == -30.0
    folded, _, notes = sb.bot_line(turns, -30.0, Fixed(CFG, "fold"), est, hero)
    assert folded == -1.0 and notes["first"]["fold"] == 1.0
    advisor, _, street = sb.advisor_line(hand, turns, -30.0, est)
    assert advisor == -1.0 and street == "preflop"


def test_hands_that_cannot_be_placed_are_left_out_with_a_reason():
    old = heads_up()
    old["seats"] = None
    unknown = heads_up()
    unknown["net"] = None
    result = sb.run([old, unknown, heads_up()], Fixed(CFG, "fold"))
    assert len(result["rows"]) == 1
    assert sorted(why for _, why in result["skipped"]) == ["no seat data (older log)", "result unknown"]
    assert "1 hands replayed" in sb.report(result, Fixed(CFG, "fold"))


def test_tag_preflop_plays_one_tag_action_before_the_flop():
    bot = sb.Bot({}, {}, Config(players=3), CFG, tag_preflop=True)
    turn = sb.replay(heads_up(), CFG, random.Random(1))[0]
    probs = bot.probs(turn.state, turn.state.to_move)
    assert sorted(probs.values())[-1] == 1.0 and sum(probs.values()) == 1.0
    assert probs[FOLD] == 1.0  # 72o in the big blind against an open


def test_summary_keeps_totals_only_and_the_bench_reads_a_fixed_hand_file(tmp_path):
    import json

    result = sb.run([heads_up("CALL", "FOLD", net=-30.0), heads_up("FOLD", "FOLD", net=-1.0)], Fixed(CFG, "fold"))
    out = sb.summary(result, Fixed(CFG, "fold"))
    fair = sum(r["bot_fair"] - r["actual"] for r in result["rows"]) / 2
    assert out["replay_hands"] == 2 and out["replay_mean"] == round(100 * fair, 2) > 0  # folding the 72o call saves chips
    assert out["replay_notfold"] == 0.0 and out["replay_you_notfold"] == 50.0 and out["replay_agree"] == 50.0
    assert not any(isinstance(v, (str, list, dict)) for v in out.values())  # nothing of a hand
    assert sb.summary({"rows": [], "skipped": []}, Fixed(CFG, "fold")) == {}
    hands = tmp_path / "hands.json"
    hands.write_text(json.dumps({"hands": [heads_up(), heads_up("CALL", "CALL", net=-3.0)]}))
    first = sb.bench(hands, {}, {}, Config(players=3), CFG)
    assert first["replay_hands"] == 2 and len(first["replay_set"]) == 12
    assert sb.bench(hands, {}, {}, Config(players=3), CFG) == first  # the same hands give the same score
    try:
        sb.bench(hands, {}, {}, Config(players=3), Config(players=9))
    except ValueError:
        pass
    else:
        raise AssertionError("a 9-player bot must be refused")


def test_a_four_way_tie_pays_a_quarter_in_the_replay():
    assert sb.share_of_pot(7, [7, 7, 7]) == 0.25
    assert sb.share_of_pot(7, [7, 3]) == 0.5
    assert sb.share_of_pot(7, [3, 2]) == 1.0 and sb.share_of_pot(2, [7, 3]) == 0.0
    assert sb.share_of_pot(7, [7, 7, 7], legacy=True) == 0.5  # the old replay
