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
import random
import time
from dataclasses import asdict
from pathlib import Path

from . import abstraction, checkpoint, safe_pickle
from .game import BET_SIZES, Config, initial_state, size_menu, sized_config
from .bots import exploit_bots
from .league import POLICIES, League, Scripted
from .mccfr import MCCFR
from .merge import table_fingerprint
from .table import Changes
from .warm_start import FALLBACK_STRENGTH, REGRET_SCALE, STRATEGY_SUM_SCALE, EVPrior

_SOLVER: MCCFR | None = None
_CFG: Config | None = None


def _work(args: tuple[int, float]):
    seed, seconds = args
    solver = _SOLVER
    rng = random.Random(seed)
    solver.rng = random.Random(seed ^ 0x9E3779B9)
    solver.root = lambda: initial_state(rng, _CFG)
    solver.changes = Changes(solver.nodes)
    start, done = time.time(), 0
    while time.time() - start < seconds:
        solver.train(50)
        done += 50
    stats = solver.league.export_pending() if solver.league else {}
    return done, solver.changes.export(solver.nodes), stats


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
    table = solver.nodes
    touched: list[int] = []
    for _, delta, _ in results:
        touched += table.apply_delta(delta)
    table.floor_regrets(touched)  # only touched infosets can have gone negative


def save_checkpoint(solver: MCCFR, cfg: Config, path: Path, base_fp: str | None = None,
                    packed: bool = False) -> None:
    """Full training state (regrets + strategy sums) so training can resume.

    ``base_fp`` is the fingerprint of the shared checkpoint this run started from; the
    merge tool uses it to catch work that descends from a stale base. The extra keys
    are ignored by older readers. The default file layout is the one every earlier version reads;
    ``packed=True`` writes the smaller, faster layout that only this version and later can read.
    """
    head = {"cfg": asdict(cfg), "iteration": solver.iteration, "abstraction": abstraction.signature()}
    if base_fp is not None:
        head["base_fp"] = base_fp
    (checkpoint.write_packed if packed else checkpoint.write_legacy)(head, solver.nodes, path)


def read_checkpoint(path: Path) -> dict:
    """The checkpoint as a plain dict with legacy ``nodes`` (either file layout)."""
    return checkpoint.expand(checkpoint.read_state(path))


def _config(raw: dict) -> Config:
    return Config(**{k: tuple(tuple(x) if isinstance(x, list) else x for x in v) if isinstance(v, (list, tuple)) else v
                     for k, v in raw.items()})


def load_checkpoint(path: Path) -> tuple[dict, int, Config]:
    state = read_checkpoint(path)
    return state["nodes"], state["iteration"], _config(state["cfg"])


def save_strategy(solver: MCCFR, cfg: Config, path: Path) -> None:
    """Average strategy only (what agents need); much smaller than a checkpoint."""
    table = solver.nodes
    probs = ((key, [round(p, 4) for p in avg]) for key, avg in table.iter_average_strategies())
    head = {"cfg": asdict(cfg), "abstraction": abstraction.signature()}
    checkpoint.write_dict_stream(head, "strategy", probs, path)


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
    parser.add_argument("--packed-checkpoint", action="store_true",
                        help="write the compact checkpoint layout (about 10x smaller and faster to load, "
                             "but only this version of the code can read it); shared cotrain runs need the default")
    parser.add_argument("--warm-start", type=Path, default=None,
                        help="EV prior from poker-advisor/tools/ev-prior.js: new infosets start at the rules + EV "
                             "model's choice instead of uniform (not used when resuming existing infosets)")
    parser.add_argument("--prior-regret", type=float, default=REGRET_SCALE, help="chips of regret given to the prior")
    parser.add_argument("--prior-strategy", type=float, default=STRATEGY_SUM_SCALE,
                        help="visits' worth of average-strategy weight given to the prior")
    parser.add_argument("--prior-fallback", type=float, default=FALLBACK_STRENGTH,
                        help="strength (0-1) of the equity rule for spots the EV prior lacks; 0 = those start uniform")
    parser.add_argument("--league", type=int, default=0, metavar="K",
                        help="rotating-opponent league: opponents are drawn from the rules + EV anchor (needs "
                             "--warm-start) and the last K snapshots of this run instead of always being the "
                             "learner; 0 = plain self-play (see docs/league.md)")
    parser.add_argument("--league-policy", choices=POLICIES, default="round-robin",
                        help="how a pool member is picked: cycle through the pool, or favour the member the "
                             "learner does worst against")
    parser.add_argument("--league-self-share", type=float, default=None,
                        help="share of traversals that stay plain self-play (the average strategy only learns from "
                             "those); default 0.5, or 0.3 with --league-exploit")
    parser.add_argument("--league-scripted-share", type=float, default=0.5,
                        help="with --league-exploit: share of traversals whose opponents are scripted personas")
    parser.add_argument("--league-snapshot-rounds", type=int, default=5,
                        help="take a snapshot of the table every this many merge rounds")
    parser.add_argument("--league-no-anchor", action="store_true", help="snapshots only, no rules + EV anchor")
    parser.add_argument("--league-exploit", action="store_true",
                        help="add scripted station, nit and maniac opponents to the league pool, so value bets "
                             "against callers and folds against nits are learned instead of washed out")
    parser.add_argument("--bet-sizes", choices=sorted(BET_SIZES), default="default",
                        help="bet-size menu: default (half pot, pot after the flop) or wide (a third, two thirds, pot, "
                             "one and a half pots); a new menu is a new game, so it needs a fresh --out/--checkpoint")
    parser.add_argument("--max-infosets", type=int, default=3_000_000)
    args = parser.parse_args()

    forking = hasattr(os, "fork")
    if not forking and args.workers > 1:
        raise SystemExit("Parallel workers need os.fork (Linux/macOS/WSL2). On native Windows "
                         "use --workers 1, or run inside WSL2 (see COLLABORATE.md).")
    if args.seed is None:
        args.seed = random.SystemRandom().randrange(1 << 30)
    print(f"seed {args.seed}")
    cfg = _CFG = sized_config(args.players, args.bet_sizes)
    ckpt = args.checkpoint or args.out.with_suffix(".ckpt")
    abstraction.warm_up()  # build bucket tables once so forked workers inherit them
    solver = _SOLVER = MCCFR(lambda: None, cfg.players, seed=args.seed)
    if args.warm_start is not None:
        solver.prior = EVPrior.load(args.warm_start, asdict(cfg), regret_scale=args.prior_regret,
                                    strategy_sum_scale=args.prior_strategy,
                                    fallback_strength=args.prior_fallback)
        print(f"warm start: prior for {len(solver.prior):,} infosets from {args.warm_start}")
    if args.league > 0:
        if solver.prior is None and not args.league_no_anchor:
            raise SystemExit("--league needs --warm-start for the rules + EV anchor (or --league-no-anchor)")
        self_share = args.league_self_share if args.league_self_share is not None else (0.3 if args.league_exploit else 0.5)
        solver.league = League(args.league, args.league_policy, self_share,
                               scripted_share=args.league_scripted_share if args.league_exploit else 0.0,
                               anchor=None if args.league_no_anchor else solver.prior)
        if args.league_exploit:
            solver.league.scripted = [Scripted(name, policy) for name, policy in exploit_bots(random.Random(args.seed)).items()]
        solver.big_blind = cfg.big_blind
    base_fp = None
    if ckpt.exists():
        head, solver.nodes = checkpoint.load_table(ckpt)
        if "cfg" in head and size_menu(head["cfg"]) != size_menu(cfg):
            raise SystemExit(f"{ckpt} was trained with another bet-size menu; resume it with the same --bet-sizes "
                             "or train the new menu into a fresh --out/--checkpoint")
        solver.iteration = head["iteration"]
        # Keep the original root when resuming our own checkpoint after an interruption.
        base_fp = head.get("base_fp") or table_fingerprint(solver.iteration, solver.nodes)
        print(f"resumed from {ckpt}: {solver.iteration:,} iterations, {len(solver.nodes):,} infosets")

    if solver.league is not None and len(solver.nodes):
        solver.league.add_snapshot(solver.nodes, f"it{solver.iteration}")
    ctx = mp.get_context("fork") if forking else None
    start, total, rnd = time.time(), 0, 0
    while time.time() - start < args.minutes * 60:
        rnd += 1
        jobs = [(args.seed * 100_003 + solver.iteration + rnd * 101 + w, args.round_seconds)
                for w in range(args.workers)]
        if ctx is None:  # single in-process worker: the tables are already updated
            done = _train_here(*jobs[0])
            results = [(done, {}, solver.league.export_pending() if solver.league else {})]
        else:
            with ctx.Pool(args.workers) as pool:
                results = pool.map(_work, jobs)
            _merge(solver, results)
        if solver.league is not None:
            solver.league.absorb([r[2] for r in results])
        solver.iteration += max(r[0] for r in results)
        total += sum(r[0] for r in results)
        print(f"{(time.time() - start) / 60:6.1f} min  {total:>10,} iters  "
              f"{len(solver.nodes):>10,} infosets", flush=True)
        if solver.league is not None:
            if rnd % args.league_snapshot_rounds == 0:
                solver.league.add_snapshot(solver.nodes, f"it{solver.iteration}")
            print("       " + solver.league.describe(), flush=True)
        if len(solver.nodes) > args.max_infosets:
            print("infoset limit reached; stopping to stay within memory")
            break
        if rnd % 5 == 0:
            save_checkpoint(solver, cfg, ckpt, base_fp, args.packed_checkpoint)
            save_strategy(solver, cfg, args.out)
    save_checkpoint(solver, cfg, ckpt, base_fp, args.packed_checkpoint)
    save_strategy(solver, cfg, args.out)
    print(f"saved {len(solver.nodes):,} infosets to {args.out}")


if __name__ == "__main__":
    main()
