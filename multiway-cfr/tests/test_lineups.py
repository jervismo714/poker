import random
from types import SimpleNamespace

from multiway_cfr import exploit, styles
from multiway_cfr.game import Deal


def _deals(count, seed=321):
    rng = random.Random(seed)
    for _ in range(count):
        cards = rng.sample(range(52), 17)
        hole = tuple((cards[2 * i], cards[2 * i + 1]) for i in range(6))
        yield SimpleNamespace(deal=Deal(hole, tuple(cards[12:])))


def _lineups(choose, members):
    seen = set()
    for state in _deals(10_000):
        seen.add(tuple(choose(state, seat) for seat in range(6)))
    return len(seen)


def test_population_lineups_cover_the_table_without_the_legacy_hash():
    old = styles.Population(seed=11, legacy=True)
    new = styles.Population(seed=11, legacy=False)
    assert _lineups(lambda s, p: id(old.style_of(s, p)), 4) < 100  # 28 in the review
    assert _lineups(lambda s, p: id(new.style_of(s, p)), 4) > 3000  # of 4,096


def test_league_lineups_cover_the_table_without_the_legacy_hash():
    members = [lambda state, player, i=i: i for i in range(2)]
    old = exploit.League(members, seed=5, legacy=True)
    new = exploit.League(members, seed=5, legacy=False)
    assert _lineups(old.choose, 2) <= 16  # 12 of 64 in the review
    assert _lineups(new.choose, 2) == 64


def test_the_legacy_hash_is_the_default():
    assert styles.LEGACY_LINEUPS
    key = b"11|0|x"
    assert styles.pick(key, 4) == styles.pick(key, 4, legacy=True)
