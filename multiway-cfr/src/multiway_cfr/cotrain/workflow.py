"""The co-training commands: init, contribute (the everyday one), merge, submit, status.

Safety rules that keep work from being counted twice or lost:

* A training round records its state (``training`` / ``finished`` / ``uploaded``) on disk. A
  finished round is only ever uploaded, never trained further, so re-running after an
  interrupted upload cannot upload the same work twice inside a bigger file.
* A merge publishes the new shared version *with the list of contributions it consumed* in
  its metadata, and the checkpoint file last: the checkpoint appearing is the commit point.
  Whoever runs next finishes the clean-up (deleting consumed files) from that list, and
  anything on the list is never merged again.
* A contribution that cannot be merged is renamed ``rejected-...`` or ``orphan-...`` and left
  for a human instead of blocking everyone else.
"""

from __future__ import annotations

import json
import os
import secrets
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
KEEP_BASES = 3


class CoTrainError(SystemExit):
    pass


def _say(text: str) -> None:
    print(text, flush=True)


def anonymous_id(workdir: Path) -> str:
    """A random label stored on this computer, so contribution file names reveal nobody."""
    path = workdir / "id"
    if not path.exists():
        workdir.mkdir(parents=True, exist_ok=True)
        path.write_text("c" + secrets.token_hex(4))
    return path.read_text().strip()


def _read_meta(release: Release, assets: dict, name: str, workdir: Path) -> dict:
    asset = assets.get(store.meta_name(name))
    if asset is None:
        return {}
    path = workdir / "meta.json"
    release.download(asset, path)
    return json.loads(path.read_text())


def _metas(release: Release, assets: dict, workdir: Path) -> dict[int, dict]:
    return {v: _read_meta(release, assets, store.base_name(v), workdir) for v in store.bases(assets)}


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


def _fingerprints(state: dict) -> dict:
    return {"fingerprint": merge_tool.state_fingerprint(state), "root_fp": state.get("base_fp")}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _upload_pair(release: Release, packed: Path, meta: dict, tmp: Path) -> None:
    release.upload(packed, packed.name)
    release.upload(store.write_json(meta, tmp / "meta-upload.json"), store.meta_name(packed.name))


# ---------------------------------------------------------------- init

def init(release: Release, checkpoint: Path, workdir: Path, force: bool = False) -> None:
    """Publish ``checkpoint`` as version 1 of the shared checkpoint."""
    state = merge_tool.load_raw(checkpoint)
    existing = release.assets() if _exists(release) else {}
    if store.bases(existing) and not force:
        raise CoTrainError("a shared checkpoint already exists (see `python cotrain.py status`). "
                           "--force publishes a NEW version 1 next to it and is almost never right.")
    meta = {"version": 1, "iteration": state["iteration"], "infosets": len(state["nodes"]),
            "abstraction": state.get("abstraction"), "contributors": {}, "consumed": [],
            "created": _now(), **_fingerprints(state)}
    del state
    workdir.mkdir(parents=True, exist_ok=True)
    packed = workdir / store.base_name(1)
    _say("compressing...")
    store.pack(checkpoint, packed)
    _say(f"uploading {packed.stat().st_size / 1e6:.0f} MB...")
    leftover = release.assets().get(store.meta_name(packed.name))
    if leftover is not None:  # from an init that stopped before the checkpoint went up
        release.delete(leftover)
    release.upload(store.write_json(meta, workdir / "meta-upload.json"), store.meta_name(packed.name))
    release.upload(packed, packed.name)
    _say(f"shared checkpoint v1 published: {meta['iteration']:,} iterations, {meta['infosets']:,} infosets")


def _exists(release: Release) -> bool:
    try:
        release.ensure()
    except GitHubError:
        return False
    return True


# ---------------------------------------------------------------- contribute

def _load_round(work: Path) -> dict | None:
    path = work / "round.json"
    return json.loads(path.read_text()) if path.exists() else None


def _save_round(work: Path, info: dict) -> None:
    (work / "round.json").write_text(json.dumps(info))


def _clear_round(work: Path) -> None:
    for leftover in work.glob("*"):
        leftover.unlink()


def _upload_finished(release: Release, work: Path, info: dict) -> None:
    """Pack and upload a finished round exactly once (safe to repeat after an interruption)."""
    name = info["contribution"]
    if name in release.assets():
        _say("this round was already uploaded")
    else:
        packed = work / name
        _say("compressing...")
        store.pack(work / "mine.ckpt", packed)
        _say(f"uploading {packed.stat().st_size / 1e6:.0f} MB...")
        meta = {"who": info["who"], "base_version": info["base_version"],
                "iterations_added": info["iterations_added"], "infosets": info["infosets"]}
        release.upload(packed, name)
        release.upload(store.write_json(meta, work / "meta-upload.json"), store.meta_name(name))
    _save_round(work, {**info, "state": "uploaded"})
    _clear_round(work)
    _say(f"done: your {info['iterations_added']:,} new iterations are uploaded. Thank you!")


def contribute(release: Release, workdir: Path, who: str, minutes: float, workers: int | None,
               fresh: bool, merge_after: bool, round_seconds: float = 120.0) -> None:
    assets = release.assets()
    latest = _latest(assets)
    work = workdir / "round"
    work.mkdir(parents=True, exist_ok=True)
    info = None if fresh else _load_round(work)
    if info and info["state"] == "uploaded":
        _clear_round(work)
        info = None
    if info and store.base_name(info["base_version"]) not in assets:
        _say("the unfinished round is based on a shared version that is gone; starting over")
        info = None
    if info is None:
        _clear_round(work)
    elif info["state"] == "finished":
        _say("found a finished round that was not uploaded yet: uploading it first")
        _upload_finished(release, work, info)
        _clear_round(work)
        info = None

    version = info["base_version"] if info else latest
    base_asset = store.base_name(version)
    base_info = _read_meta(release, assets, base_asset, workdir)
    infosets = base_info.get("infosets", 2_500_000)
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

    mine = work / "mine.ckpt"
    if info:
        _say("found an unfinished round on this base: continuing it")
    else:
        packed = _fetch(release, assets, base_asset, workdir)
        _say("unpacking...")
        store.unpack(packed, mine)
        info = {"base_version": version, "state": "training", "who": who, "round_id": secrets.token_hex(3)}
        _save_round(work, info)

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
    info = {**info, "state": "finished", "who": who, "contribution": store.contrib_name(version, who, info["round_id"]),
            "iterations_added": state["iteration"] - base_info.get("iteration", 0),
            "infosets": len(state["nodes"])}
    del state
    _save_round(work, info)  # from here on the round is only uploaded, never trained further
    _upload_finished(release, work, info)
    if merge_after:
        _try_merge(release, workdir)


def _try_merge(release: Release, workdir: Path) -> None:
    assets = release.assets()
    info = _read_meta(release, assets, store.base_name(_latest(assets)), workdir)
    need = machine.merge_ram_needed_gb(info.get("infosets", 2_500_000))
    if machine.available_ram_gb() < need:
        _say(f"not merging here (needs about {need:.0f} GB free memory). The scheduled GitHub "
             "merge, or a computer with more memory, will do it: `python cotrain.py merge`.")
        return
    merge(release, workdir, force=False)


# ---------------------------------------------------------------- merge

def _finish_cleanup(release: Release, workdir: Path, dry_run: bool) -> dict:
    """Delete what earlier merges consumed and old bases; returns fresh assets."""
    assets = release.assets()
    metas = _metas(release, assets, workdir)
    consumed = {n for m in metas.values() for n in m.get("consumed", [])}
    doomed = [n for c in consumed for n in (c, store.meta_name(c)) if n in assets]
    current = max(metas, default=0)
    for version in metas:
        if version <= current - KEEP_BASES:
            doomed += [n for n in (store.base_name(version), store.meta_name(store.base_name(version)))
                       if n in assets]
    for name in doomed:
        _say(f"{'would delete' if dry_run else 'cleaning up'} {name}")
        if not dry_run:
            release.delete(assets[name])
    return assets if dry_run else release.assets()


def _quarantine(release: Release, assets: dict, name: str, prefix: str, reason: str, dry_run: bool) -> None:
    _say(f"setting aside {name}: {reason}")
    if dry_run:
        return
    for n in (name, store.meta_name(name)):
        if n in assets:
            release.rename(assets[n], f"{prefix}-{n}")


def merge(release: Release, workdir: Path, force: bool, dry_run: bool = False) -> None:
    assets = _finish_cleanup(release, workdir, dry_run)
    current = _latest(assets)
    metas = _metas(release, assets, workdir)
    info = metas[current]
    consumed = {n for m in metas.values() for n in m.get("consumed", [])}
    pending = [c for c in store.contributions(assets) if c.name not in consumed]
    if not pending:
        return _say("nothing to merge: no new contributions")
    need = machine.merge_ram_needed_gb(info.get("infosets", 2_500_000))
    if not force and not dry_run and machine.available_ram_gb() < need:
        raise CoTrainError(f"merging needs about {need:.0f} GB of free memory here; use a bigger "
                           "computer or pass --force")
    usable = []
    for c in pending:
        if c.base_version == current or store.base_name(c.base_version) in assets:
            usable.append(c)
        else:
            _quarantine(release, assets, c.name, "orphan",
                        f"its base v{c.base_version} no longer exists, so it cannot be applied", dry_run)
    if not usable:
        return
    _say(f"merging {len(usable)} contribution(s) into v{current} -> v{current + 1}: "
         + ", ".join(sorted({c.who for c in usable})))
    if dry_run:
        return _say("dry run: nothing changed")

    with tempfile.TemporaryDirectory(dir=workdir) as tmp_name:
        tmp = Path(tmp_name)
        base = merge_tool.load_raw(_unpacked(release, assets, store.base_name(current), workdir, tmp))
        merged = {k: (list(r), list(s)) for k, (r, s) in base["nodes"].items()}
        increments, by_person, taken, seen = [], {}, [], set()
        refs = {current: base}
        for c in usable:
            digest = assets[c.name].get("digest")
            if digest and digest in seen:
                _quarantine(release, assets, c.name, "rejected", "identical to another upload", False)
                continue
            if c.base_version not in refs:
                refs = {current: base, c.base_version: merge_tool.load_raw(
                    _unpacked(release, assets, store.base_name(c.base_version), workdir, tmp))}
            path = _unpacked(release, assets, c.name, workdir, tmp)
            try:
                gain, = merge_tool.add_increments(merged, refs[c.base_version], [path])
            except merge_tool.MergeError as exc:
                _quarantine(release, assets, c.name, "rejected", str(exc)[:200], False)
                continue
            seen.add(digest)
            increments.append(gain)
            by_person[c.who] = by_person.get(c.who, 0) + gain
            taken.append(c)
        if not taken:
            return _say("no contribution could be merged; see the messages above")
        merge_tool.floor_regrets(merged)
        state = {"cfg": base["cfg"], "iteration": base["iteration"] + max(increments),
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
                "consumed": [c.name for c in taken], "created": _now(), **_fingerprints(state)}
        packed = tmp / store.base_name(new_version)
        store.pack(new_ckpt, packed)
        packed_strategy = tmp / store.STRATEGY
        store.pack(strategy, packed_strategy)
        _say("uploading the new shared checkpoint...")
        meta_asset = assets.get(store.meta_name(packed.name))
        if meta_asset is not None:  # left behind by a merge that stopped before the checkpoint
            release.delete(meta_asset)
        release.upload(store.write_json(meta, tmp / "meta.json"), store.meta_name(packed.name))
        try:
            release.upload(packed, packed.name)  # the commit point
        except AlreadyExists:
            return _say(f"someone else just created v{new_version}; nothing more to do")
        if store.STRATEGY in assets:
            release.delete(assets[store.STRATEGY])
        release.upload(packed_strategy, store.STRATEGY)

    _finish_cleanup(release, workdir, dry_run=False)
    _say(f"shared checkpoint is now v{new_version}: {meta['iteration']:,} iterations, "
         f"{meta['infosets']:,} infosets")


def _unpacked(release: Release, assets: dict, name: str, workdir: Path, tmp: Path) -> Path:
    packed = _fetch(release, assets, name, workdir)
    out = tmp / name.removesuffix(".xz")
    store.unpack(packed, out)
    if name.startswith("contrib-"):
        packed.unlink()  # contributions are used once; bases stay cached
    return out


# ---------------------------------------------------------------- submit / status / strategy

def submit(release: Release, checkpoint: Path, workdir: Path, who: str, base_version: int | None) -> None:
    """Upload a checkpoint trained outside ``contribute`` (e.g. an overnight run) as a contribution."""
    assets = release.assets()
    metas = _metas(release, assets, workdir)
    if not metas:
        raise CoTrainError("there is no shared checkpoint yet: run `python cotrain.py init` first")
    state = read_checkpoint(checkpoint)
    root = state.get("base_fp")
    if base_version is None:
        matches = [v for v, m in metas.items() if root is not None and root in (m.get("fingerprint"), m.get("root_fp"))]
        if not matches:
            raise CoTrainError("cannot tell which shared version this checkpoint was trained from "
                               f"(known versions: {sorted(metas)}). Add --base-version N if you know it.")
        base_version = max(matches)
    if base_version not in metas:
        raise CoTrainError(f"base v{base_version} is not on GitHub (available: {sorted(metas)})")
    meta = {"who": who, "base_version": base_version, "infosets": len(state["nodes"]),
            "iterations_added": state["iteration"] - metas[base_version].get("iteration", 0)}
    del state
    name = store.contrib_name(base_version, who, secrets.token_hex(3))
    workdir.mkdir(parents=True, exist_ok=True)
    packed = workdir / name
    store.pack(checkpoint, packed)
    _upload_pair(release, packed, meta, workdir)
    packed.unlink()
    _say(f"uploaded {checkpoint} as a contribution on base v{base_version}")


def status(release: Release, workdir: Path) -> None:
    assets = release.assets()
    metas = _metas(release, assets, workdir)
    version = _latest(assets)
    info = metas[version]
    _say(f"shared checkpoint v{version}: {info.get('iteration', '?'):,} iterations, "
         f"{info.get('infosets', '?'):,} infosets")
    for who, gain in sorted(info.get("contributors", {}).items(), key=lambda kv: -kv[1]):
        _say(f"  {who}: {gain:,} iterations contributed")
    consumed = {n for m in metas.values() for n in m.get("consumed", [])}
    pending = [c for c in store.contributions(assets) if c.name not in consumed]
    _say(f"waiting to be merged: {len(pending)} contribution(s)"
         + (" (" + ", ".join(f"{c.who} on v{c.base_version}" for c in pending) + ")" if pending else ""))
    aside = [n for n in assets if n.startswith(("rejected-", "orphan-")) and n.endswith(".ckpt.xz")]
    if aside:
        _say(f"set aside (could not be merged, kept for inspection): {', '.join(aside)}")


def fetch_strategy(release: Release, out: Path) -> None:
    assets = release.assets()
    if store.STRATEGY not in assets:
        raise CoTrainError("no strategy published yet (it appears after the first merge)")
    packed = out.with_suffix(".xz")
    release.download(assets[store.STRATEGY], packed)
    store.unpack(packed, out)
    packed.unlink()
    _say(f"wrote {out}; try: python -m multiway_cfr.evaluate {out} --hands 1000")
