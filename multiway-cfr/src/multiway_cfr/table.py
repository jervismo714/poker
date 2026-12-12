"""Compact storage for MCCFR information sets.

The classic layout (a dict from key string to an object holding two Python lists of floats)
costs about 400 bytes per infoset, and CPython reference counts make forked workers copy it.
``NodeTable`` stores the same numbers in a handful of flat ``array`` buffers instead:

* an infoset is named ``"<seat>:<bucket>:<history>"`` (the legacy key). Everything except the
  bucket is a *group* ``"<seat>:<history>"``; the groups are few and are numbered once. The
  number of actions is a property of the group, so it is stored once per group.
* a node is the integer ``group_id << 12 | bucket``. An open-addressing hash table kept in two
  arrays (int64 node ids, uint32 offsets) maps it to its position in the data buffers.
* ``regret`` and ``strat`` are float64 buffers holding every node's values back to back, so
  training results are bit-for-bit identical to the list-based layout.
* ``nodes`` remembers node ids in creation order, which makes iteration deterministic and
  checkpoints a straight copy of the buffers.

About 95 bytes per infoset at 3 players, with no per-infoset Python objects: forked workers
share the buffers copy-on-write because reference counting never touches them.

``NodeTable`` is also a ``MutableMapping`` over the legacy key strings: ``table[key]`` returns
a ``NodeView`` whose ``regret_sum``/``strategy_sum`` read and write the buffers, and
``table[key] = (regrets, strategy_sums)`` inserts or overwrites.
"""

from __future__ import annotations

import sys
from array import array
from collections.abc import Iterator, MutableMapping
from itertools import islice

PACKED_FORMAT = 2
BUCKET_BITS = 12
MAX_BUCKET = (1 << BUCKET_BITS) - 1
MAX_ACTIONS = 255
ALIAS = "#"  # "<seat>:<history>#<n>": the same history with another action count (see ``resolve``)
_MULT = 0x9E3779B97F4A7C15
_MASK64 = (1 << 64) - 1
_MAX_OFFSET = (1 << 32) - 1
_MIN_BITS = 4
_CONSUME_CHUNK = 50_000
_LITTLE = sys.byteorder == "little"


def _swap(buf: array) -> array:
    if not _LITTLE:
        buf = array(buf.typecode, buf)
        buf.byteswap()
    return buf


class NodeView:
    """A live window onto one infoset's slice of the table (not a copy)."""

    __slots__ = ("_table", "_off", "_n")

    def __init__(self, table: NodeTable, off: int, n: int) -> None:
        self._table, self._off, self._n = table, off, n

    @property
    def regret_sum(self) -> list[float]:
        return self._table.regret[self._off:self._off + self._n].tolist()

    @regret_sum.setter
    def regret_sum(self, values) -> None:
        self._write(self._table.regret, values)

    @property
    def strategy_sum(self) -> list[float]:
        return self._table.strat[self._off:self._off + self._n].tolist()

    @strategy_sum.setter
    def strategy_sum(self, values) -> None:
        self._write(self._table.strat, values)

    def _write(self, buf: array, values) -> None:
        values = list(values)
        if len(values) != self._n:
            raise ValueError(f"expected {self._n} values, got {len(values)}")
        buf[self._off:self._off + self._n] = array("d", values)


class NodeTable(MutableMapping):
    __slots__ = ("groups", "group_names", "group_actions", "nodes", "regret", "strat",
                 "_hkeys", "_hoffs", "_bits", "_mask")

    def __init__(self) -> None:
        self.groups: dict[str, int] = {}
        self.group_names: list[str] = []
        self.group_actions = array("B")
        self.nodes = array("q")  # node ids in creation order
        self.regret = array("d")
        self.strat = array("d")
        self._alloc(_MIN_BITS)

    def copy(self) -> NodeTable:
        """An independent table with the same contents (buffers are copied, not shared)."""
        other = NodeTable.__new__(NodeTable)
        other.groups, other.group_names = dict(self.groups), list(self.group_names)
        other.group_actions, other.nodes = array("B", self.group_actions), array("q", self.nodes)
        other.regret, other.strat = array("d", self.regret), array("d", self.strat)
        other._hkeys, other._hoffs, other._bits, other._mask = array("q", self._hkeys), array("I", self._hoffs), self._bits, self._mask
        return other

    # --- hash table -----------------------------------------------------------------------
    def _alloc(self, bits: int) -> None:
        self._bits, self._mask = bits, (1 << bits) - 1
        self._hkeys = array("q", [-1]) * (1 << bits)
        self._hoffs = array("I", bytes(4 << bits))

    def _grow(self) -> None:
        self._alloc(self._bits + 1)
        self._reindex()

    def _reindex(self) -> None:
        """Rebuild the hash from ``nodes`` (offsets follow from the action counts)."""
        keys, offs, mask, shift = self._hkeys, self._hoffs, self._mask, 64 - self._bits
        actions = self.group_actions
        off = 0
        for node in self.nodes:
            i = (node * _MULT & _MASK64) >> shift
            while keys[i] >= 0:
                i = (i + 1) & mask
            keys[i] = node
            offs[i] = off
            off += actions[node >> BUCKET_BITS]

    def _find(self, node: int) -> int:
        """Offset of ``node`` in the data buffers, or -1."""
        keys, mask = self._hkeys, self._mask
        i = (node * _MULT & _MASK64) >> (64 - self._bits)
        while True:
            k = keys[i]
            if k == node:
                return self._hoffs[i]
            if k < 0:
                return -1
            i = (i + 1) & mask

    # --- fast path ------------------------------------------------------------------------
    def resolve(self, group: str, n_actions: int) -> str:
        """The group that holds ``group``'s infosets when ``n_actions`` actions are offered.

        A history's action count can change when the betting tree does (the 3bb open moved later pots, so a
        river all-in can appear or vanish at the same labels). The table keeps the old nodes and learns the new
        count under ``group#n`` instead of refusing to resume."""
        gid = self.groups.get(group)
        return group if gid is None or self.group_actions[gid] == n_actions else f"{group}{ALIAS}{n_actions}"

    def locate(self, group: str, bucket: int, n_actions: int) -> tuple[int, int]:
        """``(node id, offset)`` of an infoset, creating it (zeroed) if new."""
        group = self.resolve(group, n_actions)
        gid = self.groups.get(group)
        if gid is None:
            gid = self._new_group(group, n_actions)
        if not 0 <= bucket <= MAX_BUCKET:
            raise ValueError(f"bucket {bucket} out of range")
        node = gid << BUCKET_BITS | bucket
        return node, self._offset(node, n_actions)

    def find(self, group: str, bucket: int, n_actions: int | None = None) -> int:
        """Offset of an existing infoset, or -1 (never creates); with ``n_actions``, the one with that many actions."""
        if n_actions is not None:
            group = self.resolve(group, n_actions)
        gid = self.groups.get(group)
        return -1 if gid is None else self._find(gid << BUCKET_BITS | bucket)

    def _offset(self, node: int, n_actions: int) -> int:
        """Offset of ``node`` (its group's action count is ``n_actions``), creating it zeroed if new."""
        keys, mask = self._hkeys, self._mask
        i = (node * _MULT & _MASK64) >> (64 - self._bits)
        while True:
            k = keys[i]
            if k == node:
                return self._hoffs[i]
            if k < 0:
                break
            i = (i + 1) & mask
        return self._insert(node, i, n_actions)

    def _new_group(self, group: str, n_actions: int) -> int:
        if not 0 < n_actions <= MAX_ACTIONS:
            raise ValueError(f"unsupported action count {n_actions}")
        gid = self.groups[group] = len(self.group_names)
        self.group_names.append(group)
        self.group_actions.append(n_actions)
        return gid

    def _insert(self, node: int, slot: int, n_actions: int) -> int:
        off = len(self.regret)
        if off > _MAX_OFFSET:
            raise MemoryError("table exceeds 2**32 values")
        zeros = bytes(8 * n_actions)
        self.regret.frombytes(zeros)
        self.strat.frombytes(zeros)
        self.nodes.append(node)
        self._hkeys[slot] = node
        self._hoffs[slot] = off
        if len(self.nodes) * 10 > (self._mask + 1) * 6:  # keep the load factor under 0.6
            self._grow()
        return off

    def apply_delta(self, delta: dict) -> list[int]:
        """Add one worker's ``Changes.export()`` into this table; returns the touched node ids."""
        remap = {}
        names = delta["new_groups"].decode("ascii").split("\n") if delta["new_group_actions"] else []
        for j, (name, n) in enumerate(zip(names, delta["new_group_actions"])):
            gid = self.groups.get(name)
            if gid is None:
                gid = self._new_group(name, n)
            elif self.group_actions[gid] != n:
                raise ValueError(f"infoset group {name!r} has {self.group_actions[gid]} actions here but {n} in a delta")
            remap[delta["base_groups"] + j] = gid
        actions, regret, strat = self.group_actions, self.regret, self.strat
        touched = []
        for kind in ("old", "new"):
            nodes = array("q")
            nodes.frombytes(delta[f"{kind}_nodes"])
            d_regret, d_strat = array("d"), array("d")
            d_regret.frombytes(delta[f"{kind}_regret"])
            d_strat.frombytes(delta[f"{kind}_strategy"])
            pos = 0
            for node in nodes:
                gid = node >> BUCKET_BITS
                node = remap.get(gid, gid) << BUCKET_BITS | node & MAX_BUCKET
                n = actions[node >> BUCKET_BITS]
                off = self._offset(node, n)
                for i in range(n):
                    regret[off + i] += d_regret[pos + i]
                    strat[off + i] += d_strat[pos + i]
                pos += n
                touched.append(node)
            if pos != len(d_regret) or pos != len(d_strat):
                raise ValueError("delta is inconsistent")
        return touched

    def name_of(self, node: int) -> str:
        seat, _, history = self.group_names[node >> BUCKET_BITS].partition(":")
        return f"{seat}:{node & MAX_BUCKET}:{history}"

    def node_of(self, key: str) -> tuple[int, int]:
        """Node id and action count for a legacy key, or ``(-1, 0)`` when its group is unknown."""
        seat, bucket, history = key.split(":", 2)
        gid = self.groups.get(f"{seat}:{history}")
        if gid is None:
            return -1, 0
        return gid << BUCKET_BITS | int(bucket), self.group_actions[gid]

    def values_at(self, off: int, n: int) -> tuple[list[float], list[float]]:
        return self.regret[off:off + n].tolist(), self.strat[off:off + n].tolist()

    # --- mapping interface (legacy key strings) ---------------------------------------------
    def __len__(self) -> int:
        return len(self.nodes)

    def __iter__(self) -> Iterator[str]:
        for node in self.nodes:
            yield self.name_of(node)

    def _resolve(self, key: str) -> tuple[int, int] | None:
        node, n = self.node_of(key)
        if node < 0:
            return None
        off = self._find(node)
        return None if off < 0 else (off, n)

    def __contains__(self, key) -> bool:
        return isinstance(key, str) and self._resolve(key) is not None

    def __getitem__(self, key: str) -> NodeView:
        found = self._resolve(key)
        if found is None:
            raise KeyError(key)
        return NodeView(self, *found)

    def read(self, key: str) -> tuple[list[float], list[float]]:
        """Copies of ``(regrets, strategy_sums)`` for ``key``."""
        found = self._resolve(key)
        if found is None:
            raise KeyError(key)
        return self.values_at(*found)

    def __setitem__(self, key: str, value) -> None:
        regrets, sums = (value.regret_sum, value.strategy_sum) if isinstance(value, NodeView) else value
        seat, bucket, history = key.split(":", 2)
        group = f"{seat}:{history}"
        gid = self.groups.get(group)
        if gid is not None and self.group_actions[gid] != len(regrets):  # a key names one row: never an alias
            raise ValueError(f"infoset group {group!r} has {self.group_actions[gid]} actions, not {len(regrets)}")
        _, off = self.locate(group, int(bucket), len(regrets))
        view = NodeView(self, off, len(regrets))
        view.regret_sum, view.strategy_sum = regrets, sums

    def __delitem__(self, key: str) -> None:
        raise TypeError("infosets cannot be removed from a NodeTable")

    def pairs(self) -> Iterator[tuple[str, tuple[list[float], list[float]]]]:
        """``(key, (regrets, strategy_sums))`` as plain lists: the legacy checkpoint layout."""
        off = 0
        regret, strat, actions = self.regret, self.strat, self.group_actions
        for node in self.nodes:
            n = actions[node >> BUCKET_BITS]
            yield self.name_of(node), (regret[off:off + n].tolist(), strat[off:off + n].tolist())
            off += n

    def average_strategy(self, off: int, n: int) -> list[float]:
        sums = self.strat[off:off + n].tolist()
        total = sum(sums)
        return [s / total for s in sums] if total > 0.0 else [1.0 / n] * n

    def iter_average_strategies(self) -> Iterator[tuple[str, list[float]]]:
        off, actions = 0, self.group_actions
        for node in self.nodes:
            n = actions[node >> BUCKET_BITS]
            yield self.name_of(node), self.average_strategy(off, n)
            off += n

    def average_strategies(self) -> dict[str, list[float]]:
        return dict(self.iter_average_strategies())

    def floor_regrets(self, nodes=None) -> None:
        """Set negative regrets to zero (for ``nodes``, ids as from ``locate``; default all)."""
        regret = self.regret
        if nodes is None:
            for i, r in enumerate(regret):
                if r < 0.0:
                    regret[i] = 0.0
            return
        for node in nodes:
            off, n = self._find(node), self.group_actions[node >> BUCKET_BITS]
            for i in range(off, off + n):
                if regret[i] < 0.0:
                    regret[i] = 0.0

    # --- conversion -----------------------------------------------------------------------
    @classmethod
    def from_legacy(cls, nodes: dict, consume: bool = False) -> NodeTable:
        """Build from ``{key: (regrets, strategy_sums)}``; with ``consume`` the dict is emptied as it
        goes, so the two layouts are never both in memory in full."""
        table = cls()
        if consume:
            while nodes:  # in the dict's own order, a slice at a time (popitem would reverse it)
                for key in list(islice(nodes, _CONSUME_CHUNK)):
                    table[key] = nodes.pop(key)
        else:
            for key, value in nodes.items():
                table[key] = value
        return table

    def to_packed(self) -> dict:
        """Byte strings only (no per-infoset objects). Float buffers are little-endian float64."""
        if any("\n" in g for g in self.group_names):
            raise ValueError("infoset keys must not contain newlines")
        return {"format": PACKED_FORMAT, "groups": "\n".join(self.group_names).encode("ascii"),
                "group_actions": self.group_actions.tobytes(),
                "nodes": _swap(self.nodes).tobytes(),
                "regret": _swap(self.regret).tobytes(), "strategy": _swap(self.strat).tobytes()}

    @classmethod
    def from_packed(cls, packed: dict, consume: bool = False) -> NodeTable:
        """Rebuild from ``to_packed()``; with ``consume`` the byte strings are dropped from ``packed`` as they are
        copied in, which lowers the peak when ``packed`` is not needed afterwards."""
        if packed.get("format") != PACKED_FORMAT:
            raise ValueError(f"unknown packed format {packed.get('format')!r}")
        table = cls()
        take = packed.pop if consume else packed.__getitem__
        names = take("groups").decode("ascii").split("\n") if packed["group_actions"] else []
        table.group_names = names
        table.group_actions.frombytes(packed["group_actions"])
        for buf, name in ((table.nodes, "nodes"), (table.regret, "regret"), (table.strat, "strategy")):
            buf.frombytes(take(name))
        for buf in (table.nodes, table.regret, table.strat):
            if not _LITTLE:
                buf.byteswap()
        actions = table.group_actions
        total = 0
        for node in table.nodes:
            gid = node >> BUCKET_BITS
            if not node >= 0 or gid >= len(names):
                raise ValueError("packed table is inconsistent")
            total += actions[gid]
        if len(names) != len(actions) or len(set(names)) != len(names) or 0 in actions \
                or len(table.regret) != total or len(table.strat) != total:
            raise ValueError("packed table is inconsistent")
        table.groups = {name: gid for gid, name in enumerate(names)}
        bits = _MIN_BITS
        while len(table.nodes) * 10 > (1 << bits) * 6:
            bits += 1
        table._alloc(bits)
        table._reindex()
        if len(set(table.nodes)) != len(table.nodes):
            raise ValueError("packed table repeats an infoset")
        return table


class Changes:
    """What one worker changed since it forked: pre-update values of the infosets it touched, in flat buffers.

    Infosets that existed at the fork are recorded on first touch (``seen`` is a byte per value slot).
    Infosets the worker created sit after ``base_len`` in the buffers, so they need no record: their
    whole value is the change. ``export`` turns it into bytes that pickle cheaply and carry no objects.
    """

    __slots__ = ("base_len", "base_nodes", "base_groups", "seen", "nodes", "offs", "pre_regret", "pre_strat")

    def __init__(self, table: NodeTable) -> None:
        self.base_len, self.base_nodes, self.base_groups = len(table.regret), len(table.nodes), len(table.group_names)
        self.seen = bytearray(self.base_len)
        self.nodes, self.offs = array("q"), array("I")
        self.pre_regret, self.pre_strat = array("d"), array("d")

    def record(self, node: int, off: int, n: int, regret: array, strat: array) -> None:
        """Call before the infoset at ``off`` is first changed."""
        self.seen[off] = 1
        self.nodes.append(node)
        self.offs.append(off)
        self.pre_regret.extend(regret[off:off + n])
        self.pre_strat.extend(strat[off:off + n])

    def export(self, table: NodeTable) -> dict:
        regret, strat, actions = table.regret, table.strat, table.group_actions
        d_regret, d_strat = array("d"), array("d")
        pos = 0
        for node, off in zip(self.nodes, self.offs):
            n = actions[node >> BUCKET_BITS]
            d_regret.extend([a - b for a, b in zip(regret[off:off + n], self.pre_regret[pos:pos + n])])
            d_strat.extend([a - b for a, b in zip(strat[off:off + n], self.pre_strat[pos:pos + n])])
            pos += n
        new_names = table.group_names[self.base_groups:]
        return {"base_groups": self.base_groups,
                "new_groups": "\n".join(new_names).encode("ascii"),
                "new_group_actions": table.group_actions[self.base_groups:].tobytes(),
                "old_nodes": _swap(self.nodes).tobytes(), "old_regret": _swap(d_regret).tobytes(),
                "old_strategy": _swap(d_strat).tobytes(),
                "new_nodes": _swap(table.nodes[self.base_nodes:]).tobytes(),
                "new_regret": _swap(table.regret[self.base_len:]).tobytes(),
                "new_strategy": _swap(table.strat[self.base_len:]).tobytes()}
