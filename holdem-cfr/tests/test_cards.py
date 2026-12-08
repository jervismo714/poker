import itertools
import random

from holdem_cfr.games.cards import evaluate, parse_card


def hand(text):
    return [parse_card(t) for t in text.split()]


def category(text):
    return evaluate(hand(text)) >> 20


def test_categories():
    assert category("As Ks Qs Js Ts 2c 3d") == 8
    assert category("9s 9h 9d 9c Ac 2c 3d") == 7
    assert category("Ks Kh Kd 2c 2d 3c 4c") == 6
    assert category("2h 9h 4h 5h Kh 9c 3d") == 5
    assert category("Ah 2d 3c 4h 5s 9c Kd") == 4
    assert category("7h 7d 7c 4h 5s 9c Kd") == 3
    assert category("2h 2d 3c 3h 4s 4c Kd") == 2
    assert category("2h 2d 3c 8h 4s 9c Kd") == 1
    assert category("2h 7d 3c 8h 4s 9c Kd") == 0


def test_ordering():
    wheel = evaluate(hand("Ah 2d 3c 4h 5s 9c Kd"))
    six_high = evaluate(hand("6h 2d 3c 4h 5s 9c Kd"))
    assert six_high > wheel
    assert evaluate(hand("Ah Ad 3c 4h 8s 9c Kd")) > evaluate(hand("Kh Kd 3c 4h 8s 9c Qd"))


def test_seven_card_is_best_of_five_card_subsets():
    rng = random.Random(7)
    for _ in range(300):
        cards = rng.sample(range(52), 7)
        best = max(evaluate(list(c)) for c in itertools.combinations(cards, 5))
        assert evaluate(cards) == best


def test_short_boards_do_not_crash():
    assert evaluate(hand("Ah Ad Kc Ks")) >> 20 == 2
    assert evaluate(hand("Ah Ad Ac As")) >> 20 == 7
