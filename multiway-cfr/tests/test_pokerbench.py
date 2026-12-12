import gzip
import json
import random

import pytest

from multiway_cfr import abstraction, pokerbench as pb
from multiway_cfr.game import Config
from multiway_cfr.warm_start import EVPrior

CFG = Config(players=6)
CFG3 = Config(players=3)


def preflop(prev_line, hero_pos, holding, decision):
    row = {"prev_line": prev_line, "hero_pos": hero_pos, "hero_holding": holding, "correct_decision": decision}
    return pb.preflop_decision(row, CFG, random.Random(0))


def test_open_size_splits_between_the_two_nearest_tree_sizes():
    # in the tree with a pot-share open (2.25bb or 4.75bb); the 3bb open tree is below
    d = pb.preflop_decision({"prev_line": "", "hero_pos": "UTG", "hero_holding": "AhAs", "correct_decision": "2.5bb"},
                            Config(players=6, open_bb=0), random.Random(0))
    assert d.group == "3:" and d.n_legal == 4
    assert set(d.votes) == {2, 3} and sum(d.votes.values()) == pytest.approx(1.0)
    assert d.votes[2] > d.votes[3]  # 2.5bb is nearer the small size than the large one
    assert preflop("", "UTG", "AhAs", "3.0bb").votes == {2: 1.0}  # the 3bb open is the small size itself


def test_label_raise_at_a_capped_node_counts_as_a_call_but_history_raises_are_dropped():
    d = preflop("UTG/2.0bb/HJ/6.5bb/CO/20.0bb", "BTN", "AhAs", "50.0bb")
    assert d.votes == {1: 1.0} and d.n_legal == 2  # fold, call: the raise cap is reached
    with pytest.raises(pb.Unusable, match="raise outside tree"):
        preflop("UTG/2.0bb/HJ/6.5bb/CO/20.0bb/BTN/50.0bb/SB/100.0bb", "BB", "AhAs", "fold")


def test_unmentioned_seats_fold_and_buckets_follow_the_hero_cards():
    d = preflop("HJ/2.0bb/CO/6.5bb/BTN/call", "SB", "AsAc", "fold")
    assert d.group.startswith("1:f") and d.votes == {0: 1.0}
    assert d.bucket == abstraction.preflop_bucket((51, 50))


def test_skipped_hero_and_impossible_lines_are_rejected():
    with pytest.raises(pb.Unusable):
        preflop("UTG/2.0bb/HJ/call/CO/call/BTN/call/SB/call/BB/call", "HJ", "AhAs", "call")
    with pytest.raises(pb.Unusable):
        preflop("UTG/call/HJ/call/CO/call/BTN/call/SB/call", "BB", "AhAs", "fold")  # BB can check, not fold


def test_postflop_heads_up_row_lands_on_the_hero_seat_and_history():
    row = {"preflop_action": "SB/3.0bb/BB/call", "board_flop": "JsKs5d", "board_turn": "8h", "board_river": "5c",
           "postflop_action": "OOP_CHECK/IP_BET_4/OOP_CALL/dealcards/8h/OOP_CHECK", "evaluation_at": "Turn",
           "hero_position": "IP", "holding": "As6h", "correct_decision": "Check", "pot_size": "14"}
    d = pb.postflop_decision(row, CFG, random.Random(0), 2.0)
    assert d.group.startswith("2:ffff") and d.group.endswith("c/chc/c") and d.votes == {0: 1.0}  # 3bb: s or l
    with pytest.raises(pb.Unusable, match="pot drifted"):
        pb.postflop_decision({**row, "pot_size": "4"}, CFG, random.Random(0), 2.0)


def test_prior_file_loads_through_evprior_and_check_reports_agreement(tmp_path):
    tally = pb.Tally()
    for _ in range(3):
        tally.rows += 1
        tally.add(preflop("", "UTG", "AhAs", "2.5bb"))
    path = tmp_path / "prior.json.gz"
    pb.write_prior(tally, CFG, path)
    assert json.loads(gzip.decompress(path.read_bytes()))["source"] == "pokerbench"
    prior = EVPrior.load(path, pb.asdict(CFG))
    assert len(prior) == 1
    row = {"prev_line": "", "hero_pos": "UTG", "hero_holding": "AhAs", "correct_decision": "2.5bb"}
    stats = pb.agreement(pb._load_nodes(path), [("pre", [row])], CFG, 2.0)
    assert stats["covered"] == 1.0 and stats["top_action_agreement"] == 1.0


def test_three_max_keeps_only_button_and_blind_hands():
    rng = random.Random(0)
    row = {"prev_line": "UTG/fold/HJ/fold/CO/fold/BTN/2.5bb", "hero_pos": "BB", "hero_holding": "AhAs", "correct_decision": "call"}
    d = pb.preflop_decision(row, CFG3, rng)
    assert d.group.startswith("2:") and d.n_legal == 4
    with pytest.raises(pb.Unusable):  # CO raised: not a three-handed hand
        pb.preflop_decision({**row, "prev_line": "CO/2.5bb"}, CFG3, rng)
    with pytest.raises(pb.Unusable):
        pb.preflop_decision({**row, "hero_pos": "UTG", "prev_line": ""}, CFG3, rng)
    post = {"preflop_action": "SB/3.0bb/BB/call", "board_flop": "JsKs5d", "board_turn": "8h", "board_river": "5c",
            "postflop_action": "OOP_CHECK/IP_BET_4/OOP_CALL/dealcards/8h/OOP_CHECK", "evaluation_at": "Turn",
            "hero_position": "IP", "holding": "As6h", "correct_decision": "Check", "pot_size": "14"}
    assert pb.postflop_decision(post, CFG3, rng, 2.0).group.startswith("2:")


def test_three_max_prior_loads_for_a_three_player_run(tmp_path):
    tally = pb.Tally()
    row = {"prev_line": "", "hero_pos": "BTN", "hero_holding": "AhAs", "correct_decision": "2.5bb"}
    tally.add(pb.preflop_decision(row, CFG3, random.Random(0)))
    path = tmp_path / "prior3.json.gz"
    pb.write_prior(tally, CFG3, path)
    assert len(EVPrior.load(path, pb.asdict(CFG3))) == 1
    with pytest.raises(Exception):
        EVPrior.load(path, pb.asdict(CFG))
