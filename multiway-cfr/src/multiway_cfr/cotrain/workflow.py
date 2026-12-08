"""The co-training commands: init, contribute (the everyday one), merge, status."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .. import merge as merge_tool
from ..train import read_checkpoint
from . import machine, store
from .github import AlreadyExists, GitHubError, Release

SRC_DIR = Path(__file__).resolve().parents[2]


class CoTrainError(SystemExit):
    pass


def _say(text: str) -> None:
    print(text, flush=True)


def _meta(release: Release, assets: dict, name: str, workdir: Path) -> dict:
    asset = assets.get(store.meta_name(name))
    if asset is None:
        return {}
    path = workdir / "meta.json"
    release.download(asset, path)
    return json.loads(path.read_text())


def _fetch(release: Release, assets: dict, name: str, workdir: Path) -> Path:
    """Download an asset into the cache unless it is already there."""
    path = workdir / name
    if not path.exists() or path.stat().st_size != assets[name]["size"]:
        _say(f"downloading {name} ({assets[name]['size'] / 1e6:.0f} MB)...")
        release.download(assets[name], path)
    return path


def _latest(assets: dict) -> int:
    versions = store.bases(assets)
    if not versions:
        raise CoTrainError("there is no shared checkpoint yet: run `python cotrain.py init` first")
    return versions[-1]


def init(release: Release, checkpoint: Path, workdir: Path, force: bool = False) -> None:
    """Publish ``checkpoint`` as version 1 of the shared checkpoint."""
    state = merge_tool.load_raw(checkpoint)
    if store.bases(release.assets() if _exists(release) else {}) and not force:
        raise CoTrainError("a shared checkpoint already exists; use `python cotrain.py status`")
    meta = {"version": 1, "iteration": state["iteration"], "infosets": len(state["nodes"]),
            "abstraction": state.get("abstraction"), "contributors": {},
            "created": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    del state
    workdir.mkdir(parents=True, exist_ok=True)
    packed = workdir / store.base_name(1)
    _say("compressing...")
    store.pack(checkpoint, packed)
    _say(f"uploading {packed.stat().st_size / 1e6:.0f} MB...")
    release.upload(packed, packed.name)
    release.upload(store.write_json(meta, workdir / "meta-upload.json"), store.meta_name(packed.name))
    _say(f"shared checkpoint v1 published: {meta['iteration']:,} iterations, {meta['infosets']:,} infosets")


def _exists(release: Release) -> bool:
    try:
        release.ensure()
    except GitHubError:
        return False
    return True


def contribute(release: Release, workdir: Path, who: str, minutes: float, workers: int | None,
               fresh: bool, merge_after: bool, round_seconds: float = 120.0) -> None:
    assets = release.assets()
    version = _latest(assets)
    base_asset = store.base_name(version)
    info = _meta(release, assets, base_asset, workdir)
    infosets = info.get("infosets", 2_500_000)
    ram = machine.available_ram_gb()
    need = machine.training_ram_needed_gb(infosets)
    if ram < need:
        raise CoTrainError(f"this computer has about {ram:.0f} GB of free memory but the shared "
                           f"checkpoint ({infosets:,} infosets) needs about {need:.0f} GB to train. "
                           "Close other programs or use a bigger computer.")
    workers = workers or machine.default_workers(ram, infosets)
    if not machine.can_fork() and workers > 1:
        raise CoTrainError("this Windows setup can only use 1 worker; see the README for the faster "
                           "WSL2 route")
    _say(f"co-training as '{who}' on shared checkpoint v{version}: {minutes:g} minutes, "
         f"{workers} worker(s), {ram:.0f} GB memory free")

    work = workdir / "round"
    work.mkdir(parents=True, exist_ok=True)
    round_file, mine = work / "round.json", work / "mine.ckpt"
    resuming = (not fresh and mine.exists() and round_file.exists()
                and json.loads(round_file.read_text()).get("base_version") == version)
    if resuming:
        _say("found an unfinished round on this base: continuing it")
    else:
        packed = _fetch(release, assets, base_asset, workdir)
        _say("unpacking...")
        for leftover in work.glob("mine.*"):
            leftover.unlink()
        store.unpack(packed, mine)
        round_file.write_text(json.dumps({"base_version": version}))

    max_infosets = max(int(infosets * 1.05), int(ram * 0.8 / machine.GB_PER_MILLION_INFOSETS * 1e6))
    cmd = [sys.executable, "-u", "-m", "multiway_cfr.train", "--players", "3", "--minutes", str(minutes),
           "--workers", str(workers), "--round-seconds", str(round_seconds), "--max-infosets", str(max_infosets),
           "--out", str(work / "mine.pkl"), "--checkpoint", str(mine)]
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(SRC_DIR), os.environ.get("PYTHONPATH", "")])}
    with machine.keep_awake():
        code = subprocess.run(cmd, env=env).returncode
    if code != 0:
        raise CoTrainError(f"training stopped with an error (code {code}). Your progress is saved: "
                           "run the same command again to continue.")

    state = read_checkpoint(mine)
    gained = state["iteration"] - info.get("iteration", 0)
    meta = {"who": who, "base_version": version, "iterations_added": gained, "minutes": minutes,
            "infosets": len(state["nodes"])}
    del state
    name = store.contrib_name(version, who)
    packed = work / name
    _say("compressing...")
    store.pack(mine, packed)
    _say(f"uploading {packed.stat().st_size / 1e6:.0f} MB...")
    release.upload(packed, name)
    release.upload(store.write_json(meta, work / "meta-upload.json"), store.meta_name(name))
    for leftover in work.glob("*"):
        leftover.unlink()
    _say(f"done: your {gained:,} new iterations are uploaded. Thank you!")
    if merge_after:
        _try_merge(release, workdir)


def _try_merge(release: Release, workdir: Path) -> None:
    assets = release.assets()
    info = _meta(release, assets, store.base_name(_latest(assets)), workdir)
    need = machine.merge_ram_needed_gb(info.get("infosets", 2_500_000))
    if machine.available_ram_gb() < need:
        _say(f"not merging here (needs about {need:.0f} GB free memory). The scheduled GitHub "
             "merge, or a computer with more memory, will do it: `python cotrain.py merge`.")
        return
    merge(release, workdir, force=False)


def merge(release: Release, workdir: Path, force: bool) -> None:
    assets = release.assets()
    current = _latest(assets)
    pending = store.contributions(assets)
    if not pending:
        return _say("nothing to merge: no new contributions")
    info = _meta(release, assets, store.base_name(current), workdir)
    need = machine.merge_ram_needed_gb(info.get("infosets", 2_500_000))
    if not force and machine.available_ram_gb() < need:
        raise CoTrainError(f"merging needs about {need:.0f} GB of free memory here; use a bigger "
                           "computer or pass --force")
    usable = [c for c in pending if c.base_version == current or store.base_name(c.base_version) in assets]
    for c in set(pending) - set(usable):
        _say(f"skipping {c.name}: its base v{c.base_version} is no longer available")
    if not usable:
        return
    _say(f"merging {len(usable)} contribution(s) into v{current} -> v{current + 1}: "
         + ", ".join(sorted({c.who for c in usable})))

    with tempfile.TemporaryDirectory(dir=workdir) as tmp_name:
        tmp = Path(tmp_name)
        base = merge_tool.load_raw(_unpacked(release, assets, store.base_name(current), workdir, tmp))
        merged = {k: (list(r), list(s)) for k, (r, s) in base["nodes"].items()}
        increments, by_person = [], {}
        for version in sorted({c.base_version for c in usable}):
            group = [c for c in usable if c.base_version == version]
            ref = base if version == current else merge_tool.load_raw(
                _unpacked(release, assets, store.base_name(version), workdir, tmp))
            paths = [_unpacked(release, assets, c.name, workdir, tmp) for c in group]
            try:
                gains = merge_tool.add_increments(merged, ref, paths)
            except merge_tool.MergeError as exc:
                raise CoTrainError(f"cannot merge: {exc}")
            increments += gains
            for c, gain in zip(group, gains):
                by_person[c.who] = by_person.get(c.who, 0) + gain
            if ref is not base:
                del ref
        merge_tool.floor_regrets(merged)
        state = {"cfg": base["cfg"], "iteration": base["iteration"] + max(increments, default=0),
                 "nodes": merged, **({"abstraction": base["abstraction"]} if "abstraction" in base else {})}
        new_version = current + 1
        new_ckpt, strategy = tmp / "new.ckpt", tmp / "strategy.pkl"
        merge_tool.write_checkpoint(state, new_ckpt)
        merge_tool.write_strategy(state, strategy)
        contributors = dict(info.get("contributors", {}))
        for who, gain in by_person.items():
            contributors[who] = contributors.get(who, 0) + gain
        meta = {"version": new_version, "iteration": state["iteration"], "infosets": len(merged),
                "abstraction": state.get("abstraction"), "contributors": contributors,
                "created": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        packed = tmp / store.base_name(new_version)
        store.pack(new_ckpt, packed)
        packed_strategy = tmp / store.STRATEGY
        store.pack(strategy, packed_strategy)
        _say("uploading the new shared checkpoint...")
        try:
            release.upload(packed, packed.name)
        except AlreadyExists:
            return _say(f"someone else just created v{new_version}; nothing more to do")
        release.upload(store.write_json(meta, tmp / "meta.json"), store.meta_name(packed.name))
        if store.STRATEGY in assets:
            release.delete(assets[store.STRATEGY])
        release.upload(packed_strategy, store.STRATEGY)

    for c in usable:
        for name in (c.name, store.meta_name(c.name)):
            if name in assets:
                release.delete(assets[name])
    for version in store.bases(assets):
        if version < current:
            for name in (store.base_name(version), store.meta_name(store.base_name(version))):
                if name in assets:
                    release.delete(assets[name])
    _say(f"shared checkpoint is now v{new_version}: {meta['iteration']:,} iterations, "
         f"{meta['infosets']:,} infosets")


def _unpacked(release: Release, assets: dict, name: str, workdir: Path, tmp: Path) -> Path:
    packed = _fetch(release, assets, name, workdir)
    out = tmp / (name.removesuffix(".xz"))
    store.unpack(packed, out)
    if name.startswith("contrib-"):
        packed.unlink()  # contributions are used once; bases stay cached
    return out


def submit(release: Release, checkpoint: Path, workdir: Path, who: str, base_version: int | None) -> None:
    """Upload a checkpoint trained outside ``contribute`` (e.g. an overnight run) as a contribution."""
    assets = release.assets()
    version = base_version or _latest(assets)
    if store.base_name(version) not in assets:
        raise CoTrainError(f"base v{version} is not on GitHub")
    state = read_checkpoint(checkpoint)
    info = _meta(release, assets, store.base_name(version), workdir)
    meta = {"who": who, "base_version": version, "infosets": len(state["nodes"]),
            "iterations_added": state["iteration"] - info.get("iteration", 0)}
    del state
    name = store.contrib_name(version, who)
    packed = workdir / name
    workdir.mkdir(parents=True, exist_ok=True)
    store.pack(checkpoint, packed)
    release.upload(packed, name)
    release.upload(store.write_json(meta, workdir / "meta-upload.json"), store.meta_name(name))
    packed.unlink()
    _say(f"uploaded {checkpoint} as a contribution on base v{version}")


def status(release: Release, workdir: Path) -> None:
    assets = release.assets()
    version = _latest(assets)
    info = _meta(release, assets, store.base_name(version), workdir)
    _say(f"shared checkpoint v{version}: {info.get('iteration', '?'):,} iterations, "
         f"{info.get('infosets', '?'):,} infosets")
    for who, gain in sorted(info.get("contributors", {}).items(), key=lambda kv: -kv[1]):
        _say(f"  {who}: {gain:,} iterations contributed")
    pending = store.contributions(assets)
    _say(f"waiting to be merged: {len(pending)} contribution(s)"
         + (" (" + ", ".join(f"{c.who} on v{c.base_version}" for c in pending) + ")" if pending else ""))


def fetch_strategy(release: Release, out: Path) -> None:
    assets = release.assets()
    if store.STRATEGY not in assets:
        raise CoTrainError("no strategy published yet (it appears after the first merge)")
    packed = out.with_suffix(".xz")
    release.download(assets[store.STRATEGY], packed)
    store.unpack(packed, out)
    packed.unlink()
    _say(f"wrote {out}; try: python -m multiway_cfr.evaluate {out} --hands 1000")
