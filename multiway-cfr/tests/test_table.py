import os
import pickle
import random
import subprocess
import sys

import pytest

from multiway_cfr import abstraction, checkpoint, merge as merge_tool, safe_pickle
from multiway_cfr.game import Config, initial_state
from multiway_cfr.mccfr import MCCFR
from multiway_cfr.table import Changes, NodeTable
from multiway_cfr.train import load_checkpoint, load_strategy, read_checkpoint, save_checkpoint, save_strategy

CFG = Config(players=3)


class _ListMCCFR:
    """The list-based solver this storage replaced, kept as the reference for exact equality."""

    def __init__(self, root, players, seed, prune_after):
        self.root, self.players, self.nodes = root, players, {}
        self.rng, self.iteration = random.Random(seed), 0
        self.prune_prob, self.prune_after = 0.9, prune_after

    def train(self, iterations):
        for _ in range(iterations):
            self.iteration += 1
            for traverser in range(self.players):
                self._traverse(self.root(), traverser)

    def _traverse(self, state, traverser):
        if state.is_terminal():
            return state.utility(traverser)
        player, actions = state.to_move, state.legal_actions()
        node = self.nodes.setdefault(state.infoset(player), ([0.0] * len(actions), [0.0] * len(actions)))
        regret, strat_sum = node
        positive = [r if r > 0.0 else 0.0 for r in regret]
        total = sum(positive)
        strategy = [r / total for r in positive] if total > 0.0 else [1.0 / len(positive)] * len(positive)
        if player != traverser:
            for i, p in enumerate(strategy):
                strat_sum[i] = strat_sum[i] + self.iteration * p
            r, acc, choice = self.rng.random(), 0.0, len(actions) - 1
            for i, p in enumerate(strategy):
                acc += p
                if r < acc:
                    choice = i
                    break
            return self._traverse(state.apply(actions[choice]), traverser)
        explore = range(len(actions))
        if (self.iteration > self.prune_after and any(r > 0.0 for r in regret)
                and self.rng.random() < self.prune_prob):
            explore = [i for i in explore if regret[i] > 0.0]
        utils = {i: self._traverse(state.apply(actions[i]), traverser) for i in explore}
        value = sum(strategy[i] * u for i, u in utils.items())
        for i, u in utils.items():
            r = regret[i] + u - value
            regret[i] = r if r > 0.0 else 0.0
        return value


def train(cls, seed, iterations, **kw):
    rng = random.Random(seed)
    solver = cls(lambda: initial_state(rng, CFG), 3, seed=seed, **kw)
    solver.train(iterations)
    return solver


@pytest.fixture(scope="module")
def solver():
    return train(MCCFR, seed=5, iterations=60, prune_after=10)


def legacy(table):
    return {k: (list(r), list(s)) for k, (r, s) in table.pairs()}


def test_training_matches_the_list_layout_exactly():
    ref = train(_ListMCCFR, seed=5, iterations=60, prune_after=10)
    new = train(MCCFR, seed=5, iterations=60, prune_after=10)
    assert legacy(new.nodes) == ref.nodes
    assert new.average_strategy().keys() == ref.nodes.keys()


def test_mapping_interface(solver):
    table = solver.nodes
    key = next(iter(table))
    assert key in table and "9:99:zz" not in table and len(table) == len(list(table))
    view = table[key]
    assert view.regret_sum == table.read(key)[0] and view.strategy_sum == table.read(key)[1]
    copy = NodeTable.from_legacy(legacy(table))
    copy[key] = ([1.0] * len(view.regret_sum), [2.0] * len(view.regret_sum))
    assert copy[key].strategy_sum == [2.0] * len(view.regret_sum)
    with pytest.raises(KeyError):
        table["9:99:zz"]
    with pytest.raises(ValueError):
        copy[key] = ([1.0], [1.0])  # wrong action count for that group
    with pytest.raises(TypeError):
        del copy[key]


def test_floor_regrets():
    table = NodeTable()
    table["0:1:c"] = ([-1.0, 2.0], [0.0, 0.0])
    table["0:2:c"] = ([-3.0, -4.0], [0.0, 0.0])
    table.floor_regrets([table.node_of("0:1:c")[0]])
    assert table.read("0:1:c")[0] == [0.0, 2.0] and table.read("0:2:c")[0] == [-3.0, -4.0]
    table.floor_regrets()
    assert table.read("0:2:c")[0] == [0.0, 0.0]


def test_hash_grows_and_keeps_every_node():
    table = NodeTable()
    for g in range(300):
        for b in range(0, 40, 3):
            table[f"{g % 3}:{b}:h{g}"] = ([float(g)] * 2, [float(b)] * 2)
    assert len(table) == 300 * 14
    assert all(table.read(f"{g % 3}:{b}:h{g}") == ([float(g)] * 2, [float(b)] * 2)
               for g in range(300) for b in range(0, 40, 3))


def test_packed_round_trip(solver):
    packed = pickle.loads(pickle.dumps(solver.nodes.to_packed()))
    again = NodeTable.from_packed(packed)
    assert legacy(again) == legacy(solver.nodes)
    assert list(again) == list(solver.nodes)  # creation order survives
    key = next(iter(again))
    assert again[key].regret_sum == solver.nodes[key].regret_sum


def test_packed_rejects_damage(solver):
    packed = solver.nodes.to_packed()
    with pytest.raises(ValueError):
        NodeTable.from_packed({**packed, "regret": packed["regret"][:-8]})
    with pytest.raises(ValueError):
        NodeTable.from_packed({**packed, "format": 99})
    with pytest.raises(ValueError):
        NodeTable.from_packed({**packed, "nodes": packed["nodes"][:8] * 2})  # repeated infoset


def test_from_legacy_consume_empties_the_source(solver):
    source = legacy(solver.nodes)
    table = NodeTable.from_legacy(source, consume=True)
    assert source == {} and len(table) == len(solver.nodes)
    assert legacy(table) == legacy(solver.nodes)


@pytest.mark.parametrize("size", [0, 1, 2, 3, 2001, 4003])
def test_legacy_stream_loads_like_a_plain_pickle(tmp_path, size):
    table = NodeTable()
    for i in range(size):
        table[f"{i % 3}:{i % 50}:h{i // 50}"] = ([float(i), 0.5], [1.5, float(-i)])
    head = {"cfg": {"players": 3}, "iteration": 7, "abstraction": "sig", "base_fp": "abc"}
    path = tmp_path / "s.ckpt"
    checkpoint.write_legacy(head, table, path)
    state = safe_pickle.loads(path.read_bytes())  # code-free loader: proves no classes are referenced
    assert state == {**head, "nodes": legacy(table)}
    assert list(state) == ["cfg", "iteration", "abstraction", "base_fp", "nodes"]


def test_checkpoint_layouts_are_interchangeable(tmp_path, solver):
    cfg = CFG
    old, new = tmp_path / "legacy.ckpt", tmp_path / "packed.ckpt"
    save_checkpoint(solver, cfg, old, base_fp="fp")
    save_checkpoint(solver, cfg, new, base_fp="fp", packed=True)
    assert new.stat().st_size < old.stat().st_size
    for path in (old, new):
        state = merge_tool.load_raw(path)  # the merge/cotrain readers accept both
        assert state["nodes"] == legacy(solver.nodes) and state["base_fp"] == "fp"
        assert read_checkpoint(path)["abstraction"] == abstraction.signature()
        nodes, iteration, _ = load_checkpoint(path)
        assert iteration == solver.iteration and nodes == legacy(solver.nodes)
        loaded = checkpoint.to_table(checkpoint.read_state(path))
        assert legacy(loaded) == legacy(solver.nodes)
        head, table = checkpoint.load_table(path)  # the loader process used when training resumes
        assert legacy(table) == legacy(solver.nodes) and head["iteration"] == solver.iteration
        assert "nodes" not in head and head["base_fp"] == "fp"
    assert merge_tool.table_fingerprint(solver.iteration, solver.nodes) == \
        merge_tool.state_fingerprint(merge_tool.load_raw(old))


def test_damaged_packed_checkpoint_is_a_merge_error(tmp_path, solver):
    path = tmp_path / "bad.ckpt"
    save_checkpoint(solver, CFG, path, packed=True)
    state = checkpoint.read_state(path)
    state["nodes"]["regret"] = state["nodes"]["regret"][:-8]
    path.write_bytes(pickle.dumps(state))
    with pytest.raises(merge_tool.MergeError):
        merge_tool.load_raw(path)


@pytest.mark.skipif(not hasattr(os, "fork"), reason="parallel training needs fork")
@pytest.mark.parametrize("packed", [False, True])
def test_parallel_training_run_resumes(tmp_path, packed):
    out = tmp_path / "bp.pkl"
    cmd = [sys.executable, "-m", "multiway_cfr.train", "--players", "3", "--minutes", "0.06", "--workers", "2",
           "--round-seconds", "2", "--seed", "3", "--out", str(out), *(["--packed-checkpoint"] if packed else [])]
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([os.path.join(os.path.dirname(__file__), "..", "src"),
                                                        os.environ.get("PYTHONPATH", "")])}
    subprocess.run(cmd, check=True, env=env, capture_output=True)
    first = read_checkpoint(out.with_suffix(".ckpt"))
    assert first["iteration"] > 0 and first["nodes"]
    assert all(min(reg) >= 0.0 for reg, _ in first["nodes"].values())
    subprocess.run(cmd, check=True, env=env, capture_output=True)  # resumes from the checkpoint
    second = read_checkpoint(out.with_suffix(".ckpt"))
    assert second["iteration"] > first["iteration"] and first["nodes"].keys() <= second["nodes"].keys()
    assert second["base_fp"] == merge_tool.state_fingerprint(first) or second.get("base_fp") == first.get("base_fp")


def test_load_table_reports_an_unreadable_file(tmp_path):
    path = tmp_path / "junk.ckpt"
    path.write_bytes(b"not a pickle")
    with pytest.raises(ValueError, match="could not read"):
        checkpoint.load_table(path)


def _worker(base, seed, iterations):
    """A forked worker: its own copy of the table, recording what it changes."""
    rng = random.Random(seed)
    solver = MCCFR(lambda: initial_state(rng, CFG), 3, seed=seed, prune_after=10)
    solver.nodes = NodeTable.from_packed(base.nodes.to_packed())
    solver.iteration = base.iteration
    solver.changes = Changes(solver.nodes)
    solver.train(iterations)
    return solver


def test_worker_deltas_add_up_to_the_workers_work():
    base = train(MCCFR, seed=1, iterations=30, prune_after=10)
    a, b = _worker(base, 2, 40), _worker(base, 3, 40)
    assert len(a.nodes) > len(base.nodes) and len(b.nodes) > len(base.nodes)  # both created infosets
    parent = NodeTable.from_packed(base.nodes.to_packed())
    touched = []
    for w in (a, b):
        delta = pickle.loads(pickle.dumps(w.changes.export(w.nodes)))
        touched += parent.apply_delta(delta)
    parent.floor_regrets(touched)
    want_keys = set(a.nodes) | set(b.nodes)
    assert set(parent) == want_keys
    for key in want_keys:
        regrets, sums = parent.read(key)
        was = base.nodes.read(key)[1] if key in base.nodes else [0.0] * len(sums)
        added = [sum(w.nodes.read(key)[1][i] - was[i] for w in (a, b) if key in w.nodes) for i in range(len(sums))]
        assert sums == pytest.approx([x + y for x, y in zip(was, added)], rel=1e-9, abs=1e-9)
        assert min(regrets) >= 0.0


def test_a_delta_for_one_worker_reproduces_its_table():
    base = train(MCCFR, seed=1, iterations=30, prune_after=10)
    w = _worker(base, 9, 50)
    parent = NodeTable.from_packed(base.nodes.to_packed())
    parent.floor_regrets(parent.apply_delta(w.changes.export(w.nodes)))
    assert set(parent) == set(w.nodes)
    for key in w.nodes:
        for got, want in zip(parent.read(key), w.nodes.read(key)):
            assert got == pytest.approx(want, rel=1e-9, abs=1e-9)


def test_saved_strategy_is_the_rounded_average(tmp_path, solver):
    path = tmp_path / "s.pkl"
    save_strategy(solver, CFG, path)
    strategy, cfg = load_strategy(path)
    assert cfg == CFG and strategy.keys() == set(solver.nodes)
    for key, probs in strategy.items():
        assert probs == [round(p, 4) for p in solver.nodes.average_strategy(*solver.nodes._resolve(key))]
    assert safe_pickle.loads(path.read_bytes())["abstraction"] == abstraction.signature()
