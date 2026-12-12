"""The BlackRain79 tight-aggressive regular: charts by position, preflop lines, hand reading and postflop lines."""

import random
from dataclasses import replace

from multiway_cfr import blackrain
from multiway_cfr.blackrain import BlackRainTag, hand_label, open_range, strength, wet
from multiway_cfr.cards import parse_card
from multiway_cfr.evaluate import match
from multiway_cfr.game import CALL, DEFAULT_CONFIG, FOLD, Deal, State

NINE = replace(DEFAULT_CONFIG, players=9)


def cards(text: str) -> tuple[int, ...]:
    return tuple(parse_card(c) for c in text.split())


def combos(labels) -> int:
    return sum(6 if len(h) == 2 else 4 if h.endswith("s") else 12 for h in labels)


def deal(players: int, hands: dict[int, str], board: str = "2c 7d 9h Js 3s") -> Deal:
    used = {c for h in hands.values() for c in cards(h)} | set(cards(board))
    spare = iter(c for c in range(52) if c not in used)
    hole = tuple(cards(hands[p]) if p in hands else (next(spare), next(spare)) for p in range(players))
    return Deal(hole, cards(board))


def play(state: State, actions: str) -> State:
    for a in actions:
        state = state.apply(a)
    return state


def test_charts_match_the_cheat_sheet_and_widen_by_position():
    assert round(100 * combos(blackrain.NINE_MAX) / 1326, 1) == 15.2  # "top 15%" at a 9-player table
    assert round(100 * combos(blackrain.SIX_MAX) / 1326) == 20  # "top 20%" at a 6-player table
    widths = [combos(open_range(9, seat)) for seat in (3, 6, 8, 0)]  # UTG, LJ, CO, button
    assert widths == sorted(widths) and widths[0] < widths[-1] / 2
    assert open_range(6, 3) == blackrain.EARLY and open_range(6, 4) == blackrain.MIDDLE
    assert hand_label(cards("Ah Kh")) == "AKs" and hand_label(cards("Td 9c")) == "T9o" and hand_label(cards("7s 7d")) == "77"


def test_raises_first_in_to_about_3bb_and_folds_outside_the_chart():
    bot = BlackRainTag()
    state = State(deal(9, {3: "As Ah"}), NINE)
    assert state.to_move == 3 and bot.choose(state, 3) not in (FOLD, CALL)
    state = State(deal(9, {3: "7c 2d"}), NINE)
    assert bot.choose(state, 3) == FOLD
    on_button = play(State(deal(9, {0: "Kh 5h"}), NINE), "f" * 6)  # folded to the button: the wide chart opens K5s
    assert on_button.to_move == 0 and bot.choose(on_button, 0) not in (FOLD, CALL)
    early = State(deal(9, {3: "Kh 5h"}), NINE)
    assert bot.choose(early, 3) == FOLD


def test_three_bets_premiums_but_flats_tens_against_an_early_raise():
    bot = BlackRainTag()
    # UTG (seat 3) raises, everyone folds to the big blind holding TT: call, as the cheat sheet's example
    state = play(State(deal(9, {2: "Th Td"}), NINE), "s" + "f" * 7)
    assert state.to_move == 2 and bot.choose(state, 2) == CALL
    state = play(State(deal(9, {2: "Ah Ad"}), NINE), "s" + "f" * 7)
    assert bot.choose(state, 2) not in (FOLD, CALL)
    # the button raises: 77 re-raises a steal from the big blind
    state = play(State(deal(9, {2: "7h 7d"}), NINE), "f" * 6 + "sf")
    assert state.to_move == 2 and bot.choose(state, 2) not in (FOLD, CALL)
    state = play(State(deal(9, {2: "Kh 4c"}), NINE), "f" * 6 + "sf")
    assert bot.choose(state, 2) == FOLD


def test_hand_reading():
    assert strength(cards("Ah Kd"), cards("9s 5d 2h")) == "high" and not wet(cards("9s 5d 2h"))
    assert wet(cards("9s 8d 7s")) and wet(cards("Ad 4d 3s"))
    assert strength(cards("Ad Td"), cards("Ts 4h 6c")) == "tptk"
    assert strength(cards("3h 3d"), cards("Ad 3s 8h")) == "monster"
    assert strength(cards("9s 9h"), cards("Qd 7s 3h")) == "middle"
    assert strength(cards("Jh 9h"), cards("Th 8c 2h")) == "flush"
    assert strength(cards("Jh 9c"), cards("Th 8c 2d")) == "oesd"
    assert strength(cards("Jh 9c"), cards("Qh 8c 2d")) == "gutshot"
    assert strength(cards("5c 4c"), cards("Kd Kh 9s")) == "air"


def _heads_up_flop(hole: str, board: str) -> State:
    """Button opens, the big blind calls: flop with the big blind to act first."""
    three = DEFAULT_CONFIG
    state = play(State(deal(3, {0: hole}, board), three), "sfc")
    assert state.street == 1 and state.to_move == 2
    return state


def test_cbets_dry_boards_and_gives_up_wet_ones_with_nothing():
    bot = BlackRainTag(bluff_dry=0.0)
    dry = play(_heads_up_flop("Ah Kd", "9s 5d 2h Jc 3c"), "c")
    assert dry.to_move == 0 and bot.choose(dry, 0) not in (FOLD, CALL)
    wet_board = play(_heads_up_flop("Ah Kd", "9s 8d 7s Jc 3c"), "c")
    assert bot.choose(wet_board, 0) == CALL  # check and give up


def test_raises_big_hands_calls_middle_pair_folds_air_facing_a_bet():
    bot = BlackRainTag()
    def facing(hole: str, board: str) -> str:
        state = play(State(deal(3, {2: hole}, board), DEFAULT_CONFIG), "sfc")  # button opens, big blind calls
        state = play(state, "ch")  # big blind checks, button bets half the pot
        assert state.to_move == 2
        return bot.choose(state, 2)
    assert facing("3h 3d", "Ad 3s 8h Kc 2c") not in (FOLD, CALL)
    assert facing("8c 7c", "Kd 8s 2h Jc 3d") == CALL
    assert facing("5c 4d", "Kd 9s 2h Jc 3d") == FOLD


def test_beats_simple_bots_and_is_deterministic():
    bot = BlackRainTag()
    rng = random.Random(1)
    from multiway_cfr.bots import weak_calling_station
    mean, se = match(bot.choose, [weak_calling_station(rng)] * 2, 400, DEFAULT_CONFIG, 3, 0)
    assert mean > 2 * se
    state = play(_heads_up_flop("Qh Jd", "9s 5d 2h Jc 3c"), "c")
    assert len({BlackRainTag(seed=4).choose(state, 0) for _ in range(5)}) == 1
