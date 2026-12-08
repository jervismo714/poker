"""Pack a trained average strategy into one small file a browser can load.

    python -m multiway_cfr.export blueprint3.pkl[.xz] web-blueprint.mwb.gz

The pickle holds ``{"cfg": ..., "strategy": {"<seat>:<bucket>:<history>": [p, ...]}}``. The file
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
import pickle
import struct
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path

from . import abstraction
from .game import Config
from .train import _config

MAGIC = b"MWB1"
MISSING = 0xFF
# A row within half a quantisation step of uniform was (almost surely) never trained: drop it so
# the advisor falls back to its rules instead of playing a coin flip.
UNIFORM_TOLERANCE = 0.5 / 255


def load_pickle(path: Path) -> dict:
    opener = lzma.open if path.suffix == ".xz" else open
    with opener(path, "rb") as f:
        return pickle.load(f)


def _quantise(probs: list[float]) -> bytes:
    return bytes(min(254, round(p * 255)) if p < 1.0 else 254 for p in probs)


def _is_untrained(probs: list[float]) -> bool:
    uniform = 1.0 / len(probs)
    return all(abs(p - uniform) <= UNIFORM_TOLERANCE for p in probs)


def header(cfg: Config, iterations: int | None, nodes: int, kept: int, dropped: int, saved_at: int) -> dict:
    abstraction.warm_up()
    return {
        "version": 1,
        "cfg": asdict(cfg),
        "iterations": iterations,
        "exported_at": saved_at,  # when the snapshot was saved, so re-exports of one snapshot are identical
        "nodes": nodes,
        "infosets": kept,
        "dropped_untrained": dropped,
        "samples": {str(n): abstraction._SAMPLES[n] for n in (3, 4, 5)},
        "cutoffs": {str(n): abstraction._cutoffs(n) for n in (3, 4, 5)},
        "decks": abstraction._DECKS,
    }


def pack(strategy: dict[str, list[float]], cfg: Config, iterations: int | None = None,
         saved_at: int = 0) -> bytes:
    """Serialise a strategy table (uncompressed)."""
    grouped: dict[tuple[int, str], dict[int, list[float]]] = defaultdict(dict)
    dropped = 0
    for key, probs in strategy.items():
        seat, bucket, history = key.split(":", 2)
        if _is_untrained(probs):
            dropped += 1
            continue
        grouped[(int(seat), history)][int(bucket)] = probs
    records = bytearray()
    kept = 0
    for (seat, history), rows in sorted(grouped.items()):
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
    head = json.dumps(header(cfg, iterations, len(grouped), kept, dropped, saved_at), separators=(",", ":"))
    return MAGIC + struct.pack("<I", len(head.encode())) + head.encode() + bytes(records)


def export(source: Path, target: Path, iterations: int | None = None) -> dict:
    state = load_pickle(source)
    cfg = _config(state["cfg"])
    payload = pack(state["strategy"], cfg, iterations, int(source.stat().st_mtime))
    target.write_bytes(gzip.compress(payload, compresslevel=9, mtime=0))
    head = json.loads(payload[8:8 + struct.unpack("<I", payload[4:8])[0]])
    return {"bytes": target.stat().st_size, "raw_bytes": len(payload), **{
        k: head[k] for k in ("nodes", "infosets", "dropped_untrained", "iterations")}}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path, help="strategy pickle (.pkl or .pkl.xz)")
    parser.add_argument("target", type=Path, help="output file, e.g. blueprint.mwb.gz")
    parser.add_argument("--iterations", type=int, help="training iterations to record in the header")
    args = parser.parse_args()
    print(json.dumps(export(args.source, args.target, args.iterations)))


if __name__ == "__main__":
    main()
