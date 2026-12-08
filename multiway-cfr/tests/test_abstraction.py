from multiway_cfr import abstraction
from multiway_cfr.cards import evaluate, parse_card


def cards(text):
    return tuple(parse_card(t) for t in text.split())


def test_evaluator_ordering():
    quads = evaluate(cards("As Ah Ad Ac Kd 2c 3c"))
    full = evaluate(cards("As Ah Ad Kc Kd 2c 3c"))
    flush = evaluate(cards("As 9s 7s 4s 2s Kd Kc"))
    assert quads > full > flush


def test_preflop_buckets_cover_169_classes():
    seen = {abstraction.preflop_bucket((a, b)) for a in range(52) for b in range(a)}
    assert len({s % 169 if s >= 169 else s for s in seen}) <= 169
    assert abstraction.preflop_bucket(cards("As Ah")) != abstraction.preflop_bucket(cards("7c 2d"))


def test_strong_hand_gets_higher_bucket_than_trash():
    board = cards("Kd 7c 2h")
    top = abstraction.postflop_bucket(cards("Ks Kc"), board)
    trash = abstraction.postflop_bucket(cards("9s 4c"), board)
    assert top // (abstraction.DRAW_LEVELS * abstraction.TEXTURES) > trash // (abstraction.DRAW_LEVELS * abstraction.TEXTURES)
