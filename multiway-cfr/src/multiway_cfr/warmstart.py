"""Start a smaller table's exploit training from a bigger table's (``python -m multiway_cfr.warmstart``).

A hand at a ``big``-seat table in which the first ``big - small`` players to act all fold is the same hand as one at
a ``small``-seat table: the blinds, the stacks, the bet sizes and the card buckets do not depend on how many seats
were dealt, and the rule players read their ranges from how many players are left behind. So every row the bigger
table learned after those folds is a row of the smaller table, under a new seat number and without the folds:

    9 seats: seat 6, history "fff" + h   ->   6 seats: seat 3, history h

Seats 0-2 (button and blinds) keep their numbers; the seats after the folded ones move down. The per-seat
checkpoints (regrets, strategy sums, visit counts, traversal count) and the promoted field are copied that way
into a new work directory. The source directory is only read, and a target that already holds checkpoints is
refused, so nothing trained is ever overwritten.

    python -m multiway_cfr.warmstart --source ~/exploit9 --target ~/exploit6 --players 6
"""

from __future__ import annotations

import argparse
import pickle
from collections import Counter
from pathlib import Path

from . import abstraction, safe_pickle
from .exploit import FIELD, checkpoint_path
from .game import FOLD
from .table import NodeTable


def seat_map(big: int, small: int) -> dict[int, int]:
    """``{big-table seat: small-table seat}`` for the seats that are still in after the first folds."""
    early = big - small
    return {s: (s if s < 3 else s - early) for s in range(big) if not 3 <= s < 3 + early}


def move_key(key: str, big: int, small: int) -> str | None:
    """The small table's ``seat:bucket:history`` for a big-table row, or ``None`` when the row is not reached there."""
    seat, bucket, history = key.split(":", 2)
    early = big - small
    to = seat_map(big, small).get(int(seat))
    if to is None or not history.startswith(FOLD * early):
        return None
    return f"{to}:{bucket}:{history[early:]}"


def move_rows(rows: dict, big: int, small: int) -> dict:
    out = {}
    for key, value in rows.items():
        new = move_key(key, big, small)
        if new is not None:
            out[new] = value
    return out


def move_checkpoint(state: dict, big: int, small: int) -> dict:
    """A seat checkpoint (``Exploiter.save``'s layout) moved to the small table."""
    rows = {}
    for key, (regret, strat) in state["nodes"].pairs():
        new = move_key(key, big, small)
        if new is not None:
            rows[new] = (regret, strat)
    visits = Counter()
    for key, n in state["visits"].items():
        new = move_key(key, big, small)
        if new is not None:
            visits[new] = n
    return {**state, "players": small, "nodes": NodeTable.from_legacy(rows, consume=True), "visits": visits}


def warm_start(source: Path, target: Path, small: int) -> list[str]:
    """Copy ``source``'s checkpoints and field into ``target`` for a ``small``-seat table; returns what was written."""
    target.mkdir(parents=True, exist_ok=True)
    if any(target.glob("seat*.ckpt")) or (target / FIELD).exists():
        raise SystemExit(f"{target} already holds training; use an empty directory")
    done, big = [], None
    for path in sorted(source.glob("seat*.ckpt")):
        with path.open("rb") as f:
            state = pickle.load(f)  # our own checkpoint, never a downloaded file
        if state["abstraction"] != abstraction.signature():
            raise SystemExit(f"{path} was trained under another card abstraction")
        big = state["players"]
        if big <= small:
            raise SystemExit(f"{path} is a {big}-seat checkpoint; it can only start a table smaller than that")
        seat = int(path.stem.removeprefix("seat"))
        to = seat_map(big, small).get(seat)
        if to is None:
            continue  # one of the seats that fold first: it has no seat at the smaller table
        moved = move_checkpoint(state, big, small)
        out = checkpoint_path(target, to)
        tmp = out.with_suffix(".tmp")
        with tmp.open("wb") as f:
            pickle.dump(moved, f, protocol=pickle.HIGHEST_PROTOCOL)
        tmp.replace(out)
        done.append(f"seat {seat} -> seat {to}: {len(moved['nodes']):,} of {len(state['nodes']):,} spots")
    if big is None:
        raise SystemExit(f"no seat checkpoints in {source}")
    field = source / FIELD
    if field.exists():
        state = safe_pickle.loads(field.read_bytes())
        if state.get("abstraction") == abstraction.signature():
            rows = move_rows(state["strategy"], big, small)
            with (target / FIELD).open("wb") as f:  # version 0: the first promotion at the new table is v1
                pickle.dump({"strategy": rows, "version": 0, "abstraction": abstraction.signature()}, f,
                            protocol=pickle.HIGHEST_PROTOCOL)
            done.append(f"field v{state['version']} -> field v0: {len(rows):,} of {len(state['strategy']):,} rows")
    return done


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, required=True, help="the bigger table's work directory (only read)")
    parser.add_argument("--target", type=Path, required=True, help="a new, empty work directory")
    parser.add_argument("--players", type=int, required=True, help="seats at the smaller table (at least 4)")
    args = parser.parse_args()
    if args.players < 4:
        raise SystemExit("--players: at least 4 (3 seats is the champion's own table)")
    for line in warm_start(args.source.expanduser(), args.target.expanduser(), args.players):
        print(line, flush=True)


if __name__ == "__main__":
    main()
