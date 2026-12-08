"""Parallel MCCFR training with periodic delta merging, plus strategy (de)serialisation.

Each round the parent forks workers that share the tables copy-on-write; every
worker trains independently for ``--round-seconds`` and reports how much it
changed each information set. The parent sums the deltas (flooring regrets at
zero) and starts the next round. Checkpoints are written and training can resume
from one, so long runs survive interruption.

    python -m multiway_cfr.train --players 3 --minutes 60 --workers 4 --out blueprint3.pkl
"""

from __future__ import annotations

import argparse
import multiprocessing as mp
import os
import pickle
import random
import time
from dataclasses import asdict
from pathlib import Path

from . import abstraction, safe_pickle
from .game import Config, initial_state
from .mccfr import MCCFR, Node
from .merge import fingerprint

_SOLVER: MCCFR | None = None
_CFG: Config | None = None


def _work(args: tuple[int, float]):
    seed, seconds = args
    solver = _SOLVER
    rng = random.Random(seed)
    solver.rng = random.Random(seed ^ 0x9E3779B9)
    solver.root = lambda: initial_state(rng, _CFG)
    solver.touched = {}
    start, done = time.time(), 0
    while time.time() - start < seconds:
        solver.train(50)
        done += 50
    delta = {}
    for key, (r0, s0) in solver.touched.items():
        node = solver.nodes[key]
        delta[key] = ([a - b for a, b in zip(node.regret_sum, r0)],
                      [a - b for a, b in zip(node.strategy_sum, s0)])
    return done, delta


def _train_here(seed: int, seconds: float) -> int:
    """Train in this process (no fork available); returns the iterations done."""
    solver = _SOLVER
    rng = random.Random(seed)
    solver.rng = random.Random(seed ^ 0x9E3779B9)
    solver.root = lambda: initial_state(rng, _CFG)
    start, done = time.time(), 0
    while time.time() - start < seconds:
        solver.train(50)
        done += 50
    return done


def _merge(solver: MCCFR, results) -> None:
    for _, delta in results:
        for key, (dr, ds) in delta.items():
            node = solver.nodes.get(key)
            if node is None:
                node = solver.nodes[key] = Node(len(dr))
            node.regret_sum = [a + b for a, b in zip(node.regret_sum, dr)]
            node.strategy_sum = [a + b for a, b in zip(node.strategy_sum, ds)]
    for node in solver.nodes.values():
        node.regret_sum = [r if r > 0.0 else 0.0 for r in node.regret_sum]


def save_checkpoint(solver: MCCFR, cfg: Config, path: Path, base_fp: str | None = None) -> None:
    """Full training state (regrets + strategy sums) so training can resume.

    ``base_fp`` is the fingerprint of the shared checkpoint this run started from; the
    merge tool uses it to catch work that descends from a stale base. The extra keys
    are ignored by older readers.
    """
    state = {"cfg": asdict(cfg), "iteration": solver.iteration,
             "abstraction": abstraction.signature(),
             "nodes": {k: (n.regret_sum, n.strategy_sum) for k, n in solver.nodes.items()}}
    if base_fp is not None:
        state["base_fp"] = base_fp
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(pickle.dumps(state, protocol=pickle.HIGHEST_PROTOCOL))
    tmp.replace(path)


def read_checkpoint(path: Path) -> dict:
    return safe_pickle.loads(path.read_bytes())


def _config(raw: dict) -> Config:
    return Config(**{k: tuple(tuple(x) if isinstance(x, list) else x for x in v) if isinstance(v, (list, tuple)) else v
                     for k, v in raw.items()})


def load_checkpoint(path: Path) -> tuple[dict, int, Config]:
    state = read_checkpoint(path)
    return state["nodes"], state["iteration"], _config(state["cfg"])


def save_strategy(solver: MCCFR, cfg: Config, path: Path) -> None:
    """Average strategy only (what agents need); much smaller than a checkpoint."""
    probs = {k: [round(p, 4) for p in n.average_strategy()] for k, n in solver.nodes.items()}
    path.write_bytes(pickle.dumps({"cfg": asdict(cfg), "strategy": probs,
                                   "abstraction": abstraction.signature()},
                                  protocol=pickle.HIGHEST_PROTOCOL))


def load_strategy(path: Path) -> tuple[dict[str, list[float]], Config]:
    state = safe_pickle.loads(path.read_bytes())
    return state["strategy"], _config(state["cfg"])


def main() -> None:
    global _SOLVER, _CFG
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--players", type=int, default=3)
    parser.add_argument("--minutes", type=float, default=30.0)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--round-seconds", type=float, default=60.0)
    parser.add_argument("--out", type=Path, default=Path("blueprint.pkl"))
    parser.add_argument("--checkpoint", type=Path, default=None,
                        help="resume from / save to this file (default: <out>.ckpt)")
    parser.add_argument("--seed", type=int, default=None,
                        help="sampling seed; random by default so two machines resuming from the "
                             "same checkpoint never replay identical hands")
    parser.add_argument("--max-infosets", type=int, default=3_000_000)
    args = parser.parse_args()

    forking = hasattr(os, "fork")
    if not forking and args.workers > 1:
        raise SystemExit("Parallel workers need os.fork (Linux/macOS/WSL2). On native Windows "
                         "use --workers 1, or run inside WSL2 (see COLLABORATE.md).")
    if args.seed is None:
        args.seed = random.SystemRandom().randrange(1 << 30)
    print(f"seed {args.seed}")
    cfg = _CFG = Config(players=args.players)
    ckpt = args.checkpoint or args.out.with_suffix(".ckpt")
    abstraction.warm_up()  # build bucket tables once so forked workers inherit them
    solver = _SOLVER = MCCFR(lambda: None, cfg.players, seed=args.seed)
    base_fp = None
    if ckpt.exists():
        state = read_checkpoint(ckpt)  # unpickled once; its tables become the solver's
        nodes, solver.iteration = state["nodes"], state["iteration"]
        # Keep the original root when resuming our own checkpoint after an interruption.
        base_fp = state.get("base_fp") or fingerprint(state["iteration"], nodes)
        del state  # the parent keeps only the live tables
        for key, (reg, strat) in nodes.items():
            node = solver.nodes[key] = Node(len(reg))
            node.regret_sum, node.strategy_sum = reg, strat
        print(f"resumed from {ckpt}: {solver.iteration:,} iterations, {len(solver.nodes):,} infosets")

    ctx = mp.get_context("fork") if forking else None
    start, total, rnd = time.time(), 0, 0
    while time.time() - start < args.minutes * 60:
        rnd += 1
        jobs = [(args.seed * 100_003 + solver.iteration + rnd * 101 + w, args.round_seconds)
                for w in range(args.workers)]
        if ctx is None:  # single in-process worker: the tables are already updated
            done = _train_here(*jobs[0])
            results = [(done, {})]
        else:
            with ctx.Pool(args.workers) as pool:
                results = pool.map(_work, jobs)
            _merge(solver, results)
        solver.iteration += max(n for n, _ in results)
        total += sum(n for n, _ in results)
        print(f"{(time.time() - start) / 60:6.1f} min  {total:>10,} iters  "
              f"{len(solver.nodes):>10,} infosets", flush=True)
        if len(solver.nodes) > args.max_infosets:
            print("infoset limit reached; stopping to stay within memory")
            break
        if rnd % 5 == 0:
            save_checkpoint(solver, cfg, ckpt, base_fp)
            save_strategy(solver, cfg, args.out)
    save_checkpoint(solver, cfg, ckpt, base_fp)
    save_strategy(solver, cfg, args.out)
    print(f"saved {len(solver.nodes):,} infosets to {args.out}")


if __name__ == "__main__":
    main()
