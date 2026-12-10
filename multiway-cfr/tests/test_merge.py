import random

import pytest

from multiway_cfr import abstraction
from multiway_cfr.game import Config, initial_state
from multiway_cfr.mccfr import MCCFR
from multiway_cfr.merge import MergeError, merge, write_checkpoint, write_strategy
from multiway_cfr.table import NodeTable
from multiway_cfr.train import load_checkpoint, load_strategy, save_checkpoint

CFG = Config(players=3)


def train(nodes, iteration, seed, iterations=40):
    """Resume a solver from ``nodes`` and train, like one machine would."""
    rng = random.Random(seed)
    solver = MCCFR(lambda: initial_state(rng, CFG), 3, seed=seed, prune_after=10**9)
    solver.iteration = iteration
    for key, (reg, strat) in nodes.items():
        solver.nodes[key] = (list(reg), list(strat))
    solver.train(iterations)
    return solver


def snapshot(solver):
    return {k: (list(n.regret_sum), list(n.strategy_sum)) for k, n in solver.nodes.items()}


def plain(state):
    nodes = state["nodes"]
    return dict(nodes.pairs()) if isinstance(nodes, NodeTable) else nodes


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
    for key, (reg, strat) in plain(state).items():
        for i in range(len(reg)):
            def val(solver, idx):
                node = solver.nodes.get(key)
                return 0.0 if node is None else (node.regret_sum, node.strategy_sum)[idx][i]
            want_strat = val(a, 1) + val(b, 1) - val(base, 1)
            assert strat[i] == pytest.approx(want_strat)
            assert reg[i] == pytest.approx(max(val(a, 0) + val(b, 0) - val(base, 0), 0.0))
    assert state["iteration"] == a.iteration  # both advanced by the same amount
    assert set(plain(state)) == set(a.nodes) | set(b.nodes)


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
    assert plain(state)[key][1] == pytest.approx(want)


def test_strategy_pkl_is_rejected(runs, tmp_path):
    import pickle
    bad = tmp_path / "strategy.pkl"
    bad.write_bytes(pickle.dumps({"cfg": {}, "strategy": {}}))
    with pytest.raises(MergeError, match="not a training checkpoint"):
        merge([bad])


def test_signature_is_stable():
    assert abstraction.signature() == abstraction.signature()


def test_same_file_twice_is_refused(runs):
    paths, *_ = runs
    with pytest.raises(MergeError, match="more than once"):
        merge([paths["a"], paths["a"]], paths["base"])


def test_renamed_copy_is_refused(runs, tmp_path):
    import shutil
    paths, *_ = runs
    copy = tmp_path / "a_copy.ckpt"
    shutil.copy(paths["a"], copy)
    with pytest.raises(MergeError, match="identical contents"):
        merge([paths["a"], copy], paths["base"])


def test_truncated_checkpoint_is_refused(runs, tmp_path):
    import pickle
    paths, *_ = runs
    state = pickle.loads(paths["a"].read_bytes())
    keep = list(state["nodes"])[: len(state["nodes"]) // 10]
    state["nodes"] = {k: state["nodes"][k] for k in keep}
    truncated = tmp_path / "truncated.ckpt"
    truncated.write_bytes(pickle.dumps(state))
    with pytest.raises(MergeError, match="missing some of the base"):
        merge([truncated], paths["base"])


def test_stale_base_is_refused(runs, tmp_path):
    from multiway_cfr.merge import fingerprint, state_fingerprint
    paths, base, a, b = runs
    round1 = tmp_path / "round1.ckpt"
    write_checkpoint(merge([paths["a"], paths["b"]], paths["base"]), round1)
    nodes, iteration, _ = load_checkpoint(round1)
    c = train(nodes, iteration, seed=11)
    round1_fp = fingerprint(iteration, nodes)
    resumed = tmp_path / "c.ckpt"
    save_checkpoint(c, CFG, resumed, base_fp=round1_fp)

    with pytest.raises(MergeError, match="different base"):
        merge([resumed], paths["base"])  # round 0 base: would count round 1 twice
    assert merge([resumed], round1)["iteration"] == c.iteration

    import pickle
    assert state_fingerprint(pickle.loads(round1.read_bytes())) == round1_fp


def test_fingerprint_ignores_key_order():
    from multiway_cfr.merge import fingerprint
    nodes = {"a": ([1.0], [2.0]), "b": ([0.0], [3.5])}
    assert fingerprint(5, nodes) == fingerprint(5, dict(reversed(list(nodes.items()))))
    assert fingerprint(5, nodes) != fingerprint(6, nodes)


def test_base_that_already_has_a_root_is_accepted(runs, tmp_path):
    """Round 0 where the shared base is itself a resumed training checkpoint."""
    from multiway_cfr.merge import fingerprint
    paths, base, *_ = runs
    root = fingerprint(5, {"x": ([0.0], [1.0])})  # root the base's own run was started from
    base2 = tmp_path / "base2.ckpt"
    save_checkpoint(base, CFG, base2, base_fp=root)
    nodes, iteration, _ = load_checkpoint(base2)
    mine = train(nodes, iteration, seed=21)
    mine_path = tmp_path / "mine.ckpt"
    save_checkpoint(mine, CFG, mine_path, base_fp=root)  # inherited, as train.main does
    assert merge([mine_path], base2)["iteration"] == mine.iteration


def test_compact_merge_matches_the_classic_merge_exactly(runs, tmp_path):
    paths, *_ = runs
    for inputs, base in (([paths["a"], paths["b"]], paths["base"]), ([paths["a"], paths["b"]], None)):
        new, old = merge(inputs, base), merge(inputs, base, compact=False)
        assert isinstance(new["nodes"], NodeTable) and isinstance(old["nodes"], dict)
        assert dict(new["nodes"].pairs()) == {k: (list(r), list(s)) for k, (r, s) in old["nodes"].items()}
        assert list(new["nodes"]) == list(old["nodes"])  # same infoset order too
        assert {k: v for k, v in new.items() if k != "nodes"} == {k: v for k, v in old.items() if k != "nodes"}
        for kind, writer in (("ckpt", write_checkpoint), ("pkl", write_strategy)):
            writer(new, tmp_path / f"new.{kind}")
            writer(old, tmp_path / f"old.{kind}")
        import pickle
        load = lambda name: pickle.loads((tmp_path / name).read_bytes())  # plain pickle: any old reader works
        assert load("new.pkl") == load("old.pkl") and list(load("new.pkl")["strategy"]) == list(load("old.pkl")["strategy"])
        assert load("new.ckpt") == load("old.ckpt")


def test_compact_merge_writes_a_packed_checkpoint_on_request(runs, tmp_path):
    from multiway_cfr.merge import load_raw
    paths, *_ = runs
    state = merge([paths["a"]], paths["base"])
    write_checkpoint(state, tmp_path / "p.ckpt", packed=True)
    again = load_raw(tmp_path / "p.ckpt", compact=True)
    assert dict(again["nodes"].pairs()) == dict(state["nodes"].pairs())
    with pytest.raises(ValueError):
        write_checkpoint(merge([paths["a"]], paths["base"], compact=False), tmp_path / "x.ckpt", packed=True)


def test_compact_merge_refuses_what_the_classic_merge_refuses(runs, tmp_path):
    import pickle
    paths, *_ = runs
    state = pickle.loads(paths["a"].read_bytes())
    keep = list(state["nodes"])[: len(state["nodes"]) // 10]
    state["nodes"] = {k: state["nodes"][k] for k in keep}
    truncated = tmp_path / "truncated.ckpt"
    truncated.write_bytes(pickle.dumps(state))
    with pytest.raises(MergeError, match="missing some of the base"):
        merge([truncated], paths["base"])
    shrunk = pickle.loads(paths["a"].read_bytes())
    key = next(iter(shrunk["nodes"]))
    shrunk["nodes"][key] = (shrunk["nodes"][key][0], [-5.0] * len(shrunk["nodes"][key][1]))
    path = tmp_path / "shrunk.ckpt"
    path.write_bytes(pickle.dumps(shrunk))
    with pytest.raises(MergeError, match="strategy sums shrank"):
        merge([path], paths["base"])
    nan = pickle.loads(paths["a"].read_bytes())
    nan["nodes"][key] = ([float("nan")] * len(nan["nodes"][key][0]), nan["nodes"][key][1])
    path = tmp_path / "nan.ckpt"
    path.write_bytes(pickle.dumps(nan))
    with pytest.raises(MergeError, match="non-finite"):
        merge([path], paths["base"])
