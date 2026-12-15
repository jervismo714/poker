import gzip
import json
import random
from dataclasses import replace

from multiway_cfr.adversaries import Attacker
from multiway_cfr.exploit import Exploiter
from multiway_cfr.game import DEFAULT_CONFIG, Deal, State, initial_state
from multiway_cfr.rules_table import RulesTable, agreement, other_tables, spot_key, table_path

CFG = replace(DEFAULT_CONFIG, players=6)


class FakeRules:
    """Stands in for ``RulesBot``: answers from a function of the key, counts what it is asked."""

    worker_iterations = 300

    def __init__(self, answer):
        self.answer, self.asked = answer, 0

    def headline(self, state, player):
        self.asked += 1
        return self.answer(state, player)


def first_spot(seed=1):
    state = initial_state(random.Random(seed), CFG)
    return state, state.to_move


def test_table_answers_itself_once_the_bot_agreed_often_enough():
    rules = FakeRules(lambda s, p: {"action": "FOLD"})
    table = RulesTable(rules, min_count=3, min_share=0.9)
    state, player = first_spot()
    for _ in range(5):
        assert table.choose(state, player) in ("f", "c")
    assert rules.asked == 3 and table.table_hits == 2 and table.asked == 3


def test_mixed_answers_keep_going_to_the_real_bot():
    flip = iter(["FOLD", "CALL"] * 10)
    rules = FakeRules(lambda s, p: {"action": next(flip)})
    table = RulesTable(rules, min_count=2, min_share=0.9)
    state, player = first_spot()
    for _ in range(6):
        table.choose(state, player)
    assert rules.asked == 6 and table.table_hits == 0


def test_preflop_key_is_the_hand_class_not_the_suits():
    state, player = first_spot()
    hole = list(state.deal.hole)
    a, b = hole[player]
    # same ranks, suits moved by one (still suited or still offsuit)
    moved = tuple(((c >> 2) << 2) | ((c & 3) + 1) % 4 for c in (a, b))
    if set(moved) & {c for h in hole for c in h} - {a, b}:
        return  # the moved cards are dealt to someone else in this deal; nothing to compare
    hole[player] = moved
    twin = State(Deal(tuple(hole), state.deal.board), CFG)
    assert spot_key(twin, player) == spot_key(state, player)


def test_save_load_and_other_seats_tables(tmp_path):
    rules = FakeRules(lambda s, p: {"action": "CALL"})
    table = RulesTable(rules, min_count=2)
    state, player = first_spot()
    table.choose(state, player)
    table.choose(state, player)
    table.save(table_path(tmp_path, 1))
    fresh = RulesTable(FakeRules(lambda s, p: {"action": "FOLD"}), min_count=2)
    fresh.load(table_path(tmp_path, 0), other_tables(tmp_path, 0))
    assert fresh.cells == {} and spot_key(state, player) in fresh.sure
    assert fresh.choose(state, player) == "c" and fresh.rules.asked == 0
    assert not fresh._read(tmp_path / "missing.json.gz")


def test_a_table_from_other_settings_is_ignored(tmp_path):
    path = table_path(tmp_path, 0)
    with gzip.open(path, "wt") as f:
        json.dump({"table": 1, "rules": 2, "iterations": 1500, "cells": {"x": {"[\"FOLD\", null, null]": 9}}}, f)
    table = RulesTable(FakeRules(lambda s, p: {"action": "CALL"}))
    table.load(path)
    assert table.cells == {} and table.sure == {}


def test_agreement_counts_covered_spots_by_street():
    rules = FakeRules(lambda s, p: {"action": "CALL"})
    table = RulesTable(rules, min_count=1)
    spots = [first_spot(seed) for seed in range(5)]
    for state, player in spots[:2]:
        table.choose(state, player)
    out = agreement(table, rules, spots)
    assert out["pre"]["spots"] == 5 and out["pre"]["cover"] >= 2 and out["pre"]["agree"] == out["pre"]["cover"]


def test_trainer_with_the_table_plays_hands():
    rules = FakeRules(lambda s, p: {"action": "CALL"})
    table = RulesTable(rules, min_count=2)
    me = Exploiter(CFG, table.choose, table.choose, 0, 1.0, seed=3)
    me.train(3)
    assert table.table_hits > 0 and rules.asked > 0


def test_dcfr_discount_factors_and_resume(tmp_path):
    me = Exploiter(CFG, lambda s, p: s.legal_actions()[0], lambda s, p: s.legal_actions()[0], 0, 0.0, seed=1)
    me.train(5)
    regret, strat = list(me.nodes.regret), list(me.nodes.strat)
    assert me.discount() == (0.5, 0.25)
    assert all(abs(r * 0.5 - x) < 1e-9 for r, x in zip(regret, me.nodes.regret))
    assert all(abs(s * 0.25 - x) < 1e-9 for s, x in zip(strat, me.nodes.strat))
    keep_regret, keep_strat = me.discount()
    assert abs(keep_regret - 2 ** 1.5 / (2 ** 1.5 + 1)) < 1e-12 and abs(keep_strat - (2 / 3) ** 2) < 1e-12
    me.save(tmp_path / "s.pkl")
    again = Exploiter(CFG, me.rules, me.field, 0, 0.0, seed=1)
    again.load(tmp_path / "s.pkl")
    assert again.discounts == 2
    assert Attacker(CFG, me.rules).discounts == 0


def test_merge_adds_up_the_seats_tables(tmp_path):
    from multiway_cfr.rules_table import main

    state, player = first_spot()
    for seat in (0, 1):
        table = RulesTable(FakeRules(lambda s, p: {"action": "CALL"}), min_count=2)
        for _ in range(3):
            table.choose(state, player)
        table.save(table_path(tmp_path, seat))
    out = tmp_path / "merged.json.gz"
    main(["merge", "--workdir", str(tmp_path), "--out", str(out)])
    merged = RulesTable(FakeRules(lambda s, p: {"action": "FOLD"}))
    assert sum(merged._read(out)[spot_key(state, player)].values()) == 4  # 2 asked per seat, then answered itself
