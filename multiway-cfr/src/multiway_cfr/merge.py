"""Combine checkpoints trained on different machines.

Two machines resume from the same shared checkpoint ``B`` with different seeds and
produce ``A1 = B + d1`` and ``A2 = B + d2``. The combination that is right for
additive accumulators (regret sums, strategy sums) is ``B + d1 + d2``, so ``--base B``
is strongly recommended. Without a base the checkpoints are averaged per
information set instead, which is safe but wastes some of the extra work.

    python -m multiway_cfr.merge mine.ckpt friend.ckpt --base shared.ckpt --out merged.ckpt
    python -m multiway_cfr.merge --info merged.ckpt

Memory: by default tables are held in the compact ``NodeTable`` layout (``docs/compact-storage.md``):
about 0.1 GB per million infosets per table held (base, merged, one input), plus a transient loader child
of about 0.8 GB per million while a classic checkpoint is read. ``--classic`` keeps the old dict-based
merge (about 2.5 GB per million), which gives identical results.

Only the checkpoint format already written by ``train.py`` is read and written
(``abstraction`` and ``base_fp`` are optional extra keys that older code ignores).
Inputs are never modified; the output is written atomically.
"""

from __future__ import annotations

import argparse
import hashlib
import math
import pickle
from pathlib import Path

from array import array

from . import checkpoint, safe_pickle
from .table import BUCKET_BITS, MAX_BUCKET, NodeTable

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


_LIMIT = 1e15  # no real regret or strategy sum comes near this


def _flat(value) -> bool:
    """A config value that is a (possibly nested twice) list of plain scalars; no deep nesting."""
    scalar = (int, float, str, bool, type(None))
    return isinstance(value, (list, tuple)) and all(
        isinstance(v, scalar) or (isinstance(v, (list, tuple)) and all(isinstance(w, scalar) for w in v))
        for v in value)


def _validate_head(state, name: str, nodes_ok: bool) -> None:
    if not isinstance(state, dict) or not nodes_ok \
            or not isinstance(state.get("cfg"), dict) or not isinstance(state.get("iteration"), int):
        raise MergeError(f"{name} is not a training checkpoint (wrong structure)")
    if not all(isinstance(v, (int, float, str, bool, type(None))) or _flat(v) for v in state["cfg"].values()):
        raise MergeError(f"{name}: unusual game config")


def validate(state, name: str) -> None:
    """Reject malformed or non-finite checkpoints before they can reach a shared table."""
    _validate_head(state, name, isinstance(state, dict) and isinstance(state.get("nodes"), dict))
    for key, node in state["nodes"].items():
        ok = isinstance(key, str) and isinstance(node, (list, tuple)) and len(node) == 2
        if ok:
            reg, strat = node
            ok = (isinstance(reg, list) and isinstance(strat, list) and len(reg) == len(strat) > 0
                  and all(isinstance(v, (int, float)) and abs(v) < _LIMIT for v in (*reg, *strat)))
        if not ok:
            raise MergeError(f"{name}: infoset {key!r} is malformed or holds a non-finite or absurd value")


def _validate_table(table: NodeTable, name: str) -> None:
    if any(not abs(v) < _LIMIT for buf in (table.regret, table.strat) for v in buf):
        raise MergeError(f"{name}: holds a non-finite or absurd value")


def _load_compact(path: Path) -> dict:
    try:
        head, table = checkpoint.load_table(Path(path))
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise MergeError(f"{path} is not a training checkpoint or is damaged ({exc}); "
                         "strategy .pkl files cannot be merged, use the .ckpt files") from exc
    missing = {"cfg", "iteration"} - set(head)
    if missing:
        raise MergeError(f"{path} is not a training checkpoint (missing {sorted(missing)})")
    state = {**head, "nodes": table}
    _validate_head(state, str(path), True)
    _validate_table(table, str(path))
    return state


def load_raw(path: Path, compact: bool = False) -> dict:
    """The checkpoint as a state dict; ``compact`` keeps ``nodes`` as a ``NodeTable`` instead of a plain dict."""
    if compact:
        return _load_compact(path)
    state = safe_pickle.loads(Path(path).read_bytes())
    if not isinstance(state, dict):
        raise MergeError(f"{path} is not a training checkpoint")
    try:
        checkpoint.expand(state)  # a packed checkpoint becomes the plain dict this module works on
    except (ValueError, KeyError, TypeError, AttributeError, UnicodeDecodeError) as exc:
        raise MergeError(f"{path} is a damaged packed checkpoint: {exc}") from exc
    missing = {"cfg", "iteration", "nodes"} - set(state)
    if missing:
        raise MergeError(f"{path} is not a training checkpoint (missing {sorted(missing)}); "
                         "strategy .pkl files cannot be merged, use the .ckpt files")
    validate(state, str(path))
    return state


def fingerprint(iteration: int, nodes: dict) -> str:
    """Identity of a checkpoint's content (order-independent), used to track lineage."""
    total = math.fsum(math.fsum(strat) for _, strat in nodes.values())
    return hashlib.sha256(f"{iteration}:{len(nodes)}:{total:.6f}".encode()).hexdigest()[:16]


def _node_sums(table: NodeTable):
    off, actions, strat = 0, table.group_actions, table.strat
    for node in table.nodes:
        n = actions[node >> BUCKET_BITS]
        yield math.fsum(strat[off:off + n])
        off += n


def table_fingerprint(iteration: int, table: NodeTable) -> str:
    """``fingerprint`` of a ``NodeTable``, without building the dict."""
    total = math.fsum(_node_sums(table))
    return hashlib.sha256(f"{iteration}:{len(table)}:{total:.6f}".encode()).hexdigest()[:16]


def state_fingerprint(state: dict) -> str:
    if isinstance(state["nodes"], NodeTable):
        return table_fingerprint(state["iteration"], state["nodes"])
    return fingerprint(state["iteration"], state["nodes"])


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


def _not_descendant(name: str) -> MergeError:
    return MergeError(f"{name} is not a descendant of the base checkpoint "
                      "(it is missing some of the base's infosets or has fewer iterations)")


def _check_lineage(base: dict, state: dict, name: str) -> None:
    base_fp = state.get("base_fp")
    # Resumed from this base, or from the same root the base itself descends from.
    if base_fp is not None and base_fp not in (state_fingerprint(base), base.get("base_fp")):
        raise MergeError(f"{name} was trained from a different base than the one given: "
                         "it descends from an older shared checkpoint. Use the checkpoint it "
                         "was resumed from as --base (merging against a stale base counts work twice)")


def _check_descendant(base: dict, state: dict, name: str) -> None:
    """A real descendant keeps every base infoset and never shrinks a strategy sum."""
    if isinstance(base["nodes"], NodeTable):
        return _check_descendant_table(base, state, name)
    base_nodes, nodes = base["nodes"], state["nodes"]
    if state["iteration"] < base["iteration"] or not base_nodes.keys() <= nodes.keys():
        raise _not_descendant(name)
    _check_lineage(base, state, name)
    for key, (_, old_strat) in base_nodes.items():
        strat = nodes[key][1]
        if len(strat) != len(old_strat):
            raise MergeError(f"{name}: infoset {key!r} has a different action count than the base")
        if any(s < o - _TOL * (1.0 + abs(o)) for s, o in zip(strat, old_strat)):
            raise MergeError(f"{name} is not a descendant of the base checkpoint "
                             f"(strategy sums shrank at infoset {key!r})")


def _reject_duplicates(paths: list[Path]) -> None:
    resolved = [Path(p).resolve() for p in paths]
    if len(set(resolved)) != len(resolved):
        raise MergeError("the same checkpoint file was given more than once")


def _map_groups(src: NodeTable, dst: NodeTable, create: bool = False) -> list[int]:
    """The group id in ``dst`` of every group of ``src`` (``-1`` where ``dst`` lacks it, unless ``create``)."""
    out = []
    for gid, name in enumerate(src.group_names):
        found = dst.groups.get(name)
        if found is None and create:
            found = dst._new_group(name, src.group_actions[gid])
        out.append(-1 if found is None else found)
    return out


def _check_actions(src: NodeTable, dst: NodeTable, gmap: list[int], name: str) -> None:
    for gid, other in enumerate(gmap):
        if other >= 0 and src.group_actions[gid] != dst.group_actions[other]:
            raise MergeError(f"{name}: infoset group {src.group_names[gid]!r} has a different action count than the base")


def _check_descendant_table(base: dict, state: dict, name: str) -> None:
    base_nodes, nodes = base["nodes"], state["nodes"]
    if state["iteration"] < base["iteration"] or len(base_nodes) > len(nodes):
        raise _not_descendant(name)
    _check_lineage(base, state, name)
    gmap = _map_groups(base_nodes, nodes)
    found = array("I")
    for node in base_nodes.nodes:
        mapped = gmap[node >> BUCKET_BITS]
        off = nodes._find(mapped << BUCKET_BITS | node & MAX_BUCKET) if mapped >= 0 else -1
        if off < 0:
            raise _not_descendant(name)
        found.append(off)
    _check_actions(base_nodes, nodes, gmap, name)
    off, actions, old, new = 0, base_nodes.group_actions, base_nodes.strat, nodes.strat
    for node, at in zip(base_nodes.nodes, found):
        n = actions[node >> BUCKET_BITS]
        if any(s < o - _TOL * (1.0 + abs(o)) for s, o in zip(new[at:at + n], old[off:off + n])):
            raise MergeError(f"{name} is not a descendant of the base checkpoint "
                             f"(strategy sums shrank at infoset {base_nodes.name_of(node)!r})")
        off += n


def _add_table_increment(merged: NodeTable, base: NodeTable, table: NodeTable, name: str) -> None:
    """``merged += table - base``, node by node, with the same float operations as the dict version."""
    from_base, from_merged = _map_groups(table, base), _map_groups(table, merged)
    _check_actions(table, base, from_base, name)
    _check_actions(table, merged, from_merged, name)  # everything is checked before anything changes
    target = _map_groups(table, merged, create=True)
    t_reg, t_strat, actions = table.regret, table.strat, table.group_actions
    b_reg, b_strat, m_reg, m_strat = base.regret, base.strat, merged.regret, merged.strat
    off = 0
    for node in table.nodes:
        gid, bucket = node >> BUCKET_BITS, node & MAX_BUCKET
        n = actions[gid]
        mapped = from_base[gid]
        at = base._find(mapped << BUCKET_BITS | bucket) if mapped >= 0 else -1
        to = merged._offset(target[gid] << BUCKET_BITS | bucket, n)
        for i in range(n):
            old_reg, old_strat = (b_reg[at + i], b_strat[at + i]) if at >= 0 else (0.0, 0.0)
            m_reg[to + i] += t_reg[off + i] - old_reg
            m_strat[to + i] += t_strat[off + i] - old_strat
        off += n


def add_increments(merged: dict | NodeTable, base: dict, paths: list[Path]) -> list[int]:
    """Add ``checkpoint - base`` for every checkpoint into ``merged`` (in place).

    ``merged`` starts as some table (normally a copy of ``base``) and need not equal
    ``base``: that is how work trained from an older shared checkpoint is carried onto
    a newer one. Inputs are loaded one at a time. Returns each input's iteration gain.
    """
    _reject_duplicates(paths)
    base_nodes = base["nodes"]
    compact = isinstance(base_nodes, NodeTable)
    increments, seen = [], {}
    for path in paths:
        name = str(path)
        state = load_raw(path, compact)
        check_compatible(base, state, name)
        _check_descendant(base, state, name)
        fp = state_fingerprint(state)
        if fp in seen:
            raise MergeError(f"{name} has identical contents to {seen[fp]}: its work would be counted twice")
        seen[fp] = name
        increments.append(state["iteration"] - base["iteration"])
        if compact:
            _add_table_increment(merged, base_nodes, state["nodes"], name)
            del state
            continue
        for key, (reg, strat) in state["nodes"].items():  # check everything before changing anything
            sizes = {len(reg), len(strat)}
            for other in (base_nodes.get(key), merged.get(key)):
                if other is not None:
                    sizes.add(len(other[0]))
            if len(sizes) != 1:
                raise MergeError(f"{name}: infoset {key!r} has a different action count than the base")
        for key, (reg, strat) in state["nodes"].items():
            old = base_nodes.get(key)
            old_reg, old_strat = old if old is not None else (_zeros(len(reg)), _zeros(len(reg)))
            target = merged.get(key)
            if target is None:
                target = merged[key] = (_zeros(len(reg)), _zeros(len(reg)))
            tr, ts = target
            for i in range(len(reg)):
                tr[i] += reg[i] - old_reg[i]
                ts[i] += strat[i] - old_strat[i]
        del state
    return increments


def floor_regrets(nodes: dict | NodeTable) -> None:
    if isinstance(nodes, NodeTable):
        return nodes.floor_regrets()
    for reg, _ in nodes.values():
        for i, r in enumerate(reg):
            if r < 0.0:
                reg[i] = 0.0


def merge_with_base(base: dict, paths: list[Path]) -> dict:
    """base + sum over checkpoints of (checkpoint - base). Inputs are loaded one at a time."""
    merged = base["nodes"].copy() if isinstance(base["nodes"], NodeTable) \
        else {k: (list(r), list(s)) for k, (r, s) in base["nodes"].items()}
    increments = add_increments(merged, base, paths)
    floor_regrets(merged)
    # Linear averaging weights hands by iteration number; parallel work advances it once.
    return {"cfg": base["cfg"], "iteration": base["iteration"] + max(increments, default=0),
            "nodes": merged, **_abstraction_field(base)}


def _merge_average_table(paths: list[Path]) -> dict:
    _reject_duplicates(paths)
    first, iteration, seen = None, 0, {}
    acc, counts = NodeTable(), array("I")  # counts are indexed by an infoset's offset in the buffers
    for path in paths:
        name, state = str(path), load_raw(path, compact=True)
        first = first or state
        check_compatible(first, state, name)
        fp = state_fingerprint(state)
        if fp in seen:
            raise MergeError(f"{name} has identical contents to {seen[fp]}")
        seen[fp] = name
        iteration = max(iteration, state["iteration"])
        table = state["nodes"]
        _check_actions(table, acc, _map_groups(table, acc), name)
        target = _map_groups(table, acc, create=True)
        off = 0
        for node in table.nodes:
            gid = node >> BUCKET_BITS
            n = table.group_actions[gid]
            before = len(acc.nodes)
            to = acc._offset(target[gid] << BUCKET_BITS | node & MAX_BUCKET, n)
            if len(acc.nodes) > before:
                counts.frombytes(bytes(4 * n))
                acc.regret[to:to + n] = table.regret[off:off + n]
                acc.strat[to:to + n] = table.strat[off:off + n]
                counts[to] = 1
            else:
                for i in range(n):
                    acc.regret[to + i] += table.regret[off + i]
                    acc.strat[to + i] += table.strat[off + i]
                counts[to] += 1
            off += n
        del state, table
    off = 0
    for node in acc.nodes:
        n = acc.group_actions[node >> BUCKET_BITS]
        for i in range(off, off + n):
            acc.regret[i] /= counts[off]
            acc.strat[i] /= counts[off]
        off += n
    return {"cfg": first["cfg"], "iteration": iteration, "nodes": acc, **_abstraction_field(first)}


def merge_average(paths: list[Path], compact: bool = False) -> dict:
    """Per-infoset mean over the checkpoints that visited it (no common base)."""
    if compact:
        return _merge_average_table(paths)
    _reject_duplicates(paths)
    first = None
    iteration = 0
    seen: dict[str, str] = {}
    sums: dict[str, list] = {}
    counts: dict[str, int] = {}
    for path in paths:
        name, state = str(path), load_raw(path)
        first = first or state
        check_compatible(first, state, name)
        fp = state_fingerprint(state)
        if fp in seen:
            raise MergeError(f"{name} has identical contents to {seen[fp]}")
        seen[fp] = name
        iteration = max(iteration, state["iteration"])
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
    return {"cfg": first["cfg"], "iteration": iteration, "nodes": nodes, **_abstraction_field(first)}


def _abstraction_field(state: dict) -> dict:
    return {"abstraction": state["abstraction"]} if "abstraction" in state else {}


def merge(paths: list[Path], base_path: Path | None = None, compact: bool = True) -> dict:
    """Merged state; ``compact=False`` is the classic dict-based codepath (same results, far more memory)."""
    if base_path is not None:
        return merge_with_base(load_raw(base_path, compact), paths)
    return merge_average(paths, compact)


def write_checkpoint(state: dict, path: Path, packed: bool = False) -> None:
    """Classic layout (readable by every older version) unless ``packed``; compact tables stream out."""
    table = state["nodes"]
    if isinstance(table, NodeTable):
        head = {k: v for k, v in state.items() if k != "nodes"}
        return (checkpoint.write_packed if packed else checkpoint.write_legacy)(head, table, path)
    if packed:
        raise ValueError("a packed checkpoint needs the compact merge")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(pickle.dumps(state, protocol=pickle.HIGHEST_PROTOCOL))
    tmp.replace(path)


def rounded_average(strat: list[float]) -> list[float]:
    """The playable probabilities of one infoset's strategy sums (4 decimals, uniform when nothing was seen)."""
    total = sum(strat)
    return [round(s / total, 4) for s in strat] if total > 0 else [round(1 / len(strat), 4)] * len(strat)


def _offsets(table: NodeTable):
    off, actions = 0, table.group_actions
    for node in table.nodes:
        n = actions[node >> BUCKET_BITS]
        yield node, off, n
        off += n


def write_strategy(state: dict, path: Path) -> None:
    """Average strategy in the same format as ``train.save_strategy``."""
    if isinstance(state["nodes"], NodeTable):
        table = state["nodes"]
        offsets = _offsets(table)
        rows = ((table.name_of(node), rounded_average(table.strat[off:off + n].tolist())) for node, off, n in offsets)
        return checkpoint.write_dict_stream({"cfg": state["cfg"]}, "strategy", rows, path)
    probs = {k: rounded_average(s) for k, (_, s) in state["nodes"].items()}
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(pickle.dumps({"cfg": state["cfg"], "strategy": probs},
                                 protocol=pickle.HIGHEST_PROTOCOL))
    tmp.replace(path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("checkpoints", nargs="*", type=Path, help=".ckpt files to combine")
    parser.add_argument("--base", type=Path, help="the shared checkpoint every input was resumed from")
    parser.add_argument("--out", type=Path, help="merged checkpoint to write")
    parser.add_argument("--strategy-out", type=Path, help="also write the playable strategy .pkl")
    parser.add_argument("--classic", action="store_true",
                        help="use the old dict-based merge (about 2.5 GB per million infosets; same result)")
    parser.add_argument("--packed", action="store_true",
                        help="write the compact checkpoint layout (older code cannot read it)")
    parser.add_argument("--info", action="store_true", help="just describe the given checkpoints")
    args = parser.parse_args()

    if args.info:
        for path in args.checkpoints:
            print(f"{path}: {describe(load_raw(path, not args.classic))}")
        return
    if not args.checkpoints or args.out is None:
        parser.error("give at least one checkpoint and --out (or use --info)")
    inputs = {p.resolve() for p in [*args.checkpoints, args.base] if p is not None}
    if any(o is not None and o.resolve() in inputs for o in (args.out, args.strategy_out)):
        parser.error("--out must not overwrite an input")
    if args.base is None and len(args.checkpoints) > 1:
        print("warning: no --base given, averaging instead of adding the new work")
    try:
        merged = merge(args.checkpoints, args.base, compact=not args.classic)
    except MergeError as exc:
        raise SystemExit(f"cannot merge: {exc}")
    write_checkpoint(merged, args.out, args.packed)
    if args.strategy_out:
        write_strategy(merged, args.strategy_out)
    print(f"wrote {args.out}: {describe(merged)}")


if __name__ == "__main__":
    main()
