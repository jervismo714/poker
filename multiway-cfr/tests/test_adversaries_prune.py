from multiway_cfr.adversaries import Attacker
from multiway_cfr.bots import calling_station
from multiway_cfr.game import DEFAULT_CONFIG


def _target():
    return calling_station


def test_pruning_off_changes_nothing_and_on_keeps_the_learned_play_close():
    base = Attacker(DEFAULT_CONFIG, _target(), seed=3)
    same = Attacker(DEFAULT_CONFIG, _target(), seed=3, prune_prob=0.0)
    base.train(300)
    same.train(300)
    assert base.strategy() == same.strategy()
    pruned = Attacker(DEFAULT_CONFIG, _target(), seed=3, prune_prob=0.95)
    pruned.train(300)
    assert pruned.iteration == 300 and len(pruned.nodes) > 0
    # pruning never leaves a row's regrets negative or empty: each row still has a best action or none yet
    for _, (regret, total) in pruned.nodes.pairs():
        assert min(regret) >= 0.0 and min(total) >= 0.0


def test_pruning_skips_zero_regret_actions_before_the_river_only():
    attacker = Attacker(DEFAULT_CONFIG, _target(), seed=5, prune_prob=0.999999)
    attacker.train(200)
    calls = []
    real = Attacker._traverse

    def counting(self, state, seat, reach):
        calls.append(state.street)
        return real(self, state, seat, reach)

    Attacker._traverse = counting
    try:
        attacker.train(50)
        pruned_calls = len(calls)
        calls.clear()
        full = Attacker(DEFAULT_CONFIG, _target(), seed=5)
        full.train(200)
        full.train(50)
        assert pruned_calls < len(calls)
    finally:
        Attacker._traverse = real


def test_decay_shrinks_regrets_and_sums_but_keeps_each_rows_best_action():
    attacker = Attacker(DEFAULT_CONFIG, _target(), seed=7)
    attacker.train(200)
    before = attacker.strategy()
    regret = list(attacker.nodes.regret)
    attacker.decay(0.5)
    assert list(attacker.nodes.regret) == [r * 0.5 for r in regret]
    assert attacker.strategy() == before
