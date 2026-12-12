"""Co-training workflow against an in-memory stand-in for the GitHub release."""

import pickle
import random
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from multiway_cfr import merge as merge_tool
from multiway_cfr.cotrain import ledger, machine, store, workflow
from multiway_cfr.cotrain.github import AlreadyExists
from multiway_cfr.game import Config, initial_state
from multiway_cfr.mccfr import MCCFR
from multiway_cfr.train import save_checkpoint

CFG = Config(players=3)


class FakeRelease:
    """In-memory stand-in for the release. ``before_upload`` lets a test act at a chosen moment."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir()
        self.labels: dict[str, str] = {}
        self.before_upload = None

    def ensure(self, create: bool = False) -> dict:
        return {"id": 1}

    def assets(self) -> dict:
        return {p.name: {"name": p.name, "url": str(p), "size": p.stat().st_size,
                         "label": self.labels.get(p.name, "")} for p in self.folder.iterdir()}

    def download(self, asset: dict, dest: Path) -> None:
        shutil.copyfile(asset["url"], dest)

    def upload(self, path: Path, name: str, label: str = "") -> None:
        if self.before_upload:
            self.before_upload(name)
        if (self.folder / name).exists():
            raise AlreadyExists(name)
        shutil.copyfile(path, self.folder / name)
        self.labels[name] = label

    def delete(self, asset: dict) -> None:
        Path(asset["url"]).unlink(missing_ok=True)

    def rename(self, asset: dict, new_name: str) -> None:
        Path(asset["url"]).rename(self.folder / new_name)


def put(release: FakeRelease, name: str, data: bytes) -> None:
    (release.folder / name).write_bytes(data)


def trained_checkpoint(path: Path, seed: int, resume: Path | None = None, iterations: int = 40) -> None:
    rng = random.Random(seed)
    base_fp = None
    solver = MCCFR(lambda: initial_state(rng, CFG), 3, seed=seed, prune_after=10**9)
    if resume:
        state = merge_tool.load_raw(resume)
        solver.iteration = state["iteration"]
        base_fp = state.get("base_fp") or merge_tool.state_fingerprint(state)  # as train.py does
        for key, (reg, strat) in state["nodes"].items():
            solver.nodes[key] = (list(reg), list(strat))
    solver.train(iterations)
    save_checkpoint(solver, CFG, path, base_fp)


def test_names_round_trip():
    name = store.contrib_name(3, "Friend_PC")
    found = store.contributions({name: {}, "base-v0003.ckpt.xz": {}, "junk": {}})
    assert [(c.base_version, c.who) for c in found] == [(3, "Friend_PC")]
    assert store.bases({"base-v0002.ckpt.xz": {}, "base-v0010.ckpt.xz": {}}) == [2, 10]
    assert store.clean_name("Jervis M.") == "Jervis_M"


def test_default_workers_is_one_without_fork(monkeypatch):
    monkeypatch.setattr(machine, "can_fork", lambda: False)
    assert machine.default_workers(64, 2_000_000) == 1


def test_init_merge_and_stale_rebase(tmp_path):
    release = FakeRelease(tmp_path / "release")
    work = tmp_path / "work"
    base = tmp_path / "base.ckpt"
    trained_checkpoint(base, seed=1)
    workflow.init(release, base, work)

    # two machines train from v1; one more finishes only after v2 exists
    paths = {}
    for who, seed in (("jervis", 2), ("friend", 3), ("late", 4)):
        paths[who] = tmp_path / f"{who}.ckpt"
        trained_checkpoint(paths[who], seed, resume=base)
    for who in ("jervis", "friend"):
        workflow.submit(release, paths[who], work, who, None)
    workflow.merge(release, work, force=True)
    assert store.bases(release.assets()) == [1, 2]
    assert not store.contributions(release.assets())

    workflow.submit(release, paths["late"], work, "late", 1)  # trained on v1, v2 is current
    workflow.merge(release, work, force=True)
    assets = release.assets()
    assert store.bases(assets) == [1, 2, 3]  # the three newest are kept
    assert store.STRATEGY in assets

    final = tmp_path / "final.ckpt"
    store.unpack(workflow._fetch(release, assets, store.base_name(3), work), final)
    state = merge_tool.load_raw(final)
    expected = merge_tool.merge([paths["jervis"], paths["friend"], paths["late"]], base, compact=False)
    assert state["iteration"] == 120  # two merge rounds of 40 iterations on top of the base's 40
    assert state["nodes"].keys() == expected["nodes"].keys()
    for key, (_, strat) in expected["nodes"].items():  # strategy sums add up however the merges are ordered
        assert state["nodes"][key][1] == pytest.approx(strat)


def test_classic_and_compact_cotrain_merges_agree(tmp_path):
    base = tmp_path / "base.ckpt"
    trained_checkpoint(base, seed=1)
    mine = tmp_path / "mine.ckpt"
    trained_checkpoint(mine, 2, resume=base)
    merged = {}
    for classic in (False, True):
        release = FakeRelease(tmp_path / f"release{classic}")
        workflow.init(release, base, tmp_path / f"work{classic}")
        workflow.submit(release, mine, tmp_path / f"work{classic}", "me", None)
        workflow.merge(release, tmp_path / f"work{classic}", force=True, classic=classic)
        assets = release.assets()
        out = tmp_path / f"final{classic}.ckpt"
        store.unpack(workflow._fetch(release, assets, store.base_name(2), tmp_path / f"work{classic}"), out)
        merged[classic] = merge_tool.load_raw(out)
    assert merged[False]["nodes"] == merged[True]["nodes"] and merged[False]["iteration"] == merged[True]["iteration"]


def test_max_infosets_is_limited_by_the_merge_as_well_as_training():
    assert machine.max_infosets(12, classic_merge=True) < machine.max_infosets(12) < int(12 * 0.8 / machine.GB_PER_MILLION_INFOSETS * 1e6) + 1
    assert machine.max_infosets(12) > 4_000_000  # the compact merge lifts the old ~4M ceiling
    assert machine.merge_ram_needed_gb(2_000_000) < machine.merge_ram_needed_gb(2_000_000, classic=True)


def test_merge_with_nothing_pending(tmp_path, capsys):
    release = FakeRelease(tmp_path / "release")
    base = tmp_path / "base.ckpt"
    trained_checkpoint(base, seed=1)
    workflow.init(release, base, tmp_path / "work")
    workflow.merge(release, tmp_path / "work", force=True)
    assert "nothing to merge" in capsys.readouterr().out


def _round_stub(monkeypatch, seeds):
    """Stand in for the trainer subprocess: train the round's checkpoint a little."""
    def fake_run(cmd, env=None):
        mine = Path(cmd[cmd.index("--checkpoint") + 1])
        trained_checkpoint(mine, next(seeds), resume=mine)
        return subprocess.CompletedProcess(cmd, 0)
    monkeypatch.setattr(workflow.subprocess, "run", fake_run)


def _start(tmp_path):
    release = FakeRelease(tmp_path / "release")
    base = tmp_path / "base.ckpt"
    trained_checkpoint(base, seed=1)
    workflow.init(release, base, tmp_path / "work")
    return release, base


def test_interrupted_upload_is_not_counted_twice(tmp_path, monkeypatch):
    release, base = _start(tmp_path)
    work = tmp_path / "work"
    _round_stub(monkeypatch, iter(range(10, 20)))
    real_upload = workflow._upload_finished
    calls = []

    def interrupted(*args):
        calls.append(1)
        if len(calls) == 1:
            raise KeyboardInterrupt  # stopped right after training finished
        return real_upload(*args)

    monkeypatch.setattr(workflow, "_upload_finished", interrupted)
    with pytest.raises(KeyboardInterrupt):
        workflow.contribute(release, work, "me", 1, 1, False, False)
    assert not store.contributions(release.assets())
    workflow.contribute(release, work, "me", 1, 1, False, False)  # "run the same command again"
    found = store.contributions(release.assets())
    assert len(found) == 2  # the finished round, then one new round trained from the base
    workflow.merge(release, work, force=True)
    final = tmp_path / "final.ckpt"
    store.unpack(workflow._fetch(release, release.assets(), store.base_name(2), work), final)
    # base 40 iterations + two independent rounds of 40 each, merged in one go: 40 + 40
    assert merge_tool.load_raw(final)["iteration"] == 80


def test_half_finished_merge_is_not_merged_again(tmp_path):
    release, base = _start(tmp_path)
    work = tmp_path / "work"
    mine = tmp_path / "mine.ckpt"
    trained_checkpoint(mine, 2, resume=base)
    workflow.submit(release, mine, work, "me", 1)

    class Crash(Exception):
        pass

    real_cleanup = workflow._finish_cleanup
    state = {"first": True}

    def crashing(release_, workdir, dry_run):
        if state["first"] is False and not dry_run:
            state["first"] = None
            raise Crash
        state["first"] = False if state["first"] is True else state["first"]
        return real_cleanup(release_, workdir, dry_run)

    workflow._finish_cleanup = crashing
    try:
        with pytest.raises(Crash):
            workflow.merge(release, work, force=True)  # stops after v2 is published, before clean-up
    finally:
        workflow._finish_cleanup = real_cleanup
    assert store.bases(release.assets()) == [1, 2] and store.contributions(release.assets())
    workflow.merge(release, work, force=True)  # must only clean up, not add the work a second time
    assert not store.contributions(release.assets())
    assert store.bases(release.assets()) == [1, 2]
    final = tmp_path / "final.ckpt"
    store.unpack(workflow._fetch(release, release.assets(), store.base_name(2), work), final)
    assert merge_tool.load_raw(final)["iteration"] == 80
    status_meta = workflow._base_meta(release, release.assets(), 2, work)
    assert status_meta["contributors"] == {"me": 40}


def test_bad_contribution_is_set_aside(tmp_path, capsys):
    release, base = _start(tmp_path)
    work = tmp_path / "work"
    good, bad = tmp_path / "good.ckpt", tmp_path / "bad.ckpt"
    trained_checkpoint(good, 2, resume=base)
    trained_checkpoint(bad, 3)  # not trained from the shared base
    workflow.submit(release, good, work, "good", 1)
    workflow.submit(release, bad, work, "bad", 1)
    workflow.merge(release, work, force=True)
    names = set(release.assets())
    assert any(n.startswith("rejected-contrib-v0001-bad") for n in names)
    assert store.bases(release.assets()) == [1, 2]
    workflow.merge(release, work, force=True)  # later merges are not blocked
    assert "nothing to merge" in capsys.readouterr().out


def test_orphan_contribution_is_set_aside(tmp_path):
    release, base = _start(tmp_path)
    work = tmp_path / "work"
    first, late = tmp_path / "first.ckpt", tmp_path / "late.ckpt"
    trained_checkpoint(first, 2, resume=base)
    trained_checkpoint(late, 3, resume=base)
    workflow.submit(release, first, work, "first", 1)
    workflow.merge(release, work, force=True)  # v2 exists
    workflow.submit(release, late, work, "late", 1)
    for name in list(release.assets()):  # v1 gets lost
        if name == store.base_name(1) or name.startswith("base-v0001."):
            release.delete(release.assets()[name])
    workflow.merge(release, work, force=True)
    names = set(release.assets())
    assert any(n.startswith("orphan-contrib-v0001-late") for n in names)
    assert store.bases(release.assets()) == [2]


def test_submit_works_out_the_base_from_the_file(tmp_path):
    release, base = _start(tmp_path)
    work = tmp_path / "work"
    first = tmp_path / "first.ckpt"
    trained_checkpoint(first, 2, resume=base)
    workflow.submit(release, first, work, "a", None)
    workflow.merge(release, work, force=True)
    # a run that kept training the original checkpoint (as the overnight run does)
    second = tmp_path / "second.ckpt"
    trained_checkpoint(second, 3, resume=base)
    workflow.submit(release, second, work, "b", None)
    found = store.contributions(release.assets())
    assert [c.base_version for c in found] == [1]


def test_checkpoints_cannot_run_code(tmp_path):
    class Evil:
        def __reduce__(self):
            return (subprocess.run, (["echo", "pwned"],))

    path = tmp_path / "evil.ckpt"
    path.write_bytes(pickle.dumps({"cfg": {}, "iteration": 0, "nodes": Evil()}))
    with pytest.raises(pickle.UnpicklingError):
        merge_tool.load_raw(path)


def test_bare_options_mean_run():
    from multiway_cfr.cotrain.__main__ import build_parser, with_default_command
    args = build_parser(Path(".")).parse_args(with_default_command(["--minutes", "60"]))
    assert (args.command, args.minutes) == ("run", 60)


def test_common_options_before_command():
    """The cotrain-merge workflow once called ``--repo X merge``, which argparse rejected."""
    from multiway_cfr.cotrain.__main__ import build_parser, with_default_command
    parser = build_parser(Path("."))
    args = parser.parse_args(with_default_command(["--repo", "a/b", "merge", "--dry-run"]))
    assert (args.command, args.repo, args.dry_run) == ("merge", "a/b", True)
    args = parser.parse_args(with_default_command(["--repo=a/b", "--workdir", "w", "status"]))
    assert (args.command, args.repo, args.workdir) == ("status", "a/b", Path("w"))
    args = parser.parse_args(with_default_command(["--repo", "a/b", "--minutes", "5"]))
    assert (args.command, args.repo, args.minutes) == ("run", "a/b", 5)


def _final_iteration(release, work, version, tmp_path):
    final = tmp_path / f"final{version}.ckpt"
    store.unpack(workflow._fetch(release, release.assets(), store.base_name(version), work), final)
    return merge_tool.load_raw(final)["iteration"]


def test_crash_after_checkpoint_uploaded_before_meta(tmp_path, monkeypatch):
    """The failing case of the first review: the file is up, the process dies, the user re-runs."""
    release, base = _start(tmp_path)
    work = tmp_path / "work"
    _round_stub(monkeypatch, iter(range(10, 20)))

    def die_on_meta(name):
        if name.endswith(".json") and name.startswith("contrib-"):
            raise KeyboardInterrupt

    release.before_upload = die_on_meta
    with pytest.raises(KeyboardInterrupt):
        workflow.contribute(release, work, "me", 1, 1, False, False)
    assert len(store.contributions(release.assets())) == 1  # uploaded, then the process died
    release.before_upload = None
    workflow.contribute(release, work, "me", 1, 1, False, False)  # "run the same command again"
    assert len(store.contributions(release.assets())) == 2
    workflow.merge(release, work, force=True)
    assert _final_iteration(release, work, 2, tmp_path) == 80  # not 120: nothing counted twice


def test_crash_between_meta_and_checkpoint(tmp_path):
    release, base = _start(tmp_path)
    work = tmp_path / "work"
    mine = tmp_path / "mine.ckpt"
    trained_checkpoint(mine, 2, resume=base)
    workflow.submit(release, mine, work, "me", 1)

    def die_on_checkpoint(name):
        if name == store.base_name(2):
            raise KeyboardInterrupt

    release.before_upload = die_on_checkpoint
    with pytest.raises(KeyboardInterrupt):
        workflow.merge(release, work, force=True)
    release.before_upload = None
    assert store.bases(release.assets()) == [1]
    assert any(n.startswith("base-v0002.") for n in release.assets())  # the stray meta
    workflow.merge(release, work, force=True)
    assert _final_iteration(release, work, 2, tmp_path) == 80
    assert workflow._base_meta(release, release.assets(), 2, work)["contributors"] == {"me": 40}


def test_two_mergers_cannot_corrupt_each_other(tmp_path):
    release, base = _start(tmp_path)
    work_a, work_b = tmp_path / "wa", tmp_path / "wb"
    for who, seed in (("one", 2), ("two", 3)):
        path = tmp_path / f"{who}.ckpt"
        trained_checkpoint(path, seed, resume=base)
        if who == "one":
            workflow.submit(release, path, work_a, who, 1)
        else:
            second = path
    fired = []

    def rival(name):
        """While A is about to publish v2, "two" arrives and B merges everything and wins."""
        if name == store.base_name(2) and not fired:
            fired.append(1)
            release.before_upload = None
            workflow.submit(release, second, work_b, "two", 1)
            workflow.merge(release, work_b, force=True)

    release.before_upload = rival
    workflow.merge(release, work_a, force=True)  # A loses the race at its commit point
    release.before_upload = None
    assets = release.assets()
    assert not store.contributions(assets)  # both consumed, exactly once
    (tmp_path / "w").mkdir()
    meta = workflow._base_meta(release, assets, 2, tmp_path / "w")
    assert meta["contributors"] == {"one": 40, "two": 40}
    assert sorted(meta["consumed"]) and len(meta["consumed"]) == 2
    assert [n for n in assets if n.startswith("base-v0002.") and n.endswith(".json")] == [
        f"base-v0002.{assets[store.base_name(2)]['label']}.json"]  # A's meta is gone, B's stays
    assert _final_iteration(release, tmp_path / "w", 2, tmp_path) == 80


def test_corrupt_uploads_are_set_aside(tmp_path):
    release, base = _start(tmp_path)
    work = tmp_path / "work"
    good = tmp_path / "good.ckpt"
    trained_checkpoint(good, 2, resume=base)
    workflow.submit(release, good, work, "good", 1)
    put(release, "contrib-v0001-junk-20261208T000000Z.ckpt.xz", b"not an xz file")
    notdict = tmp_path / "list.ckpt"
    notdict.write_bytes(pickle.dumps([1, 2, 3]))
    store.pack(notdict, tmp_path / "list.xz")
    put(release, "contrib-v0001-list-20261208T000001Z.ckpt.xz", (tmp_path / "list.xz").read_bytes())
    nan = tmp_path / "nan.ckpt"
    state = merge_tool.load_raw(good)
    key = next(iter(state["nodes"]))
    state["nodes"][key] = ([float("nan")] * len(state["nodes"][key][0]), state["nodes"][key][1])
    nan.write_bytes(pickle.dumps(state))
    store.pack(nan, tmp_path / "nan.xz")
    put(release, "contrib-v0001-nan-20261208T000002Z.ckpt.xz", (tmp_path / "nan.xz").read_bytes())

    workflow.merge(release, work, force=True)
    names = set(release.assets())
    assert {f"rejected-contrib-v0001-{w}-2026120{'8T00000'}{i}Z.ckpt.xz" for i, w in enumerate(("junk", "list", "nan"))} <= names
    assert store.bases(release.assets()) == [1, 2]
    assert _final_iteration(release, work, 2, tmp_path) == 80


def test_second_merger_snapshotting_during_first_mergers_commit(tmp_path):
    """The order that broke the first design: B looks at the release while A has published its meta
    but not yet its checkpoint, then A commits, then B carries on."""
    import threading

    release, base = _start(tmp_path)
    one, two = tmp_path / "one.ckpt", tmp_path / "two.ckpt"
    trained_checkpoint(one, 2, resume=base)
    trained_checkpoint(two, 3, resume=base)
    workflow.submit(release, one, tmp_path / "ws", "one", 1)
    a_paused, b_looked, a_done = threading.Event(), threading.Event(), threading.Event()

    def hook(name):
        who = threading.current_thread().name
        if who == "A" and name == store.base_name(2):
            a_paused.set()  # A's meta is up, its checkpoint is not
            assert b_looked.wait(60)
        if who == "B" and name.startswith("base-v0002.") and name.endswith(".json"):
            b_looked.set()  # B has taken its snapshot and is about to publish its own meta
            assert a_done.wait(60)

    release.before_upload = hook
    errors = []

    def run(who, folder):
        try:
            (tmp_path / folder).mkdir()
            workflow.merge(release, tmp_path / folder, force=True)
        except BaseException as exc:  # surface thread failures in the test
            errors.append(exc)
        finally:
            if who == "A":
                a_done.set()

    a = threading.Thread(target=run, args=("A", "wa"), name="A")
    a.start()
    assert a_paused.wait(60)
    workflow.submit(release, two, tmp_path / "ws", "two", 1)  # arrives before B looks
    b = threading.Thread(target=run, args=("B", "wb"), name="B")
    b.start()
    a.join(120)
    b.join(120)
    release.before_upload = None
    assert not errors

    work = tmp_path / "w"
    work.mkdir()
    pending = store.contributions(release.assets())
    assert [c.who for c in pending] == ["two"]  # not deleted unmerged
    assert workflow._base_meta(release, release.assets(), 2, work)["contributors"] == {"one": 40}
    workflow.merge(release, work, force=True)
    assert workflow._base_meta(release, release.assets(), 3, work)["contributors"] == {"one": 40, "two": 40}
    assert _final_iteration(release, work, 3, tmp_path) == 120


def test_deeply_nested_config_is_set_aside(tmp_path):
    release, base = _start(tmp_path)
    work = tmp_path / "work"
    good, deep = tmp_path / "good.ckpt", tmp_path / "deep.ckpt"
    trained_checkpoint(good, 2, resume=base)
    workflow.submit(release, good, work, "good", 1)
    state = merge_tool.load_raw(good)
    nested = []
    for _ in range(300):
        nested = [nested]
    state["cfg"]["players"] = nested
    deep.write_bytes(pickle.dumps(state))
    store.pack(deep, tmp_path / "deep.xz")
    put(release, "contrib-v0001-deep-20261208T000000Z.ckpt.xz", (tmp_path / "deep.xz").read_bytes())
    workflow.merge(release, work, force=True)
    assert any(n.startswith("rejected-contrib-v0001-deep") for n in release.assets())
    assert store.bases(release.assets()) == [1, 2]


def test_missing_strategy_is_republished(tmp_path):
    release, base = _start(tmp_path)
    work = tmp_path / "work"
    mine = tmp_path / "mine.ckpt"
    trained_checkpoint(mine, 2, resume=base)
    workflow.submit(release, mine, work, "me", 1)
    workflow.merge(release, work, force=True)
    release.delete(release.assets()[store.STRATEGY])  # e.g. a merge that stopped right after committing
    workflow.merge(release, work, force=True)
    assert store.STRATEGY in release.assets()


def test_missing_base_meta_stops_everything(tmp_path):
    release, base = _start(tmp_path)
    for name in list(release.assets()):
        if name.endswith(".json"):
            release.delete(release.assets()[name])
    (tmp_path / "work").mkdir(exist_ok=True)
    with pytest.raises(SystemExit):
        workflow.status(release, tmp_path / "work")


def test_ledger_records_who_when_and_cpu_time(tmp_path, monkeypatch):
    release, base = _start(tmp_path)
    work = tmp_path / "work"
    _round_stub(monkeypatch, iter(range(10, 20)))
    workflow.contribute(release, work, "oracle", 1, 3, False, False)
    waiting = workflow.ledger_snapshot(release, work)
    assert [(e["who"], e["merged"]) for e in waiting] == [("oracle", None)]
    assert waiting[0]["finished"] and waiting[0]["cpu_seconds"] is not None
    assert waiting[0]["platform"] == machine.describe()

    workflow.merge(release, work, force=True)
    after = workflow.ledger_snapshot(release, work)  # consumed files are deleted; the ledger remembers them
    assert not store.contributions(release.assets())
    assert [(e["who"], e["merged"], e["iterations"]) for e in after] == [("oracle", 2, 40)]


def test_ledger_keeps_totals_merged_before_it_existed():
    meta = {"contributors": {"old": 100, "new": 40}, "ledger": [{"who": "new", "iterations": 40, "name": "n"}]}
    entries = ledger.collect(meta, 5, [])
    assert [(e["who"], e["iterations"], e["merged"]) for e in entries] == [("new", 40, 5), ("old", 100, 5)]


def test_hourly_spreads_a_batch_over_the_hours_it_trained():
    now = datetime(2026, 12, 9, 12, 30, tzinfo=timezone.utc)
    batch = {"who": "a", "iterations": 200, "finished": "2026-12-09T12:00:00+00:00", "train_seconds": 7200}
    starts, series = ledger.hourly([batch, {"who": "b", "iterations": 5, "finished": None}], now, hours=4)
    assert [s.hour for s in starts] == [9, 10, 11, 12]  # the last bucket is the current hour
    assert series == {"a": [0.0, 100.0, 100.0, 0.0]}  # "b" has no finish time: left out of the timeline


def test_by_machine_totals():
    rows = ledger.by_machine([
        {"who": "a", "name": "x", "iterations": 10, "finished": "2026-12-09T01:00:00+00:00", "cpu_seconds": 3600, "merged": 2},
        {"who": "a", "name": "y", "iterations": 5, "finished": "2026-12-09T03:00:00+00:00", "cpu_seconds": None, "merged": None},
        {"who": "b", "name": "z", "iterations": 99, "finished": None, "cpu_seconds": None, "merged": 2}])
    assert [(r["who"], r["batches"], r["iterations"], r["cpu_seconds"], r["waiting"]) for r in rows] == [
        ("b", 1, 99, None, 0), ("a", 2, 15, 3600, 1)]
    assert rows[1]["last"].hour == 3
