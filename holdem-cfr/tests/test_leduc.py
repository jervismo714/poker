from holdem_cfr.best_response import exploitability
from holdem_cfr.games.leduc import initial_state
from holdem_cfr.mccfr import ExternalSamplingMCCFR


def test_uniform_strategy_is_exploitable():
    assert exploitability(initial_state, {}) > 1.0


def test_mccfr_reduces_exploitability():
    solver = ExternalSamplingMCCFR(initial_state, seed=1)
    solver.train(10_000)
    assert exploitability(initial_state, solver.average_strategy()) < 0.3
    assert len(solver.nodes) == 288


def test_strategies_are_distributions():
    solver = ExternalSamplingMCCFR(initial_state)
    solver.train(200)
    for probs in solver.average_strategy().values():
        assert abs(sum(probs) - 1.0) < 1e-9
