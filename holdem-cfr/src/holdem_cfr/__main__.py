"""Train Leduc poker with external-sampling MCCFR and report exploitability."""

from __future__ import annotations

import argparse

from .best_response import exploitability
from .games.leduc import initial_state
from .mccfr import ExternalSamplingMCCFR


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=100_000)
    parser.add_argument("--report-every", type=int, default=20_000)
    args = parser.parse_args()

    solver = ExternalSamplingMCCFR(initial_state)
    done = 0
    while done < args.iterations:
        step = min(args.report_every, args.iterations - done)
        solver.train(step)
        done += step
        expl = exploitability(initial_state, solver.average_strategy())
        print(f"iter {done:>9,}  infosets {len(solver.nodes):>4}  exploitability {expl:.4f}")


if __name__ == "__main__":
    main()
