"""Reading and writing checkpoints without ever holding a per-infoset object graph.

Two on-disk forms exist, both plain pickles of ``{"cfg", "iteration", "nodes", ...}``:

* **legacy** (what every older reader expects): ``nodes`` is ``{key: (regrets, strategy_sums)}``.
  ``write_legacy`` produces it by streaming, a few thousand infosets at a time, so saving a big
  table does not need the memory of the full dict.
* **packed**: ``nodes`` is ``NodeTable.to_packed()`` (a few large byte strings). Smaller and much
  faster, but only readers from this version on understand it, so it is opt-in.

``expand`` turns a loaded packed state into the legacy form for tools that want a plain dict.
"""

from __future__ import annotations

import io
import multiprocessing as mp
import os
import pickle
from pathlib import Path

from . import safe_pickle
from .table import PACKED_FORMAT, NodeTable

_CHUNK = 2000
_PREFIX = b"\x80\x02}("  # protocol 2 without a memo: PROTO, EMPTY_DICT, MARK


def is_packed(state: dict) -> bool:
    nodes = state.get("nodes")
    return isinstance(nodes, dict) and nodes.get("format") == PACKED_FORMAT


def expand(state: dict) -> dict:
    """Replace packed ``nodes`` by the legacy dict (in place) and return ``state``."""
    if is_packed(state):
        state["nodes"] = dict(NodeTable.from_packed(state["nodes"]).pairs())
    return state


def to_table(state: dict) -> NodeTable:
    """The state's nodes as a table; a legacy dict is consumed (emptied) while converting."""
    if is_packed(state):
        return NodeTable.from_packed(state.pop("nodes"))
    return NodeTable.from_legacy(state["nodes"], consume=True)


def _convert(path: Path, conn) -> None:
    state = read_state(path)
    table = to_table(state)
    state.pop("nodes", None)
    conn.send_bytes(pickle.dumps((state, table.to_packed()), protocol=pickle.HIGHEST_PROTOCOL))
    conn.close()


def load_table(path: Path) -> tuple[dict, NodeTable]:
    """``(head, table)`` from a checkpoint in either layout; ``head`` is everything except the nodes.

    A legacy file unpickles into hundreds of bytes per infoset of objects, and Python keeps the memory
    those objects used even after they are freed. So the conversion runs in a child process that exits
    afterwards, and this process only ever holds the compact table. Without ``os.fork`` it converts here.
    """
    if not hasattr(os, "fork"):
        state = read_state(path)
        table = to_table(state)
        state.pop("nodes", None)
        return state, table
    ctx = mp.get_context("fork")
    recv, send = ctx.Pipe(duplex=False)
    child = ctx.Process(target=_convert, args=(path, send))
    child.start()
    send.close()
    try:
        data = recv.recv_bytes()
    except EOFError:
        child.join()
        if child.exitcode is not None and child.exitcode < 0:  # killed (usually out of memory): not the file's fault
            raise OSError(f"the checkpoint loader was killed by signal {-child.exitcode} reading {path}; out of memory?")
        raise ValueError(f"could not read checkpoint {path} (the loader exited with code {child.exitcode}; "
                         "out of memory, or the file is damaged)") from None
    child.join()
    head, packed = safe_pickle.loads(data)
    del data
    return head, NodeTable.from_packed(packed, consume=True)


def read_state(path: Path) -> dict:
    return safe_pickle.loads(Path(path).read_bytes())


def write_packed(head: dict, table: NodeTable, path: Path) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(pickle.dumps({**head, "nodes": table.to_packed()}, protocol=pickle.HIGHEST_PROTOCOL))
    tmp.replace(path)


def write_legacy(head: dict, table: NodeTable, path: Path) -> None:
    """Legacy layout: ``nodes`` is ``{key: (regrets, strategy_sums)}`` (see ``write_dict_stream``)."""
    write_dict_stream(head, "nodes", table.pairs(), path)


def write_dict_stream(head: dict, field: str, items, path: Path) -> None:
    """Write ``pickle.dumps({**head, field: dict(items)})`` without building the dict.

    The top level is pickled normally with a placeholder for ``field``; the placeholder dict is then
    filled by self-contained protocol-2 chunks (each ``MARK items SETITEMS``), so memory stays flat.
    Any ``pickle.loads`` reads the result, and ``field`` comes last in the dict.
    """
    tmp = path.with_name(path.name + ".tmp")
    marker = "\0stream\0"
    head_bytes = pickle.dumps({**head, field: marker}, protocol=2)
    cut = head_bytes.index(marker.encode())
    start = cut - 5  # protocol 2 writes the string as BINUNICODE: opcode 'X' + 4-byte length + utf-8
    assert head_bytes[start:start + 1] == b"X" and head_bytes[cut + len(marker):cut + len(marker) + 1] == b"q"
    end = cut + len(marker) + 2  # then BINPUT with a one-byte memo index
    with tmp.open("wb") as fh:
        fh.write(head_bytes[:start] + b"}")  # EMPTY_DICT in place of the placeholder string
        batch: dict = {}
        for key, value in items:
            batch[key] = value
            if len(batch) >= _CHUNK:
                _write_chunk(fh, batch)
                batch = {}
        if batch:
            _write_chunk(fh, batch)
        fh.write(head_bytes[end:])
    tmp.replace(path)


def _write_chunk(fh, batch: dict) -> None:
    """Append ``batch``'s items to the dict on top of the unpickler stack.

    Pickled without a memo (``fast``): nothing is shared between infosets, so the memo only costs
    bytes, and chunks stay independent of each other.
    """
    buf = io.BytesIO()
    pickler = pickle.Pickler(buf, protocol=2)
    pickler.fast = True
    pickler.dump(batch)
    body = buf.getvalue()
    if len(batch) > 1:  # PROTO EMPTY_DICT MARK items SETITEMS STOP
        assert body.startswith(_PREFIX) and body.endswith(b"u.")
        fh.write(b"(" + body[len(_PREFIX):-2] + b"u")
    else:  # a single pair is written with SETITEM: PROTO EMPTY_DICT key value SETITEM STOP
        assert body.startswith(_PREFIX[:-1]) and body.endswith(b"s.")
        fh.write(body[len(_PREFIX) - 1:-2] + b"s")
