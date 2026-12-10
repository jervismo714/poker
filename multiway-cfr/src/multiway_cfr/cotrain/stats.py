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
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from . import machine, status, store, workflow
from .github import GitHubError, Release
from .workflow import CoTrainError

ASSET = "stats.json"
SLUMBOT_ASSET = "slumbot.json"
ANCHOR_FILE, ANCHOR_INFO = "anchor-strategy.pkl", "anchor.json"
PREVIOUS_FILE, PREVIOUS_INFO = "previous-strategy.pkl", "previous.json"
TABLES = ("2 TAG", "2 stations", "2 random")
HOST_KEEP = 288  # samples kept: 24 hours at one every 5 minutes
LOW_MEMORY_MARGIN_GB = 1.0
SCORING_TIMEOUT = 3600  # seconds; a hung scorer must not stop the publisher
STRENGTH_KEEP = 200  # one per shared version
EQUITY_SAMPLES = 32  # board completions per all-in hand; 0 scores the board that fell
ATTACK_ITERATIONS = 30_000  # traversals the best-attacker opponent trains for (a few minutes)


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


def _low_memory(path: Path) -> str | None:
    """Reason to skip loading ``path`` as a second strategy beside the current one, or ``None`` when it fits.

    The unpickled strategy takes about 3 times the file's size and the unpickling buffer one more; a margin
    keeps the trainer, which the kernel would kill first, out of trouble."""
    need = path.stat().st_size / 2**30 * 4 + LOW_MEMORY_MARGIN_GB
    free = machine.available_ram_gb()
    return f"low memory ({free:.1f} GB free, {need:.1f} GB needed)" if free < need else None


def measure_strength(strategy_path: Path, hands: int, opponents: tuple[tuple[str, str, Path], ...] = (),
                     attack_iterations: int = 0, equity_samples: int = 0) -> list[dict]:
    """Score the strategy at each fixed table and against ``(role, label, path)`` older versions of itself.

    bb/100 and its standard error; the same seeds every time. An older version is skipped when its game rules differ.
    ``equity_samples`` > 0 settles all-in hands by equity. ``attack_iterations`` > 0 adds the harder tests of
    ``adversaries``: a trained best attacker and bots that bet sizes outside the abstraction (both reported apart
    from the index).
    """
    from ..adversaries import hard_rows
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
        mean, se = match(agent.choose, [bots[k] for k in KINDS[table]], hands, cfg, seed=1, equity_samples=equity_samples)
        rows.append({"table": table, "role": "rule", "mean": round(mean, 2), "se": round(se, 2), "hands": hands,
                     "fallback": round(agent.fallback_rate, 3)})
    for role, label, path in opponents:
        if (short := _low_memory(path)):
            rows.append({"table": label, "role": role, "skipped": short})
            continue
        other, other_cfg = load_strategy(path)
        if other_cfg != cfg:
            rows.append({"table": label, "role": role, "skipped": "different game rules"})
            del other
            continue
        agent, rival = StrategyAgent(strategy, seed=5), StrategyAgent(other, seed=9)
        mean, se = match(agent.choose, [rival.choose] * (cfg.players - 1), hands, cfg, seed=1, equity_samples=equity_samples)
        rows.append({"table": label, "role": role, "mean": round(mean, 2), "se": round(se, 2), "hands": hands,
                     "fallback": round(agent.fallback_rate, 3)})
        del other, rival
    if attack_iterations > 0:
        rows += hard_rows(strategy, cfg, hands, attack_iterations, equity_samples)
    return rows


def measure_in_subprocess(strategy_path: Path, hands: int, opponents: tuple[tuple[str, str, Path], ...] = (),
                          attack_iterations: int = ATTACK_ITERATIONS, equity_samples: int = EQUITY_SAMPLES) -> list[dict]:
    """The strategy is millions of Python objects: score it in a short-lived process so its memory is given back."""
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(Path(__file__).resolve().parents[2]), os.environ.get("PYTHONPATH", "")])}
    try:
        extra = [f"{role}|{label}|{path}" for role, label, path in opponents]
        done = subprocess.run([sys.executable, "-m", "multiway_cfr.cotrain.stats", str(strategy_path), str(hands), str(attack_iterations),
                               str(equity_samples), *extra],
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


def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _anchor_from_oldest_base(release: Release, workdir: Path, target: Path) -> dict | None:
    """The playable strategy of the oldest base still on the release, or ``None`` when memory is too short for it."""
    assets = release.assets()
    versions = store.bases(assets)
    if len(versions) < 2:
        return None
    oldest = versions[0]
    need = machine.merge_ram_needed_gb(workflow._base_meta(release, assets, oldest, workdir).get("infosets", 2_500_000))
    if machine.available_ram_gb() < need:
        return None
    with tempfile.TemporaryDirectory(dir=workdir) as tmp_name:
        tmp = Path(tmp_name)
        state = workflow.merge_tool.load_raw(workflow._unpacked(release, assets, store.base_name(oldest), workdir, tmp))
        workflow.merge_tool.write_strategy(state, target)
    return {"version": oldest, "source": "oldest shared version"}


def ensure_anchor(release: Release, workdir: Path, current: Path, version: int) -> dict:
    """The fixed opponent every later version is scored against; chosen once, then kept in ``workdir``.

    Preferably the oldest shared version still on the release; with too little memory to rebuild it, the first
    version scored becomes the anchor. Its figures start with the next version.
    """
    info, path = _read_json(workdir / ANCHOR_INFO), workdir / ANCHOR_FILE
    if info and path.exists():
        return info
    info = _anchor_from_oldest_base(release, workdir, path)
    if info is None:
        shutil.copyfile(current, path)
        info = {"version": version, "source": "first version scored"}
    info["set"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (workdir / ANCHOR_INFO).write_text(json.dumps(info))
    return info


def _opponents(workdir: Path, anchor: dict, version: int, previous_version: int | None) -> tuple[tuple[str, str, Path], ...]:
    found = []
    if anchor["version"] != version:
        found.append(("anchor", f"vs anchor (v{anchor['version']})", workdir / ANCHOR_FILE))
    if previous_version not in (None, version, anchor["version"]) and (workdir / PREVIOUS_FILE).exists():
        found.append(("previous", f"vs previous (v{previous_version})", workdir / PREVIOUS_FILE))
    return tuple(found)


def fetch_slumbot(release: Release, workdir: Path) -> dict | None:
    """The newest Slumbot result uploaded from the benchmark computer, or ``None`` when there is none."""
    asset = release.assets().get(SLUMBOT_ASSET)
    if asset is None:
        return None
    path = workdir / SLUMBOT_ASSET
    release.download(asset, path)
    return validate_slumbot(_read_json(path))


def validate_slumbot(result: dict | None) -> dict | None:
    try:
        return {"at": float(result["at"]), "bb100": round(float(result["bb100"]), 2), "se": round(float(result["se"]), 2),
                "hands": int(result["hands"]), "bot": str(result.get("bot", "heads-up bot"))[:80]}
    except (KeyError, TypeError, ValueError):
        return None


def upload_slumbot(release: Release, workdir: Path, result_path: Path) -> dict:
    """Publish a Slumbot benchmark result (``holdem_cfr.slumbot --json``) for the dashboard."""
    result = validate_slumbot(_read_json(result_path))
    if result is None:
        raise CoTrainError(f"{result_path} is not a Slumbot result (needs at, bb100, se, hands)")
    workdir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=workdir) as tmp:
        path = store.write_json(result, Path(tmp) / SLUMBOT_ASSET)
        old = release.assets().get(SLUMBOT_ASSET)
        if old is not None:
            release.delete(old)
        release.upload(path, SLUMBOT_ASSET)
    return result


def build(previous: dict | None, release: Release, workdir: Path, hands: int) -> dict:
    """The next stats document: fresh host reading, history carried over, strength only for a new version."""
    pool = _pool(release, workdir)
    previous = previous or {}
    strength = previous.get("strength") or {"history": []}
    if strength.get("version") != pool["version"] and (path := _download_strategy(release, workdir)):
        try:
            anchor = ensure_anchor(release, workdir, path, pool["version"])
            rivals = _opponents(workdir, anchor, pool["version"], strength.get("version"))
            rows = measure_in_subprocess(path, hands, rivals)
            shutil.copyfile(path, workdir / PREVIOUS_FILE)  # the next version is scored against this one
        finally:
            path.unlink(missing_ok=True)
        history = [h for h in strength.get("history", []) if h["version"] != pool["version"]]
        tag = next(r for r in rows if r["table"] == "2 TAG")
        entry = {"version": pool["version"], "iterations": pool["iterations"], "at": time.time(),
                 "mean": tag["mean"], "se": tag["se"], "hands": hands}
        if fixed := next((r for r in rows if r.get("role") == "anchor" and "mean" in r), None):
            entry |= {"anchor_mean": fixed["mean"], "anchor_se": fixed["se"], "anchor_version": anchor["version"]}
        for role, key in (("attacker", "attack"), ("offtree", "offtree")):
            if hard := next((r for r in rows if r.get("role") == role and "mean" in r), None):
                entry |= {f"{key}_mean": hard["mean"], f"{key}_se": hard["se"]}
        history.append(entry)
        strength = {"version": pool["version"], "at": time.time(), "tables": rows, "anchor": anchor,
                    "history": history[-STRENGTH_KEEP:]}
    slumbot = previous.get("slumbot")
    try:
        slumbot = fetch_slumbot(release, workdir) or slumbot
    except (GitHubError, OSError, ValueError) as exc:  # the cached result stays on the page
        print(f"slumbot result not read: {exc!r}", flush=True)
    host = host_sample()
    samples = previous.get("host_history", [])
    if host:
        samples = [*samples, {k: host[k] for k in ("at", "cpu_percent", "memory_used_gb", "swap_used_gb")}]
    return {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "pool": pool,
            "strength": strength, "slumbot": slumbot, "host": host, "host_history": samples[-HOST_KEEP:],
            "now_running": status.read_all(workdir.parent)}  # workdir is <cotrain workdir>/stats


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
    rivals = tuple((role, label, Path(path)) for role, label, path in (arg.split("|", 2) for arg in sys.argv[5:]))
    print(json.dumps(measure_strength(Path(sys.argv[1]), int(sys.argv[2]), rivals, int(sys.argv[3]), int(sys.argv[4]))))
