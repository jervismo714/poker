import random

import pytest

from multiway_cfr import abstraction
from multiway_cfr.game import Config, initial_state
from multiway_cfr.mccfr import MCCFR, Node
from multiway_cfr.merge import MergeError, merge, write_checkpoint, write_strategy
from multiway_cfr.train import load_checkpoint, load_strategy, save_checkpoint

CFG = Config(players=3)


def train(nodes, iteration, seed, iterations=40):
    """Resume a solver from ``nodes`` and train, like one machine would."""
    rng = random.Random(seed)
    solver = MCCFR(lambda: initial_state(rng, CFG), 3, seed=seed, prune_after=10**9)
    solver.iteration = iteration
    for key, (reg, strat) in nodes.items():
        node = solver.nodes[key] = Node(len(reg))
        node.regret_sum, node.strategy_sum = list(reg), list(strat)
    solver.train(iterations)
    return solver


def snapshot(solver):
    return {k: (list(n.regret_sum), list(n.strategy_sum)) for k, n in solver.nodes.items()}


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    d = tmp_path_factory.mktemp("ckpt")
    base = train({}, 0, seed=1)
    a = train(snapshot(base), base.iteration, seed=2)
    b = train(snapshot(base), base.iteration, seed=3)
    paths = {}
    for name, solver in (("base", base), ("a", a), ("b", b)):
        paths[name] = d / f"{name}.ckpt"
        save_checkpoint(solver, CFG, paths[name])
    return paths, base, a, b


def test_merge_adds_each_machines_new_work(runs):
    paths, base, a, b = runs
    state = merge([paths["a"], paths["b"]], paths["base"])
    for key, (reg, strat) in state["nodes"].items():
        for i in range(len(reg)):
            def val(solver, idx):
                node = solver.nodes.get(key)
                return 0.0 if node is None else (node.regret_sum, node.strategy_sum)[idx][i]
            want_strat = val(a, 1) + val(b, 1) - val(base, 1)
            assert strat[i] == pytest.approx(want_strat)
            assert reg[i] == pytest.approx(max(val(a, 0) + val(b, 0) - val(base, 0), 0.0))
    assert state["iteration"] == a.iteration  # both advanced by the same amount
    assert set(state["nodes"]) == set(a.nodes) | set(b.nodes)


def test_merged_checkpoint_loads_and_resumes(runs, tmp_path):
    paths, *_ = runs
    out = tmp_path / "merged.ckpt"
    write_checkpoint(merge([paths["a"], paths["b"]], paths["base"]), out)
    nodes, iteration, cfg = load_checkpoint(out)
    assert cfg == CFG
    solver = train(nodes, iteration, seed=9, iterations=10)
    assert solver.iteration == iteration + 10


def test_strategy_export_is_playable(runs, tmp_path):
    paths, *_ = runs
    out = tmp_path / "s.pkl"
    write_strategy(merge([paths["a"]], paths["base"]), out)
    strategy, cfg = load_strategy(out)
    assert cfg == CFG
    assert all(sum(p) == pytest.approx(1.0, abs=1e-3) for p in strategy.values())


def test_rejects_checkpoint_not_descended_from_base(runs, tmp_path):
    paths, *_ = runs
    stranger = train({}, 0, seed=77, iterations=80)
    other = tmp_path / "stranger.ckpt"
    save_checkpoint(stranger, CFG, other)
    with pytest.raises(MergeError, match="not a descendant"):
        merge([other], paths["base"])


def test_rejects_different_config(runs, tmp_path):
    paths, base, *_ = runs
    other = tmp_path / "heads.ckpt"
    save_checkpoint(base, Config(players=4), other)
    with pytest.raises(MergeError, match="config differs"):
        merge([paths["a"], other], paths["base"])


def test_rejects_different_abstraction(runs, tmp_path):
    import pickle
    paths, *_ = runs
    state = pickle.loads(paths["a"].read_bytes())
    state["abstraction"] = "000000000000"
    other = tmp_path / "old_abs.ckpt"
    other.write_bytes(pickle.dumps(state))
    with pytest.raises(MergeError, match="abstraction differs"):
        merge([other], paths["base"])


def test_legacy_checkpoint_without_abstraction_key_merges(runs, tmp_path):
    import pickle
    paths, *_ = runs
    legacy = {}
    for name in ("base", "a"):
        state = pickle.loads(paths[name].read_bytes())
        del state["abstraction"]  # what checkpoints from before this key existed look like
        legacy[name] = tmp_path / f"legacy_{name}.ckpt"
        legacy[name].write_bytes(pickle.dumps(state))
    state = merge([legacy["a"]], legacy["base"])
    assert state["iteration"] > 0 and "abstraction" not in state


def test_average_without_base(runs):
    paths, _, a, b = runs
    state = merge([paths["a"], paths["b"]])
    key = next(k for k in a.nodes if k in b.nodes)
    want = [(x + y) / 2 for x, y in zip(a.nodes[key].strategy_sum, b.nodes[key].strategy_sum)]
    assert state["nodes"][key][1] == pytest.approx(want)


def test_strategy_pkl_is_rejected(runs, tmp_path):
    import pickle
    bad = tmp_path / "strategy.pkl"
    bad.write_bytes(pickle.dumps({"cfg": {}, "strategy": {}}))
    with pytest.raises(MergeError, match="not a training checkpoint"):
        merge([bad])


def test_signature_is_stable():
    assert abstraction.signature() == abstraction.signature()
