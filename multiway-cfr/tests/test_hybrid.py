import random
from dataclasses import replace

from multiway_cfr import hybrid
from multiway_cfr.bots import standard_bots
from multiway_cfr.game import CALL, DEFAULT_CONFIG, FOLD, Deal, State

NINE = replace(DEFAULT_CONFIG, players=9)


def replay(deal: Deal, actions: str, cfg=NINE) -> State:
    state = State(deal, cfg)
    for a in actions:
        state = state.apply(a)
    return state


def test_folded_to_the_button_is_the_same_spot_as_three_handed():
    deal = Deal.random(random.Random(3), 9)
    three = Deal(deal.hole[:3], deal.board)
    for line in ("", "s", "sc", "scc", "sccc", "sccch"):  # preflop open, calls, then a flop bet
        nine = replay(deal, FOLD * 6 + line)
        mini = hybrid.three_handed(nine, DEFAULT_CONFIG)
        assert mini is not None
        assert mini.infoset(nine.to_move) == replay(three, line, DEFAULT_CONFIG).infoset(nine.to_move)


def test_any_early_entry_leaves_the_hand_to_the_fallback():
    deal = Deal.random(random.Random(4), 9)
    assert hybrid.three_handed(replay(deal, "fffffc"), DEFAULT_CONFIG) is None
    assert hybrid.three_handed(replay(deal, "s"), DEFAULT_CONFIG) is None


def test_identical_play_scores_exactly_zero():
    station = standard_bots(random.Random(7))["station"]  # UTG always limps, so no hand is ever 3-handed
    bot = hybrid.Hybrid({}, DEFAULT_CONFIG, station)
    assert hybrid.gains(bot.choose, station, NINE, deals=6, seed=1) == [0.0] * 6
    assert bot.decisions > 0 and bot.trained == 0


def test_strategy_plays_only_the_button_and_blinds_once_folded_to():
    folder = lambda state, player: FOLD if FOLD in state.legal_actions() else CALL  # noqa: E731
    bot = hybrid.Hybrid({}, DEFAULT_CONFIG, folder)
    hybrid.gains(bot.choose, folder, NINE, deals=4, seed=2)
    assert 0 < bot.trained < bot.decisions
