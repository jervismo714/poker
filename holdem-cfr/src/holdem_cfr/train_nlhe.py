"""Train the abstracted Hold'em strategy with external-sampling MCCFR.

    python -m holdem_cfr.train_nlhe --minutes 20 --out strategy.pkl
"""

from __future__ import annotations

import argparse
import pickle
import random
import time
from pathlib import Path

from .games.nlhe import initial_state
from .mccfr import ExternalSamplingMCCFR


def save_strategy(solver: ExternalSamplingMCCFR, path: Path) -> None:
    with path.open("wb") as f:
        pickle.dump(solver.average_strategy(), f, protocol=pickle.HIGHEST_PROTOCOL)


def load_strategy(path: Path) -> dict[str, list[float]]:
    with path.open("rb") as f:
        return pickle.load(f)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=float, default=10.0)
    parser.add_argument("--out", type=Path, default=Path("strategy.pkl"))
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--checkpoint-every", type=float, default=5.0, help="minutes")
    args = parser.parse_args()

    deal_rng = random.Random(args.seed)
    solver = ExternalSamplingMCCFR(lambda: initial_state(deal_rng), seed=args.seed)
    start = last_save = time.time()
    while time.time() - start < args.minutes * 60:
        solver.train(500)
        if time.time() - last_save > args.checkpoint_every * 60:
            save_strategy(solver, args.out)
            last_save = time.time()
        elapsed = time.time() - start
        print(f"\r{elapsed / 60:5.1f} min  {solver.iteration:>9,} iters  "
              f"{len(solver.nodes):>10,} infosets", end="", flush=True)
    save_strategy(solver, args.out)
    print(f"\nsaved {len(solver.nodes):,} infosets to {args.out}")


if __name__ == "__main__":
    main()
