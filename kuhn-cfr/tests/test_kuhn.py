import numpy as np
import pytest

from kuhn_cfr import CFRTrainer, exploitability
from kuhn_cfr.game import payoff

J, Q, K = 0, 1, 2


def test_payoffs():
    assert payoff((K, J), "pp") == 1
    assert payoff((J, K), "pp") == -1
    # payoff is to the player to move at the terminal history
    assert payoff((J, K), "bp") == 1      # P1 folded; mover is P0
    assert payoff((K, J), "pbb") == -2    # mover is P1 holding the jack
    assert payoff((J, K), "pbb") == 2     # mover is P1 holding the king


def test_uniform_strategy_is_exploitable():
    assert exploitability({}) > 0.1


@pytest.fixture(scope="module")
def trained():
    t = CFRTrainer()
    value = t.train(20_000)
    return value, t.average_strategy()


def test_game_value(trained):
    value, _ = trained
    assert value == pytest.approx(-1 / 18, abs=5e-3)


def test_exploitability_small(trained):
    _, strategy = trained
    assert exploitability(strategy) < 1e-2


def test_bluff_ratio_and_king_never_folds(trained):
    _, s = trained
    alpha = s["J"][1]
    assert 0.0 <= alpha <= 1 / 3 + 0.02
    assert s["K"][1] == pytest.approx(3 * alpha, abs=0.05)  # Nash family: K bets 3*alpha
    assert s["Kpb"][1] > 0.99  # always call with the king
    assert s["Jpb"][1] < 0.01  # always fold the jack
