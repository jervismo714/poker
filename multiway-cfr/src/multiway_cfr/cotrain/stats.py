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
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from . import store, workflow
from .github import GitHubError, Release
from .workflow import CoTrainError

ASSET = "stats.json"
TABLES = ("2 TAG", "2 stations", "2 random")
HOST_KEEP = 288  # samples kept: 24 hours at one every 5 minutes
SCORING_TIMEOUT = 3600  # seconds; a hung scorer must not stop the publisher
STRENGTH_KEEP = 200  # one per shared version


def _linux_sample(window: float) -> dict:
    def cpu() -> tuple[int, int]:
        with open("/proc/stat") as f:
            fields = [int(x) for x in f.readline().split()[1:]]
        idle = fields[3] + (fields[4] if len(fields) > 4 else 0)
        return sum(fields) - idle, sum(fields)

    busy0, total0 = cpu()
    time.sleep(window)
    busy1, total1 = cpu()
    mem: dict[str, int] = {}
    with open("/proc/meminfo") as f:
        for line in f:
            key, value = line.split(":", 1)
            mem[key] = int(value.split()[0])  # kB
    with open("/proc/uptime") as f:
        uptime = float(f.read().split()[0])
    return {"cpu_percent": 100 * (busy1 - busy0) / max(total1 - total0, 1),
            "memory_used_gb": (mem["MemTotal"] - mem["MemAvailable"]) / 2**20, "memory_total_gb": mem["MemTotal"] / 2**20,
            "swap_used_gb": (mem.get("SwapTotal", 0) - mem.get("SwapFree", 0)) / 2**20, "uptime_seconds": uptime}


def _run(*cmd: str) -> str:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=10, check=True).stdout


def _mac_sample() -> dict:
    """macOS without extra packages: ps for CPU, vm_stat and sysctl for memory, swap and boot time."""
    cores = os.cpu_count() or 1
    cpu = sum(float(x) for x in _run("ps", "-A", "-o", "%cpu=").split()) / cores
    total = int(_run("sysctl", "-n", "hw.memsize"))
    vm = _run("vm_stat")
    page = int(re.search(r"page size of (\d+) bytes", vm)[1])
    pages = {k: int(v) for k, v in re.findall(r"Pages (free|inactive|speculative):\s+(\d+)", vm)}
    available = sum(pages.values()) * page
    swap = re.search(r"used = ([\d.]+)M", _run("sysctl", "-n", "vm.swapusage"))
    boot = int(re.search(r"sec = (\d+)", _run("sysctl", "-n", "kern.boottime"))[1])
    return {"cpu_percent": cpu, "memory_used_gb": (total - available) / 2**30, "memory_total_gb": total / 2**30,
            "swap_used_gb": float(swap[1]) / 1024 if swap else 0.0, "uptime_seconds": time.time() - boot}


def _psutil_sample(window: float) -> dict | None:
    try:
        import psutil
    except ImportError:
        return None
    mem, swap = psutil.virtual_memory(), psutil.swap_memory()
    return {"cpu_percent": psutil.cpu_percent(interval=window), "memory_used_gb": (mem.total - mem.available) / 2**30,
            "memory_total_gb": mem.total / 2**30, "swap_used_gb": swap.used / 2**30,
            "uptime_seconds": time.time() - psutil.boot_time()}


def host_sample(window: float = 1.0) -> dict | None:
    """CPU %, memory and swap in use, uptime of this computer; ``None`` when it cannot be read."""
    try:
        raw = _psutil_sample(window) or (_mac_sample() if sys.platform == "darwin" else _linux_sample(window))
    except (OSError, ValueError, TypeError, IndexError, subprocess.SubprocessError):
        return None
    raw["cpu_percent"] = min(max(raw["cpu_percent"], 0.0), 100.0)
    return {"at": time.time(), **{k: round(v, 2) for k, v in raw.items()}, "uptime_seconds": int(raw["uptime_seconds"]),
            "cores": os.cpu_count()}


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


def measure_in_subprocess(strategy_path: Path, hands: int) -> list[dict]:
    """The strategy is millions of Python objects: score it in a short-lived process so its memory is given back."""
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(Path(__file__).resolve().parents[2]), os.environ.get("PYTHONPATH", "")])}
    try:
        done = subprocess.run([sys.executable, "-m", "multiway_cfr.cotrain.stats", str(strategy_path), str(hands)],
                              capture_output=True, text=True, env=env, timeout=SCORING_TIMEOUT,
                              preexec_fn=(lambda: os.nice(19)) if hasattr(os, "nice") else None)
    except subprocess.TimeoutExpired as exc:
        raise GitHubError(f"scoring the strategy took more than {SCORING_TIMEOUT // 60} minutes") from exc
    if done.returncode != 0:
        raise GitHubError(f"scoring the strategy failed: {done.stderr.strip()[-300:]}")
    return json.loads(done.stdout)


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
    """The playable strategy of the latest version, or ``None`` while a merge has not replaced it yet."""
    assets = release.assets()
    strategy, base = assets.get(store.STRATEGY), assets.get(store.base_name(workflow._latest(assets)))
    if strategy is None or base is None or strategy.get("label") != base.get("label"):
        return None
    packed, out = workdir / store.STRATEGY, workdir / "strategy.pkl"
    release.download(strategy, packed)
    store.unpack(packed, out)
    packed.unlink()
    return out


def build(previous: dict | None, release: Release, workdir: Path, hands: int) -> dict:
    """The next stats document: fresh host reading, history carried over, strength only for a new version."""
    pool = _pool(release, workdir)
    previous = previous or {}
    strength = previous.get("strength") or {"history": []}
    if strength.get("version") != pool["version"] and (path := _download_strategy(release, workdir)):
        try:
            rows = measure_in_subprocess(path, hands)
        finally:
            path.unlink(missing_ok=True)
        history = [h for h in strength.get("history", []) if h["version"] != pool["version"]]
        tag = next(r for r in rows if r["table"] == "2 TAG")
        history.append({"version": pool["version"], "iterations": pool["iterations"], "at": time.time(),
                        "mean": tag["mean"], "se": tag["se"], "hands": hands})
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
    local = workdir / ASSET
    previous = fetch(release, workdir)
    if previous is None and local.exists():  # a failed upload must not wipe the history
        previous = json.loads(local.read_text())
    doc = build(previous, release, workdir, hands)
    store.write_json(doc, local.with_suffix(".tmp")).replace(local)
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
    failures = 0
    while True:
        try:
            doc = publish(release, workdir, hands)
            host = doc["host"] or {}
            print(f"{time.strftime('%H:%M')} stats published: pool v{doc['pool']['version']}, "
                  f"CPU {host.get('cpu_percent', '?')}%", flush=True)
        except (GitHubError, CoTrainError, OSError, KeyError, ValueError) as exc:
            if every_minutes is None:
                raise
            print(f"{time.strftime('%H:%M')} stats not published, will retry: {exc!r}", flush=True)
            failures += 1
            time.sleep(min(60 * 2 ** min(failures, 4), (every_minutes or 5) * 60 * 4))
            continue
        failures = 0
        if every_minutes is None:
            return
        time.sleep(every_minutes * 60)


if __name__ == "__main__":
    print(json.dumps(measure_strength(Path(sys.argv[1]), int(sys.argv[2]))))
