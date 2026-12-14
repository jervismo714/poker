import random
from dataclasses import replace

from multiway_cfr.blackrain import BlackRainTag
from multiway_cfr.game import CALL, DEFAULT_CONFIG, FOLD, Deal, State, initial_state
from multiway_cfr.styles import STYLES, AggroStation, CallingStation, LooseAggressive, Nit, Population


def _preflop_rates(bot, players: int, hands: int = 400) -> tuple[float, float]:
    cfg = replace(DEFAULT_CONFIG, players=players)
    rng = random.Random(3)
    vpip = pfr = 0
    for _ in range(hands):
        state = initial_state(rng, cfg)
        entered, raised = [False] * players, [False] * players
        while not state.is_terminal() and state.street == 0:
            p = state.to_move
            action = bot(state, p)
            assert action in state.legal_actions()
            to_call = state.top - state.bets[p]
            entered[p] |= action not in (FOLD, CALL) or (action == CALL and to_call > 0)
            raised[p] |= action not in (FOLD, CALL)
            state = state.apply(action)
        vpip += sum(entered)
        pfr += sum(raised)
    return vpip / (hands * players), pfr / (hands * players)


def test_styles_differ_the_way_their_names_say():
    tag, lag, nit, station = (_preflop_rates(cls(seed=1), 9) for cls in (BlackRainTag, LooseAggressive, Nit, CallingStation))
    assert nit[0] < tag[0] < lag[0] < station[0]  # how many hands they play
    assert station[1] < nit[1] < tag[1] < lag[1]  # how often they raise
    assert station[0] > 3 * station[1]  # a station mostly limps and calls


def test_every_style_plays_whole_hands_with_legal_actions_and_repeats_itself():
    for players in (3, 7, 9):
        cfg = replace(DEFAULT_CONFIG, players=players)
        for name, cls in STYLES.items():
            bot = cls(seed=2)
            rng = random.Random(players)
            for _ in range(30):
                state = initial_state(rng, cfg)
                while not state.is_terminal():
                    action = bot(state, state.to_move)
                    assert action in state.legal_actions(), (name, state.history)
                    assert action == cls(seed=2)(state, state.to_move)
                    state = state.apply(action)


def test_station_calls_down_where_the_nit_folds():
    # river spots facing a bet: the station calls every middle pair, the nit folds middle and weak pairs
    cfg = replace(DEFAULT_CONFIG, players=3)
    station, nit = CallingStation(), Nit()
    from multiway_cfr.blackrain import strength

    rng, checked = random.Random(5), 0
    for _ in range(3000):
        state = initial_state(rng, cfg)
        lag = LooseAggressive(seed=9)
        while not state.is_terminal():
            p = state.to_move
            to_call = state.top - state.bets[p]
            if state.street == 3 and to_call > 0 and to_call < cfg.stack - state.invested[p]:
                hand = strength(state.deal.hole[p], state.deal.board)
                if hand == "middle":
                    assert station(state, p) == CALL and nit(state, p) == FOLD
                    checked += 1
                elif hand == "weak":
                    assert nit(state, p) == FOLD
            state = state.apply(lag(state, p))
    assert checked > 5


def test_population_seats_one_style_per_seat_and_keeps_it_for_the_deal():
    pool = Population(seed=4)
    cfg = replace(DEFAULT_CONFIG, players=9)
    deal = Deal.random(random.Random(1), 9)
    state = State(deal, cfg)
    names = [pool.style_of(state, p).name for p in range(9)]
    later = state.apply(state.legal_actions()[0])
    assert names == [pool.style_of(later, p).name for p in range(9)]
    seen = set()
    rng = random.Random(2)
    for _ in range(50):
        s = State(Deal.random(rng, 9), cfg)
        seen |= {pool.style_of(s, p).name for p in range(9)}
    assert seen == set(STYLES)


def test_aggro_station_bets_big_with_nothing_and_rarely_folds():
    from multiway_cfr import playstats

    cfg = replace(DEFAULT_CONFIG, players=3)
    for _ in range(2):  # legal, and the same answer every time (duplicate scoring stays exact)
        rng = random.Random(4)
        for _ in range(40):
            state = initial_state(rng, cfg)
            while not state.is_terminal():
                action = AggroStation(seed=2)(state, state.to_move)
                assert action in state.legal_actions() and action == AggroStation(seed=2)(state, state.to_move)
                state = state.apply(action)
    aggro = playstats.observe(AggroStation(seed=1).choose, BlackRainTag(seed=2).choose, cfg, 1500)
    tag = playstats.observe(BlackRainTag(seed=1).choose, BlackRainTag(seed=2).choose, cfg, 1500)
    assert aggro["fold_to_half_pot"] < tag["fold_to_half_pot"] / 2
    river = aggro["sizing"]["river"]
    assert river["pot"]["bluff"] > 3 * river["half"]["bluff"]  # big bets are the bluffs, small bets the value


def test_shover_opens_with_the_biggest_raise_and_moves_all_in_often():
    from multiway_cfr.game import ALL_IN
    from multiway_cfr.styles import Shover

    cfg = replace(DEFAULT_CONFIG, players=6)
    shoves = 0
    for _ in range(2):  # legal, and the same answer every time (duplicate scoring stays exact)
        rng = random.Random(5)
        for _ in range(60):
            state = initial_state(rng, cfg)
            while not state.is_terminal():
                action = Shover(seed=2)(state, state.to_move)
                assert action in state.legal_actions() and action == Shover(seed=2)(state, state.to_move)
                shoves += action == ALL_IN
                if state.street == 0 and state.raises == 0 and action not in (FOLD, CALL):
                    assert action == "l"  # always the biggest open
                state = state.apply(action)
    assert shoves > 20
