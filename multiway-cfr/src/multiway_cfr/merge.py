"""Combine checkpoints trained on different machines.

Two machines resume from the same shared checkpoint ``B`` with different seeds and
produce ``A1 = B + d1`` and ``A2 = B + d2``. The combination that is right for
additive accumulators (regret sums, strategy sums) is ``B + d1 + d2``, so ``--base B``
is strongly recommended. Without a base the checkpoints are averaged per
information set instead, which is safe but wastes some of the extra work.

    python -m multiway_cfr.merge mine.ckpt friend.ckpt --base shared.ckpt --out merged.ckpt
    python -m multiway_cfr.merge --info merged.ckpt

Only the checkpoint format already written by ``train.py`` is read and written.
Inputs are never modified; the output is written atomically.
"""

from __future__ import annotations

import argparse
import pickle
from pathlib import Path

_TOL = 1e-6


class MergeError(ValueError):
    """The checkpoints cannot be combined safely."""


def _plain(value):
    """Tuples and lists compare equal (checkpoints may have been round-tripped)."""
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return value


def load_raw(path: Path) -> dict:
    state = pickle.loads(Path(path).read_bytes())
    missing = {"cfg", "iteration", "nodes"} - set(state)
    if missing:
        raise MergeError(f"{path} is not a training checkpoint (missing {sorted(missing)}); "
                         "strategy .pkl files cannot be merged, use the .ckpt files")
    return state


def describe(state: dict) -> str:
    cfg = state["cfg"]
    return (f"{cfg['players']} players, {state['iteration']:,} iterations, "
            f"{len(state['nodes']):,} infosets, abstraction {state.get('abstraction', 'unrecorded')}")


def check_compatible(reference: dict, other: dict, name: str) -> None:
    if _plain(reference["cfg"]) != _plain(other["cfg"]):
        raise MergeError(f"{name}: game config differs from the first checkpoint "
                         f"({other['cfg']} vs {reference['cfg']})")
    a, b = reference.get("abstraction"), other.get("abstraction")
    if a is not None and b is not None and a != b:
        raise MergeError(f"{name}: card abstraction differs ({b} vs {a}); infoset keys would not match")


def _zeros(n: int) -> list[float]:
    return [0.0] * n


def merge_with_base(base: dict, others: list[tuple[str, dict]]) -> dict:
    """base + sum over checkpoints of (checkpoint - base)."""
    base_nodes = base["nodes"]
    merged = {k: (list(r), list(s)) for k, (r, s) in base_nodes.items()}
    increments = []
    for name, state in others:
        check_compatible(base, state, name)
        if state["iteration"] < base["iteration"]:
            raise MergeError(f"{name} has fewer iterations than the base: it is not a descendant of it")
        increments.append(state["iteration"] - base["iteration"])
        for key, (reg, strat) in state["nodes"].items():
            old = base_nodes.get(key)
            old_reg, old_strat = old if old is not None else (_zeros(len(reg)), _zeros(len(reg)))
            if len(old_reg) != len(reg) or len(reg) != len(strat):
                raise MergeError(f"{name}: infoset {key!r} has a different action count than the base")
            if any(s < o - _TOL * (1.0 + abs(o)) for s, o in zip(strat, old_strat)):
                raise MergeError(f"{name} is not a descendant of the base checkpoint "
                                 f"(strategy sums shrank at infoset {key!r})")
            target = merged.get(key)
            if target is None:
                target = merged[key] = (_zeros(len(reg)), _zeros(len(reg)))
            tr, ts = target
            for i in range(len(reg)):
                tr[i] += reg[i] - old_reg[i]
                ts[i] += strat[i] - old_strat[i]
    for reg, _ in merged.values():
        for i, r in enumerate(reg):
            if r < 0.0:
                reg[i] = 0.0
    # Linear averaging weights hands by iteration number; parallel work advances it once.
    return {"cfg": base["cfg"], "iteration": base["iteration"] + max(increments, default=0),
            "nodes": merged, **_abstraction_field(base)}


def merge_average(others: list[tuple[str, dict]]) -> dict:
    """Per-infoset mean over the checkpoints that visited it (no common base)."""
    first = others[0][1]
    sums: dict[str, list] = {}
    counts: dict[str, int] = {}
    for name, state in others:
        check_compatible(first, state, name)
        for key, (reg, strat) in state["nodes"].items():
            acc = sums.get(key)
            if acc is None:
                sums[key] = [list(reg), list(strat)]
                counts[key] = 1
                continue
            if len(acc[0]) != len(reg):
                raise MergeError(f"{name}: infoset {key!r} has a different action count")
            for i in range(len(reg)):
                acc[0][i] += reg[i]
                acc[1][i] += strat[i]
            counts[key] += 1
    nodes = {k: ([r / counts[k] for r in acc[0]], [s / counts[k] for s in acc[1]])
             for k, acc in sums.items()}
    return {"cfg": first["cfg"], "iteration": max(s["iteration"] for _, s in others),
            "nodes": nodes, **_abstraction_field(first)}


def _abstraction_field(state: dict) -> dict:
    return {"abstraction": state["abstraction"]} if "abstraction" in state else {}


def merge(paths: list[Path], base_path: Path | None = None) -> dict:
    others = [(str(p), load_raw(p)) for p in paths]
    if base_path is not None:
        return merge_with_base(load_raw(base_path), others)
    return merge_average(others)


def write_checkpoint(state: dict, path: Path) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(pickle.dumps(state, protocol=pickle.HIGHEST_PROTOCOL))
    tmp.replace(path)


def write_strategy(state: dict, path: Path) -> None:
    """Average strategy in the same format as ``train.save_strategy``."""
    def average(strat: list[float]) -> list[float]:
        total = sum(strat)
        return [round(s / total, 4) for s in strat] if total > 0 else [round(1 / len(strat), 4)] * len(strat)

    probs = {k: average(s) for k, (_, s) in state["nodes"].items()}
    path.write_bytes(pickle.dumps({"cfg": state["cfg"], "strategy": probs},
                                  protocol=pickle.HIGHEST_PROTOCOL))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("checkpoints", nargs="*", type=Path, help=".ckpt files to combine")
    parser.add_argument("--base", type=Path, help="the shared checkpoint every input was resumed from")
    parser.add_argument("--out", type=Path, help="merged checkpoint to write")
    parser.add_argument("--strategy-out", type=Path, help="also write the playable strategy .pkl")
    parser.add_argument("--info", action="store_true", help="just describe the given checkpoints")
    args = parser.parse_args()

    if args.info:
        for path in args.checkpoints:
            print(f"{path}: {describe(load_raw(path))}")
        return
    if not args.checkpoints or args.out is None:
        parser.error("give at least one checkpoint and --out (or use --info)")
    if args.out.exists() and args.out in [*args.checkpoints, args.base]:
        parser.error("--out must not overwrite an input")
    if args.base is None and len(args.checkpoints) > 1:
        print("warning: no --base given, averaging instead of adding the new work")
    try:
        merged = merge(args.checkpoints, args.base)
    except MergeError as exc:
        raise SystemExit(f"cannot merge: {exc}")
    write_checkpoint(merged, args.out)
    if args.strategy_out:
        write_strategy(merged, args.strategy_out)
    print(f"wrote {args.out}: {describe(merged)}")


if __name__ == "__main__":
    main()
