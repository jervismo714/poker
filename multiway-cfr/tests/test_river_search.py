import random

import pytest

np = pytest.importorskip("numpy")

from multiway_cfr import river_search as rs  # noqa: E402
from multiway_cfr.cards import parse_card  # noqa: E402
from multiway_cfr.game import DEFAULT_CONFIG, Config, Deal, State  # noqa: E402


def cards(text):
    return tuple(parse_card(text[i:i + 2]) for i in range(0, len(text), 2))


def river_spot(history="cfc/cc/cc/"):
    """Button calls, small blind folds, big blind checks, then checks to the river."""
    deal = Deal((cards("AhKh"), cards("2c3d"), cards("QsQd")), cards("Kd7s4c9h2s"))
    state = State(deal, DEFAULT_CONFIG)
    for a in history.replace("/", ""):
        state = state.apply(a)
    assert state.street == 3 and not state.is_terminal()
    return state


def test_applies_only_to_heads_up_rivers():
    search = rs.RiverSearch({})
    assert search.applies(river_spot())
    state = State(river_spot().deal, DEFAULT_CONFIG)
    assert not search.applies(state)  # preflop, three players


def test_ranges_follow_the_blueprint():
    state = river_spot()
    # a blueprint in which the big blind always checks the flop with bucket 0 and never with anything else
    strategy = {}
    search = rs.RiverSearch(strategy)
    board = state.deal.board
    for hole in rs._COMBOS:
        if set(hole) & set(board):
            continue
        bucket = search._bucket(hole, board, 1)
        strategy[f"2:{bucket}:cfc/"] = [1.0, 0.0, 0.0] if bucket == 0 else [0.0, 1.0, 0.0]
    weights = search.range_of(state, 2, set(board))
    kept = {h for h, w in weights.items() if w > 0}
    assert kept and all(search._bucket(h, board, 1) == 0 for h in kept)


def test_solver_converges():
    state = river_spot()
    search = rs.RiverSearch({})
    board = set(state.deal.board)
    hands = {p: [h for h in rs._COMBOS if not set(h) & board][::7] for p in (0, 2)}
    reach = {p: np.ones(len(hands[p])) for p in (0, 2)}
    rough = rs.exploitability(search, state, hands, reach, search.solve(state, hands, reach, 10))
    fine = rs.exploitability(search, state, hands, reach, search.solve(state, hands, reach, 300))
    assert fine < rough / 10 and fine < 0.01 * state.pot


def test_plan_is_a_distribution_and_a_set_calls():
    state = river_spot()
    search = rs.RiverSearch({}, iterations=200)
    actions, probs = search.plan(state, 2)  # big blind first on the river
    assert abs(sum(probs) - 1) < 1e-9 and len(probs) == len(actions)
    # the big blind checks, the button bets the pot: a set of nines should not fold
    nuts = Deal((cards("AhKh"), cards("2c3d"), cards("9d9c")), state.deal.board)
    facing = State(nuts, DEFAULT_CONFIG)
    for a in "cfc/cc/cc/cp".replace("/", ""):
        facing = facing.apply(a)
    actions, probs = search.plan(facing, 2)
    assert dict(zip(actions, probs)).get("f", 0.0) < 0.01


def test_search_first_falls_through_off_the_river():
    calls = []

    def base(state, player):
        calls.append(state.street)
        return state.legal_actions()[0] if "f" not in state.legal_actions() else "c"

    wrapped = rs.SearchFirst(base, rs.RiverSearch({}, iterations=20), DEFAULT_CONFIG)
    state = State(river_spot().deal, DEFAULT_CONFIG)
    while state.street < 3 and not state.is_terminal():
        state = state.apply(wrapped(state, state.to_move))
    assert calls and all(s < 3 for s in calls)


def test_search_first_at_nine_seats_uses_the_three_handed_hand():
    cfg9 = Config(players=9)
    deal = Deal.random(random.Random(5), 9)
    state = State(deal, cfg9)
    for a in "ffffff" "cfc" "cc" "cc":
        state = state.apply(a)
    assert state.street == 3 and len(state.active()) == 2
    wrapped = rs.SearchFirst(lambda s, p: "c", rs.RiverSearch({}, iterations=20), DEFAULT_CONFIG)
    assert wrapped(state, state.to_move) in state.legal_actions()
    assert wrapped.search.searches == 1


def test_modelled_range_keeps_the_hands_the_model_plays_that_way():
    state = river_spot()

    def checks_only_aces(s, p):  # a model that checks the flop only with an ace in hand
        if p == 2 and s.street == 1:
            return "c" if any(c // 4 == 12 for c in s.deal.hole[p]) else "h"
        return "c"

    weights = rs.RiverSearch({}).modelled_range(state, 2, set(state.deal.board), checks_only_aces)
    heavy = {h for h, w in weights.items() if w == 1.0}
    assert heavy and all(any(c // 4 == 12 for c in h) for h in heavy)
    assert min(weights.values()) > 0  # other hands keep a little weight, so a surprise never empties the range
