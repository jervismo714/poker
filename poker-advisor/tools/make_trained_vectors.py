"""Regenerate tests/fixtures/trained-vectors.json and trained-small.mwb.gz from the Python engine.

    pip install -e ../multiway-cfr && python3 tools/make_trained_vectors.py

The JS port in src/trained.js must agree with these: card buckets, legal actions and raise
targets along random hands, and a tiny exported blueprint to round-trip through the loader.
"""
import gzip
import json
import random
from pathlib import Path

from multiway_cfr import export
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
    vectors = {"buckets": bucket_vectors(rng, 400), "games": games}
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
