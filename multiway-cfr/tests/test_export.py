import gzip
import json
import struct

from multiway_cfr import abstraction, export
from multiway_cfr.game import DEFAULT_CONFIG


def parse(payload: bytes):
    assert payload[:4] == export.MAGIC
    (size,) = struct.unpack("<I", payload[4:8])
    head = json.loads(payload[8:8 + size])
    at, nodes = 8 + size, {}
    while at < len(payload):
        seat, hlen = payload[at], payload[at + 1]
        history = payload[at + 2:at + 2 + hlen].decode()
        n_actions, n_buckets = struct.unpack("<BH", payload[at + 2 + hlen:at + 5 + hlen])
        at += 5 + hlen
        nodes[(seat, history)] = (n_actions, n_buckets, payload[at:at + n_actions * n_buckets])
        at += n_actions * n_buckets
    return head, nodes


def test_pack_round_trips_and_drops_untrained_rows():
    strategy = {
        "0:5:": [0.7, 0.2, 0.1],
        "0:2:": [0.1, 0.1, 0.8],
        "0:9:": [1 / 3] * 3,  # never trained: uniform
        "1:3:f": [0.25, 0.75],
    }
    head, nodes = parse(export.pack(strategy, DEFAULT_CONFIG, iterations=42, saved_at=7))
    assert (head["iterations"], head["infosets"], head["dropped_untrained"], head["exported_at"]) == (42, 3, 1, 7)
    n_actions, n_buckets, rows = nodes[(0, "")]
    assert (n_actions, n_buckets) == (3, 6)  # buckets 0..5; the uniform bucket 9 was dropped
    assert list(rows[5 * 3:6 * 3]) == [178, 51, 26]
    assert set(rows[0:3]) == {export.MISSING}  # bucket 0 was never seen
    assert nodes[(1, "f")][2][3 * 2:4 * 2] == bytes([64, 191])


def test_header_carries_the_abstraction_constants():
    head, _ = parse(export.pack({"0:0:": [0.9, 0.1]}, DEFAULT_CONFIG))
    assert head["decks"] == abstraction._DECKS
    assert head["cutoffs"]["3"] == abstraction._cutoffs(3)
    assert head["cfg"]["players"] == 3
    assert (head["version"], head["abstraction"]) == (export.FORMAT_VERSION, abstraction.signature())


def test_export_writes_gzip(tmp_path):
    import pickle
    from dataclasses import asdict
    source = tmp_path / "s.pkl"
    source.write_bytes(pickle.dumps({"cfg": asdict(DEFAULT_CONFIG), "strategy": {"0:1:": [0.8, 0.2]}}))
    out = tmp_path / "b.mwb.gz"
    summary = export.export(source, out, iterations=5, trust_unsigned=True)
    assert summary["infosets"] == 1 and gzip.decompress(out.read_bytes())[:4] == export.MAGIC


def _write(tmp_path, **extra):
    import pickle
    from dataclasses import asdict
    path = tmp_path / "s.pkl"
    path.write_bytes(pickle.dumps({"cfg": asdict(DEFAULT_CONFIG), "strategy": {"0:1:": [0.8, 0.2]}, **extra}))
    return path


def test_export_refuses_unsigned_or_mismatched_strategies(tmp_path):
    import pytest
    out = tmp_path / "b.mwb.gz"
    with pytest.raises(export.UnsignedStrategy, match="no abstraction signature"):
        export.export(_write(tmp_path), out)
    with pytest.raises(export.UnsignedStrategy, match="trained under abstraction"):
        export.export(_write(tmp_path, abstraction="000000000000"), out)
    assert not out.exists()


def test_signed_and_trusted_exports_record_the_signature(tmp_path):
    out = tmp_path / "b.mwb.gz"
    signed = export.export(_write(tmp_path, abstraction=abstraction.signature()), out)
    assert (signed["abstraction"], signed["signed"]) == (abstraction.signature(), True)
    trusted = export.export(_write(tmp_path), out, trust_unsigned=True)
    assert trusted["signed"] is False


def test_export_from_a_compact_table_matches_the_strategy_dict_export():
    from multiway_cfr.merge import rounded_average
    from multiway_cfr.table import NodeTable
    sums = {"0:5:": [7.0, 2.0, 1.0], "0:2:": [1.0, 1.0, 8.0], "0:9:": [0.0, 0.0, 0.0], "1:3:f": [1.0, 3.0],
            "0:40:cr": [1.0, 1.0, 1.0], "2:1:": [3.0, 1.0]}
    table = NodeTable.from_legacy({k: ([0.0] * len(v), v) for k, v in sums.items()})
    strategy = {k: rounded_average(v) for k, v in sums.items()}
    assert export.pack_table(table, DEFAULT_CONFIG, 42, 7) == export.pack(strategy, DEFAULT_CONFIG, 42, 7)
