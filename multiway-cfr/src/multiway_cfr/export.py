"""Pack a trained average strategy into one small file a browser can load.

    python -m multiway_cfr.export blueprint3.pkl[.xz] web-blueprint.mwb.gz

The pickle holds ``{"cfg": ..., "strategy": {"<seat>:<bucket>:<history>": [p, ...], "abstraction": signature}``.
The export refuses a pickle whose signature is missing (unless ``--trust-unsigned``) or differs from the
installed ``abstraction.signature()``, and writes that signature into the header for the page to check. The file
groups infosets into one *node* per (seat, history) with a dense row of quantised
probabilities per card bucket, which gzips to a few MB for millions of infosets.

File layout (all gzip-compressed):

    b"MWB1" | u32 header length | header JSON (utf-8) | node records
    node = u8 seat | u8 history length | history (ascii) | u8 n_actions | u16 n_buckets
           | n_buckets * n_actions bytes (probability * 255; an all-0xFF row means "no data")

The header carries everything the browser needs to rebuild the card abstraction without
reimplementing Python's RNG: the 64 fixed decks and the EHS bucket cut-offs.
"""

from __future__ import annotations

import argparse
import gzip
import json
import lzma
import struct
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path

from . import abstraction, checkpoint, safe_pickle
from .game import Config
from .merge import rounded_average
from .table import BUCKET_BITS, MAX_BUCKET, NodeTable
from .train import _config

MAGIC = b"MWB1"
FORMAT_VERSION = 1
MISSING = 0xFF
# A row within half a quantisation step of uniform was (almost surely) never trained: drop it so
# the advisor falls back to its rules instead of playing a coin flip.
UNIFORM_TOLERANCE = 0.5 / 255


def load_pickle(path: Path) -> dict:
    opener = lzma.open if path.suffix == ".xz" else open
    with opener(path, "rb") as f:
        return safe_pickle.loads(f.read())


def _quantise(probs: list[float]) -> bytes:
    return bytes(min(254, round(p * 255)) if p < 1.0 else 254 for p in probs)


def _is_untrained(probs: list[float]) -> bool:
    uniform = 1.0 / len(probs)
    return all(abs(p - uniform) <= UNIFORM_TOLERANCE for p in probs)


class UnsignedStrategy(ValueError):
    """The strategy does not say which card abstraction it was trained under."""


def header(cfg: Config, iterations: int | None, nodes: int, kept: int, dropped: int, saved_at: int,
           signed: bool = True, extra: dict | None = None) -> dict:
    return {
        **(extra or {}),  # where the strategy came from, e.g. {"source": "exploit", "exploit_version": 9}
        "version": FORMAT_VERSION,
        "abstraction": abstraction.signature(),
        "signed": signed,
        "cfg": asdict(cfg),
        "iterations": iterations,
        "exported_at": saved_at,  # when the snapshot was saved, so re-exports of one snapshot are identical
        "nodes": nodes,
        "infosets": kept,
        "dropped_untrained": dropped,
        **abstraction.web_constants(),
    }


def pack(strategy: dict[str, list[float]], cfg: Config, iterations: int | None = None,
         saved_at: int = 0, signed: bool = True, extra: dict | None = None) -> bytes:
    """Serialise a strategy table (uncompressed)."""
    grouped: dict[tuple[int, str], dict[int, list[float]]] = defaultdict(dict)
    dropped = [0]
    for key, probs in strategy.items():
        seat, bucket, history = key.split(":", 2)
        if _is_untrained(probs):
            dropped[0] += 1
            continue
        grouped[(int(seat), history)][int(bucket)] = probs
    return _encode(sorted(grouped.items()), dropped, cfg, iterations, saved_at, signed, extra)


def _table_groups(table: NodeTable, dropped: list[int]):
    """``((seat, history), {bucket: probabilities})`` in file order, one group at a time (never the whole strategy)."""
    spans: dict[int, list[int]] = {}
    for node in sorted(table.nodes):  # ids sort by group, then bucket
        gid = node >> BUCKET_BITS
        spans.setdefault(gid, []).append(node)
    order = sorted((int(name.partition(":")[0]), name.partition(":")[2], gid)
                   for gid, name in enumerate(table.group_names) if gid in spans)
    for seat, history, gid in order:
        n = table.group_actions[gid]
        rows = {}
        for node in spans.pop(gid):
            off = table._find(node)
            probs = rounded_average(table.strat[off:off + n].tolist())
            if _is_untrained(probs):
                dropped[0] += 1
            else:
                rows[node & MAX_BUCKET] = probs
        if rows:
            yield (seat, history), rows


def pack_table(table: NodeTable, cfg: Config, iterations: int | None = None,
               saved_at: int = 0, signed: bool = True) -> bytes:
    """``pack`` straight from a compact table: the same bytes, without building the strategy dict."""
    dropped = [0]
    return _encode(_table_groups(table, dropped), dropped, cfg, iterations, saved_at, signed)


def _encode(groups, dropped: list[int], cfg: Config, iterations: int | None, saved_at: int, signed: bool,
            extra: dict | None = None) -> bytes:
    records = bytearray()
    kept = n_groups = 0
    for (seat, history), rows in groups:
        n_groups += 1
        n_actions = len(next(iter(rows.values())))
        n_buckets = max(rows) + 1
        text = history.encode("ascii")
        records += struct.pack("<BB", seat, len(text)) + text + struct.pack("<BH", n_actions, n_buckets)
        empty = bytes([MISSING]) * n_actions
        for bucket in range(n_buckets):
            probs = rows.get(bucket)
            usable = probs is not None and len(probs) == n_actions
            records += _quantise(probs) if usable else empty
            kept += usable
    head = json.dumps(header(cfg, iterations, n_groups, kept, dropped[0], saved_at, signed, extra), separators=(",", ":"))
    return MAGIC + struct.pack("<I", len(head.encode())) + head.encode() + bytes(records)


def check_signature(state: dict, trust_unsigned: bool) -> bool:
    """True when the strategy was trained under the installed abstraction; refuse anything else."""
    recorded = state.get("abstraction")
    if recorded is None:
        if not trust_unsigned:
            raise UnsignedStrategy("strategy has no abstraction signature (trained before signing); "
                                   "pass trust_unsigned=True / --trust-unsigned if you know it matches")
        return False
    if recorded != abstraction.signature():
        raise UnsignedStrategy(f"strategy was trained under abstraction {recorded}, "
                               f"installed code is {abstraction.signature()}")
    return True


def export(source: Path, target: Path, iterations: int | None = None, trust_unsigned: bool = False,
           saved_at: int | None = None, extra: dict | None = None) -> dict:
    state = load_pickle(source)
    signed = check_signature(state, trust_unsigned)
    cfg = _config(state["cfg"])
    payload = pack(state["strategy"], cfg, iterations, saved_at or int(source.stat().st_mtime), signed, extra)
    return _write(payload, target)


def _write(payload: bytes, target: Path) -> dict:
    target.write_bytes(gzip.compress(payload, compresslevel=9, mtime=0))
    head = json.loads(payload[8:8 + struct.unpack("<I", payload[4:8])[0]])
    return {"bytes": target.stat().st_size, "raw_bytes": len(payload), **{
        k: head[k] for k in ("nodes", "infosets", "dropped_untrained", "iterations", "abstraction", "signed")}}


def export_checkpoint(source: Path, target: Path, iterations: int | None = None, trust_unsigned: bool = False,
                      saved_at: int | None = None) -> dict:
    """``export`` from a training checkpoint (either layout) instead of a strategy pickle, with no strategy dict."""
    head, table = checkpoint.load_table(source)
    signed = check_signature(head, trust_unsigned)
    payload = pack_table(table, _config(head["cfg"]), iterations if iterations is not None else head.get("iteration"),
                         saved_at or int(source.stat().st_mtime), signed)
    del table
    return _write(payload, target)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path, help="strategy pickle (.pkl or .pkl.xz)")
    parser.add_argument("target", type=Path, help="output file, e.g. blueprint.mwb.gz")
    parser.add_argument("--iterations", type=int, help="training iterations to record in the header")
    parser.add_argument("--trust-unsigned", action="store_true",
                        help="accept a strategy saved before signatures existed (recorded as signed=false)")
    parser.add_argument("--saved-at", type=int, help="unix time the strategy was saved (default: file mtime)")
    args = parser.parse_args()
    print(json.dumps(export(args.source, args.target, args.iterations, args.trust_unsigned, args.saved_at)))


if __name__ == "__main__":
    main()
