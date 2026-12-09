"""Strength and host figures of the shared bot, published as one small release asset for the hosted dashboard.

Run ``python cotrain.py stats --every 5`` beside the trainer. Each tick samples this computer (CPU,
memory, swap, uptime) and, whenever the shared bot has a new version, plays it against the fixed
rule-based tables of ``evaluate.py``. The result is ``stats.json`` on the ``cotrain-data`` release;
the ``dashboard`` workflow reads it when it rebuilds the page. Nothing here names the owner.
"""

from __future__ import annotations

import json
import os
import random
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from . import store, workflow
from .github import GitHubError, Release

ASSET = "stats.json"
TABLES = ("2 TAG", "2 stations", "2 random")
HOST_KEEP = 288  # samples kept: 24 hours at one every 5 minutes
STRENGTH_KEEP = 200  # one per shared version


def _cpu_times() -> tuple[int, int]:
    """(busy, total) jiffies from /proc/stat."""
    with open("/proc/stat") as f:
        fields = [int(x) for x in f.readline().split()[1:]]
    idle = fields[3] + (fields[4] if len(fields) > 4 else 0)
    return sum(fields) - idle, sum(fields)


def _meminfo() -> dict[str, int]:
    out: dict[str, int] = {}
    with open("/proc/meminfo") as f:
        for line in f:
            key, value = line.split(":", 1)
            out[key] = int(value.split()[0])  # kB
    return out


def host_sample(window: float = 1.0) -> dict | None:
    """CPU %, memory and swap in use, uptime; ``None`` on a computer without /proc (not Linux)."""
    try:
        busy0, total0 = _cpu_times()
        time.sleep(window)
        busy1, total1 = _cpu_times()
        mem = _meminfo()
        with open("/proc/uptime") as f:
            uptime = float(f.read().split()[0])
    except (OSError, ValueError, IndexError):
        return None
    gb = 1 / 2**20
    return {"at": time.time(), "cpu_percent": round(100 * (busy1 - busy0) / max(total1 - total0, 1), 1),
            "memory_used_gb": round((mem["MemTotal"] - mem["MemAvailable"]) * gb, 2),
            "memory_total_gb": round(mem["MemTotal"] * gb, 2),
            "swap_used_gb": round((mem.get("SwapTotal", 0) - mem.get("SwapFree", 0)) * gb, 2),
            "uptime_seconds": int(uptime), "cores": os.cpu_count()}


def measure_strength(strategy_path: Path, hands: int) -> list[dict]:
    """Score the strategy at each fixed table: bb/100 and its standard error (same seeds every time)."""
    from ..agent import StrategyAgent
    from ..bots import standard_bots
    from ..evaluate import TABLES as KINDS
    from ..evaluate import match
    from ..train import load_strategy

    strategy, cfg = load_strategy(strategy_path)
    bots = standard_bots(random.Random(7))
    rows = []
    for table in TABLES:
        agent = StrategyAgent(strategy, seed=5)
        mean, se = match(agent.choose, [bots[k] for k in KINDS[table]], hands, cfg, seed=1)
        rows.append({"table": table, "mean": round(mean, 2), "se": round(se, 2), "hands": hands,
                     "fallback": round(agent.fallback_rate, 3)})
    return rows


def fetch(release: Release, workdir: Path) -> dict | None:
    """The published stats, or ``None`` when there are none yet (or the file is unreadable)."""
    asset = release.assets().get(ASSET)
    if asset is None:
        return None
    path = workdir / ASSET
    release.download(asset, path)
    try:
        data = json.loads(path.read_text())
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _pool(release: Release, workdir: Path) -> dict:
    assets = release.assets()
    version = workflow._latest(assets)
    meta = workflow._base_meta(release, assets, version, workdir)
    return {"version": version, "iterations": meta.get("iteration", 0), "infosets": meta.get("infosets", 0),
            "contributors": len(meta.get("contributors", {})), "created": meta.get("created")}


def _download_strategy(release: Release, workdir: Path) -> Path | None:
    assets = release.assets()
    if store.STRATEGY not in assets:
        return None
    packed, out = workdir / store.STRATEGY, workdir / "strategy.pkl"
    release.download(assets[store.STRATEGY], packed)
    store.unpack(packed, out)
    return out


def build(previous: dict | None, release: Release, workdir: Path, hands: int) -> dict:
    """The next stats document: fresh host reading, history carried over, strength only for a new version."""
    pool = _pool(release, workdir)
    previous = previous or {}
    strength = previous.get("strength") or {"history": []}
    if strength.get("version") != pool["version"] and (path := _download_strategy(release, workdir)):
        rows = measure_strength(path, hands)
        history = [h for h in strength.get("history", []) if h["version"] != pool["version"]]
        tag = next(r for r in rows if r["table"] == "2 TAG")
        history.append({"version": pool["version"], "iterations": pool["iterations"], "at": time.time(),
                        "mean": tag["mean"], "se": tag["se"]})
        strength = {"version": pool["version"], "at": time.time(), "tables": rows,
                    "history": history[-STRENGTH_KEEP:]}
    host = host_sample()
    samples = previous.get("host_history", [])
    if host:
        samples = [*samples, {k: host[k] for k in ("at", "cpu_percent", "memory_used_gb", "swap_used_gb")}]
    return {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "pool": pool,
            "strength": strength, "host": host, "host_history": samples[-HOST_KEEP:]}


def publish(release: Release, workdir: Path, hands: int) -> dict:
    workdir.mkdir(parents=True, exist_ok=True)
    doc = build(fetch(release, workdir), release, workdir, hands)
    with tempfile.TemporaryDirectory(dir=workdir) as tmp:
        path = store.write_json(doc, Path(tmp) / ASSET)
        old = release.assets().get(ASSET)
        if old is not None:
            release.delete(old)
        release.upload(path, ASSET)
    return doc


def run(release: Release, workdir: Path, hands: int, every_minutes: float | None) -> None:
    if hasattr(os, "nice"):
        os.nice(19)  # the trainer comes first
    while True:
        try:
            doc = publish(release, workdir, hands)
            host = doc["host"] or {}
            print(f"{time.strftime('%H:%M')} stats published: pool v{doc['pool']['version']}, "
                  f"CPU {host.get('cpu_percent', '?')}%", flush=True)
        except (GitHubError, OSError, KeyError) as exc:
            if every_minutes is None:
                raise
            print(f"{time.strftime('%H:%M')} stats not published, will retry: {exc!r}", flush=True)
        if every_minutes is None:
            return
        time.sleep(every_minutes * 60)
