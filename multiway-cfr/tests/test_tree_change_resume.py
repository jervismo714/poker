"""A table trained on one betting tree keeps training when the tree changes an infoset's action count."""

from multiway_cfr.adversaries import Attacker
from multiway_cfr.agent import lookup
from multiway_cfr.botstats import always_raise
from multiway_cfr.game import Config
from multiway_cfr.table import NodeTable


def test_a_new_action_count_gets_its_own_group_and_the_old_nodes_stay():
    table = NodeTable()
    _, old = table.locate("1:fsc/chc/cppc/", 5, 3)
    table.regret[old] = 7.0
    _, new = table.locate("1:fsc/chc/cppc/", 5, 2)
    assert new != old
    assert table.find("1:fsc/chc/cppc/", 5) == old
    assert table.find("1:fsc/chc/cppc/", 5, 3) == old
    assert table.find("1:fsc/chc/cppc/", 5, 2) == new
    assert table.locate("1:fsc/chc/cppc/", 5, 2)[1] == new
    assert table.regret[old] == 7.0
    assert "1:fsc/chc/cppc/#2" in table.groups


def test_lookup_prefers_the_row_with_the_offered_action_count():
    strategy = {"1:5:fsc/": [0.5, 0.5, 0.0], "1:5:fsc/#2": [0.25, 0.75]}
    assert lookup(strategy, "1:5:fsc/", 3) == [0.5, 0.5, 0.0]
    assert lookup(strategy, "1:5:fsc/", 2) == [0.25, 0.75]
    assert lookup(strategy, "1:5:fsc/", 4) is None
    assert lookup({}, "1:5:fsc/", 2) is None


def test_training_resumes_after_the_open_changes_to_3bb():
    """The VM crash: a table from the pot-share open, resumed on the 3bb tree, met a history with another count."""
    attacker = Attacker(Config(players=3, open_bb=0), always_raise, seed=1)
    attacker.train(400)
    before = len(attacker.nodes.nodes)
    attacker.cfg = Config(players=3, open_bb=3.0)
    attacker.train(400)  # raised "infoset group ... has 3 actions but 2 were offered" before
    assert len(attacker.nodes.nodes) > before
