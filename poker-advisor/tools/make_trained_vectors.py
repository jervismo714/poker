"""Regenerate tests/fixtures/trained-vectors.json and trained-small.mwb.gz from the Python engine.

    pip install -e ../multiway-cfr && python3 tools/make_trained_vectors.py

The JS port in src/trained.js must agree with these: card buckets, legal actions and raise
targets along random hands, and a tiny exported blueprint to round-trip through the loader.
"""
import gzip
import json
import random
from pathlib import Path

from multiway_cfr import abstraction, export
from multiway_cfr.cards import evaluate, parse_card
from multiway_cfr.abstraction import postflop_bucket, preflop_bucket
from multiway_cfr.game import DEFAULT_CONFIG, Deal, State

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
BOARD_SIZES = (0, 3, 4, 5)


def bucket_vectors(rng: random.Random, count: int) -> list[dict]:
    rows = []
    for i in range(count):
        n = BOARD_SIZES[i % 4]
        cards = rng.sample(range(52), 2 + n)
        hole, board = (cards[0], cards[1]), tuple(cards[2:])
        bucket = preflop_bucket(hole) if n == 0 else postflop_bucket(hole, board)
        rows.append({"hole": list(hole), "board": list(board), "bucket": bucket})
    return rows


# Named spots where the buckets are easiest to get wrong: (hole, board) as card text.
EDGE_SPOTS = {
    "four-flush board, hole card of the suit": ("Ah 2c", "Kh 9h 5h 2d"),
    "four-flush board, no hole card of the suit": ("Ac 2c", "Kh 9h 5h 2h"),
    "flush draw on the flop": ("Ah 2c", "Kh 9h 5d"),
    "made flush on the turn": ("Ah 2h", "Kh 9h 5h 2d"),
    "made flush on the river": ("Ah 3c", "Kh 9h 5h 2h Qh"),
    "wheel draw": ("Ac 2d", "3h 4s Kc"),
    "made wheel": ("Ac 2d", "3h 4s 5c"),
    "broadway draw": ("Ac Kd", "Qh Js 2c"),
    "gutshot with both hole cards used": ("9c Td", "Jh Qs 2c"),
    "open-ended on the turn": ("8c 9d", "Th Js 2c 3d"),
    "river board plays, hole cards irrelevant": ("2c 3d", "Ah Kh Qh Jh Th"),
    "river board plays (broadway), kicker tie": ("2c 3d", "Ah Kd Qc Js Th"),
    "paired monotone flop": ("Ac Kd", "9h 9d 5h"),
    "paired board, trips": ("9c 2d", "9h 9d 5h"),
    "full house on the flop": ("9c 5d", "9h 9d 5h"),
    "quads on the turn": ("9c 9s", "9h 9d 5h 2c"),
    "straight flush draw": ("8h 9h", "Th Jh 2c"),
    "preflop pair, suited, offsuit": ("Ac Ad", ""),
    "preflop suited connector": ("7h 8h", ""),
    "preflop offsuit king-ten": ("Kc Td", ""),
}


def edge_vectors() -> list[dict]:
    rows = []
    for name, (hole_text, board_text) in EDGE_SPOTS.items():
        hole = tuple(parse_card(t) for t in hole_text.split())
        board = tuple(parse_card(t) for t in board_text.split())
        bucket = preflop_bucket(hole) if not board else postflop_bucket(hole, board)
        rows.append({"name": name, "hole": list(hole), "board": list(board), "bucket": bucket})
    return rows


def score_vectors(rng: random.Random, count: int) -> list[dict]:
    """Random 5-7 card hands with the Python score; JS must order any pair the same way."""
    return [{"cards": cards, "score": evaluate(cards)}
            for cards in (rng.sample(range(52), rng.choice((5, 6, 7))) for _ in range(count))]


def playthrough(rng: random.Random) -> tuple[list[dict], State]:
    state = State(Deal.random(rng, 3), DEFAULT_CONFIG)
    steps = []
    while not state.is_terminal():
        actions = state.legal_actions()
        choice = rng.choice(actions)
        steps.append({"toMove": state.to_move, "street": state.street, "history": state.history,
                      "legal": actions, "targets": state.raise_targets(), "bets": list(state.bets),
                      "choice": choice})
        state = state.apply(choice)
    return steps, state


def main() -> None:
    rng = random.Random(7)
    OUT.mkdir(parents=True, exist_ok=True)
    games, strategy = [], {}
    for _ in range(300):
        steps, _ = playthrough(rng)
        games.append(steps)
    vectors = {"abstraction": abstraction.signature(), "buckets": bucket_vectors(rng, 400),
               "edge": edge_vectors(), "scores": score_vectors(rng, 3000), "games": games}
    (OUT / "trained-vectors.json").write_text(json.dumps(vectors, separators=(",", ":")))

    # A small blueprint: random mixes for every seat/history met by the first games, bucket 0-5.
    for steps in games[:40]:
        for step in steps:
            for bucket in range(6):
                weights = [rng.random() + 0.05 for _ in step["legal"]]
                total = sum(weights)
                strategy[f"{step['toMove']}:{bucket}:{step['history']}"] = [w / total for w in weights]
    payload = export.pack(strategy, DEFAULT_CONFIG, iterations=1234)
    (OUT / "trained-small.mwb.gz").write_bytes(gzip.compress(payload, compresslevel=9, mtime=0))
    (OUT / "trained-small-strategy.json").write_text(json.dumps(strategy, separators=(",", ":")))
    print(len(vectors["games"]), "games;", len(strategy), "infosets;", len(payload), "bytes raw")


if __name__ == "__main__":
    main()
