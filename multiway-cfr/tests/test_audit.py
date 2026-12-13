import random
from dataclasses import replace

from multiway_cfr import audit
from multiway_cfr.blackrain import BlackRainTag
from multiway_cfr.botstats import always_raise
from multiway_cfr.game import CALL, DEFAULT_CONFIG, FOLD, Deal, State
from multiway_cfr.hybrid import gains_adjusted
from multiway_cfr.styles import CounterTag, LooseAggressive

CFG3 = replace(DEFAULT_CONFIG, players=3)


def test_uncalled_chips_go_back_and_a_hand_nets_to_zero():
    deal = Deal.random(random.Random(1), 3)
    state = State(deal, CFG3)
    raise_action = next(a for a in state.legal_actions() if a not in (FOLD, CALL))
    state = state.apply(raise_action).apply(FOLD).apply(FOLD)  # the button raises, both blinds fold
    assert state.is_terminal()
    utilities = [state.utility(p) for p in range(3)]
    bb = CFG3.big_blind
    assert utilities == [bb + bb // 2, -(bb // 2), -bb]  # the raise beyond the big blind comes back
    assert sum(utilities) == 0


def test_audit_adds_up_to_the_scorers_number_on_the_same_deals():
    bot = audit.Owned({}, {}, CFG3, CFG3, None)
    table = BlackRainTag(seed=7).choose
    records = audit.replays(bot, table, CFG3, 25, 1001, equity=8, luck=8)  # every replay is checked to net zero
    raw, adjusted = gains_adjusted(audit.Owned({}, {}, CFG3, CFG3, None).choose, table, CFG3, 25, 1001, 8, 8)
    rep = audit.report(records, 3)
    assert abs(rep["mean"] - sum(adjusted) / len(adjusted) * 100) < 0.006  # rounded to cents
    assert abs(rep["check_total"] - rep["mean"]) < 0.011
    assert abs(audit.report(records, 3, "gain")["mean"] - sum(raw) / len(raw) * 100) < 0.006
    assert abs(sum(p["bb100"] for p in rep["by_seat"].values()) - rep["mean"]) < 0.03
    assert abs(sum(p["bb100"] for p in rep["by_owner"].values()) - rep["mean"]) < 0.03
    assert set(rep["by_seat"]) == {"BTN", "SB", "BB"}
    assert "no-row fallback in it" in rep["by_owner"]  # an empty champion plays every spot by the equity fallback


def test_a_rule_table_scores_exactly_zero_against_itself():
    for players in (3, 6):
        cfg = replace(DEFAULT_CONFIG, players=players)
        for table in (BlackRainTag(seed=7).choose, LooseAggressive(seed=7).choose, CounterTag(seed=7).choose):
            assert audit.identity(table, cfg, 6, 1000, equity=8, luck=8) == 0


def test_learned_rows_are_credited_to_the_learned_owner():
    state = State(Deal.random(random.Random(4), 3), CFG3)
    row = [0.0] * len(state.legal_actions())
    row[0] = 1.0
    bot = audit.Owned({state.infoset(0): row}, {}, CFG3, CFG3, None)
    assert bot.choose(state, 0) == state.legal_actions()[0]
    assert bot.owners == ["learned"]


def test_positions_follow_the_engines_seats():
    assert [audit.position(3, s) for s in range(3)] == ["BTN", "SB", "BB"]
    assert [audit.position(9, s) for s in range(9)] == ["BTN", "SB", "BB", "UTG", "UTG+1", "UTG+2", "UTG+3", "HJ", "CO"]
    assert audit.position(6, 3) == "UTG" and audit.position(6, 5) == "CO"


def _opener_facing_blind_threebet(bot, size: str, hands: int = 3000) -> tuple[float, float]:
    """(share of button opens that continue, share that 4-bet) against a small or large big-blind re-raise."""
    rng = random.Random(9)
    opens = cont = four = 0
    for _ in range(hands):
        state = State(Deal.random(rng, 3), CFG3)
        if bot(state, 0) in (FOLD, CALL):
            continue
        state = state.apply(bot(state, 0)).apply(FOLD)
        state = state.apply("s" if size == "small" else "l")  # half pot (about 6bb) or 1.5 pots (about 13bb)
        opens += 1
        answer = bot(state, 0)
        cont += answer != FOLD
        four += answer not in (FOLD, CALL)
    return cont / opens, four / opens


def test_counter_tag_fights_back_against_blind_threebets_and_is_the_tag_elsewhere():
    tag, counter = BlackRainTag(seed=7).choose, CounterTag(seed=7).choose
    tag_small, _ = _opener_facing_blind_threebet(tag, "small")
    small, small_four = _opener_facing_blind_threebet(counter, "small")
    large, _ = _opener_facing_blind_threebet(counter, "large")
    assert tag_small < 0.5 < large < small
    assert 0.7 < small <= 0.85 and 0.15 < small_four < 0.3
    rng = random.Random(2)
    for _ in range(300):  # unopened and facing one raise it is the TAG
        state = State(Deal.random(rng, 3), CFG3)
        while not state.is_terminal() and state.raises < 2:
            assert counter(state, state.to_move) == tag(state, state.to_move)
            state = state.apply(always_raise(state, state.to_move) if state.raises == 0 else tag(state, state.to_move))
