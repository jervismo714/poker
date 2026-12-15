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
    widths = [combos(open_range(9, seat)) / 1326 for seat in (3, 6, 8, 0)]  # UTG, LJ, CO, button
    assert widths == sorted(widths) and 0.1 < widths[0] < 0.13 and 0.22 < widths[2] < 0.25 and 0.44 < widths[3] < 0.5
    assert open_range(6, 3) == open_range(9, 6)  # the same seat counted from the button plays the same range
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


def test_three_bets_premiums_but_flats_small_pairs_against_an_early_raise():
    bot = BlackRainTag()
    # UTG (seat 3) raises, everyone folds to the big blind holding 77: call
    state = play(State(deal(9, {2: "7h 7d"}), NINE), "s" + "f" * 7)
    assert state.to_move == 2 and bot.choose(state, 2) == CALL
    state = play(State(deal(9, {2: "Ah Ad"}), NINE), "s" + "f" * 7)
    assert bot.choose(state, 2) not in (FOLD, CALL)
    # the button raises: 77 re-raises a steal from the big blind
    state = play(State(deal(9, {2: "7h 7d"}), NINE), "f" * 6 + "sf")
    assert state.to_move == 2 and bot.choose(state, 2) not in (FOLD, CALL)
    state = play(State(deal(9, {2: "7c 2d"}), NINE), "f" * 6 + "sf")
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
    def facing(hole: str, board: str) -> set[str]:
        state = play(State(deal(3, {2: hole}, board), DEFAULT_CONFIG), "sfc")  # button opens, big blind calls
        state = play(state, "ch")  # big blind checks, button bets half the pot
        assert state.to_move == 2
        return {BlackRainTag(seed=s).choose(state, 2) for s in range(20)}
    assert FOLD not in facing("3h 3d", "Ad 3s 8h Kc 2c") and facing("3h 3d", "Ad 3s 8h Kc 2c") - {CALL}
    assert facing("8c 7c", "Kd 8s 2h Jc 3d") == {CALL}
    assert facing("5c 4d", "Kd 9s 2h Jc 3d") <= {FOLD} | {a for a in "hpa"}  # air folds (or bluff-raises now and then)
    assert FOLD in facing("5c 4d", "Kd 9s 2h Jc 3d")


def test_beats_simple_bots_and_is_deterministic():
    bot = BlackRainTag()
    rng = random.Random(1)
    from multiway_cfr.bots import weak_calling_station
    mean, se = match(bot.choose, [weak_calling_station(rng)] * 2, 400, DEFAULT_CONFIG, 3, 0)
    assert mean > 2 * se
    state = play(_heads_up_flop("Qh Jd", "9s 5d 2h Jc 3c"), "c")
    assert len({BlackRainTag(seed=4).choose(state, 0) for _ in range(5)}) == 1


THREE = replace(DEFAULT_CONFIG, players=3)


def test_steals_and_defends_the_blinds_at_a_short_table():
    bot = BlackRainTag()
    assert 0.44 < combos(open_range(3, 0)) / 1326 < 0.5 and 0.42 < combos(open_range(3, 1)) / 1326 < 0.47
    assert open_range(3, 0) == open_range(9, 0)  # folded to the button is the same spot at any table size
    assert len(blackrain.ORDER) == len(set(blackrain.ORDER)) == 169 and blackrain.ORDER[0] == "AA"
    button = State(deal(3, {0: "Qh 8c"}), THREE)  # 3 players: the button acts first, Q8o is a steal
    assert button.to_move == 0 and bot.choose(button, 0) not in (FOLD, CALL)
    sb = play(State(deal(3, {1: "Kd 5h"}), THREE), "f")  # folded to the small blind
    assert sb.to_move == 1 and bot.choose(sb, 1) not in (FOLD, CALL)
    bb = play(State(deal(3, {2: "Kc 7d"}), THREE), "sf")  # the button steals, the big blind defends K7o
    assert bb.to_move == 2 and bot.choose(bb, 2) == CALL
    bb = play(State(deal(3, {2: "7c 2d"}), THREE), "sf")
    assert bot.choose(bb, 2) == FOLD
    # the button's steal is re-raised by the big blind: A9o calls instead of folding, 72o folds
    reraised = play(State(deal(3, {0: "As 9c"}), THREE), "sfs")
    assert reraised.to_move == 0 and bot.choose(reraised, 0) == CALL
    reraised = play(State(deal(3, {0: "7s 2c"}), THREE), "sfs")
    assert bot.choose(reraised, 0) == FOLD
    # a 9-player early seat keeps the cheat sheet's chart
    assert bot.choose(State(deal(9, {3: "Qh 8c"}), NINE), 3) == FOLD


def test_floats_a_small_flop_bet_and_stabs_when_the_bettor_gives_up():
    bot = BlackRainTag()
    # 3 players: button raises, small blind folds, the big blind (Ah 5c) calls; on 9s 7d 2h it checks, the button bets half
    flop = play(State(deal(3, {2: "Ah 5c"}, "9s 7d 2h Kc 3s"), THREE), "sfc" + "c" + "h")
    assert flop.street == 1 and flop.to_move == 2 and bot.choose(flop, 2) == CALL
    # the big blind bets the flop, the button (55) calls, the big blind checks the turn: the button bets
    spot = play(State(deal(3, {0: "5h 5c"}, "9s 7d 2h Kc 3s"), THREE), "sfc" + "hc" + "c")
    assert spot.street == 2 and spot.to_move == 0 and bot.choose(spot, 0) not in (FOLD, CALL)


def test_an_opener_continues_against_a_re_raise_with_a_share_of_its_range():
    bot = BlackRainTag()
    # 9 players: UTG opens and the button re-raises; QQ continues, ATo (in the opening range) folds
    for hole, wanted in (("Qh Qd", "continue"), ("Ah Tc", FOLD)):
        state = play(State(deal(9, {3: hole}), NINE), "s" + "f" * 5 + "s")
        assert state.to_move == 1
        state = play(state, "ff")
        assert state.to_move == 3
        action = bot.choose(state, 3)
        assert action != FOLD if wanted == "continue" else action == FOLD


def test_raising_every_hand_no_longer_beats_it():
    from multiway_cfr.game import ALL_IN
    from multiway_cfr.hybrid import gains

    def stealer(state, player):  # raise any hand preflop (fold if re-raised), bet the flop once, then give up
        acts = state.legal_actions()
        raises = [label for label, _ in state.raise_targets() if label != ALL_IN and label in acts]
        to_call = state.top - state.bets[player]
        if state.street == 0:
            if raises and player not in blackrain.street_raisers(state)[0]:
                return raises[0]
        elif state.street == 1 and to_call == 0 and raises:
            return raises[0]
        return FOLD if to_call and FOLD in acts else CALL

    tag = BlackRainTag(seed=7).choose
    assert sum(gains(stealer, tag, THREE, 150, 3, equity_samples=20)) < 0


def test_the_big_blind_facing_a_reraise_after_raising_limpers_does_not_crash():
    import random
    from multiway_cfr.game import Config, Deal, State
    from multiway_cfr.blackrain import BlackRainTag
    from multiway_cfr.styles import LooseAggressive as LAG, Nit, CallingStation as Station
    for players in (3, 6, 9):
        cfg = Config(players=players)
        for seed in range(200):
            state = State(Deal.random(random.Random(seed), players), cfg)
            while state.to_move != 2:
                state = state.apply("c")  # everyone limps to the big blind
            if "s" not in state.legal_actions():
                continue
            state = state.apply("s")  # the big blind raises the limpers
            while state.to_move != 2:  # first limper re-raises, the rest fold
                state = state.apply("s" if state.raises == 1 and "s" in state.legal_actions() else "f")
            for bot in (BlackRainTag(seed=1), LAG(seed=1), Nit(seed=1), Station(seed=1)):
                assert bot.choose(state, 2) in state.legal_actions()


def test_the_full_ring_cutoff_folds_k9o_but_short_handed_cutoffs_still_open_it():
    from multiway_cfr.styles import LooseAggressive, Nit
    tag = BlackRainTag(seed=1)
    co9, co7, co4 = 8, 6, 3  # the seat with three players behind it at 9, 7 and 4 seats
    assert "K9o" not in tag.open_range(9, co9) and "QTo" in tag.open_range(9, co9)
    assert "K9o" in tag.open_range(7, co7) and "K9o" in tag.open_range(4, co4)
    assert tag.open_range(9, 0) == tag.open_range(7, 0)  # the button is unchanged
    for style in (LooseAggressive(seed=1), Nit(seed=1)):
        assert style.open_range(9, co9) == style.open_range(7, co7)


def test_monster_on_board_calls_the_nut_flush_on_a_flush_board_a_monster(monkeypatch):
    def cards(text):
        return tuple(parse_card(text[i:i + 2]) for i in range(0, len(text), 2))

    board = cards("2s4s5s8s9s")
    assert strength(cards("AsKd"), board) == "high"  # the old test: same category as the board
    monkeypatch.setattr(blackrain, "MONSTER_ON_BOARD", True)
    assert strength(cards("AsKd"), board) == "monster"
    assert strength(cards("AhKd"), board) == "high"  # plays the board's flush
    assert strength(cards("KhKd"), cards("2s2h2d7c7h")) == "monster"  # a better full house than the board's
    assert strength(cards("AhQd"), cards("KcKh2d2h5s")) != "monster"  # only a kicker: two pair stays two pair
