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


def test_export_writes_gzip(tmp_path):
    import pickle
    from dataclasses import asdict
    source = tmp_path / "s.pkl"
    source.write_bytes(pickle.dumps({"cfg": asdict(DEFAULT_CONFIG), "strategy": {"0:1:": [0.8, 0.2]}}))
    out = tmp_path / "b.mwb.gz"
    summary = export.export(source, out, iterations=5)
    assert summary["infosets"] == 1 and gzip.decompress(out.read_bytes())[:4] == export.MAGIC
