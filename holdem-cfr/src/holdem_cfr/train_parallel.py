"""Parallel MCCFR training by periodic delta merging.

Each round the parent forks ``workers`` processes that share the current tables
copy-on-write. Every worker trains independently for ``round_seconds`` and
returns how much it changed each information set; the parent sums the deltas
(flooring regrets at zero) and starts the next round. This is an approximation
of sequential training, but converges well because rounds are short.

    python -m holdem_cfr.train_parallel --minutes 40 --workers 4 --out strategy_v2.pkl
"""

from __future__ import annotations

import argparse
import multiprocessing as mp
import random
import time
from pathlib import Path

from .games import abstraction
from .games.nlhe import initial_state
from .mccfr import ExternalSamplingMCCFR, Node
from .train_nlhe import save_strategy

_SOLVER: ExternalSamplingMCCFR | None = None


def _work(args: tuple[int, float]):
    seed, seconds = args
    solver = _SOLVER
    rng = random.Random(seed)
    solver.rng = random.Random(seed)
    solver.root = lambda: initial_state(rng)
    solver.touched = {}
    start, done = time.time(), 0
    while time.time() - start < seconds:
        solver.train(100)
        done += 100
    delta = {}
    for key, (r0, s0) in solver.touched.items():
        node = solver.nodes[key]
        delta[key] = ([a - b for a, b in zip(node.regret_sum, r0)],
                      [a - b for a, b in zip(node.strategy_sum, s0)])
    return done, delta


def merge(solver: ExternalSamplingMCCFR, results) -> None:
    for _, delta in results:
        for key, (dr, ds) in delta.items():
            node = solver.nodes.get(key)
            if node is None:
                node = solver.nodes[key] = Node(len(dr))
            node.regret_sum = [a + b for a, b in zip(node.regret_sum, dr)]
            node.strategy_sum = [a + b for a, b in zip(node.strategy_sum, ds)]
    for node in solver.nodes.values():
        node.regret_sum = [r if r > 0.0 else 0.0 for r in node.regret_sum]


def main() -> None:
    global _SOLVER
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=float, default=30.0)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--round-seconds", type=float, default=60.0)
    parser.add_argument("--out", type=Path, default=Path("strategy_v2.pkl"))
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--max-infosets", type=int, default=2_500_000)
    args = parser.parse_args()

    for n in (3, 4, 5):  # build bucket tables once so forked workers inherit them
        abstraction._ehs_cutoffs(n)
    solver = _SOLVER = ExternalSamplingMCCFR(lambda: None, seed=args.seed)
    ctx = mp.get_context("fork")
    start, total, rnd = time.time(), 0, 0
    while time.time() - start < args.minutes * 60:
        rnd += 1
        jobs = [(args.seed * 100_003 + rnd * 101 + w, args.round_seconds) for w in range(args.workers)]
        with ctx.Pool(args.workers) as pool:
            results = pool.map(_work, jobs)
        merge(solver, results)
        per_worker = max(n for n, _ in results)
        solver.iteration += per_worker
        total += sum(n for n, _ in results)
        print(f"{(time.time() - start) / 60:5.1f} min  {total:>10,} iters  "
              f"{len(solver.nodes):>10,} infosets", flush=True)
        if len(solver.nodes) > args.max_infosets:
            print("infoset limit reached; stopping to stay within memory")
            break
        if rnd % 5 == 0:
            save_strategy(solver, args.out)
    save_strategy(solver, args.out)
    print(f"saved {len(solver.nodes):,} infosets to {args.out}")


if __name__ == "__main__":
    main()
