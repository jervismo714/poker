"""What each service on this computer is doing right now, for the dashboard's "Now running" panel.

A service calls ``set_phase`` when it starts a piece of work. The file ``<status_dir>/<service>.json`` (``~/.cotrain/status``) holds
``{service, phase, detail, started_at, updated_at}``; a background thread refreshes ``updated_at`` every minute while
the process lives, so a service that stopped shows up as stale even in the middle of a multi-hour phase.
The stats publisher copies these files into stats.json (``now_running``).
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path

HEARTBEAT_SECONDS = 60
_lock = threading.Lock()
_current: dict[Path, dict] = {}  # one entry per status file written by this process
_beats: set[Path] = set()


def status_dir() -> Path:
    """One directory per computer, whatever ``--workdir`` each service was started with (``COTRAIN_STATUS_DIR`` overrides)."""
    return Path(os.environ.get("COTRAIN_STATUS_DIR") or Path.home() / ".cotrain" / "status")


def _path(service: str) -> Path:
    return status_dir() / f"{service}.json"


def _write(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(doc))
    tmp.replace(path)


def _tree_cpu_seconds() -> float | None:
    """CPU seconds used so far by this process and everything it started (``None`` where it cannot be read)."""
    if not Path("/proc/self/stat").exists():
        return _tree_cpu_seconds_ps()
    try:
        children: dict[int, list[int]] = {}
        stats: dict[int, tuple[int, float]] = {}
        ticks = os.sysconf("SC_CLK_TCK")
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            try:  # the command name may hold spaces and brackets: split after its closing bracket
                fields = (entry / "stat").read_text().rsplit(")", 1)[1].split()
            except (OSError, IndexError):
                continue  # the process ended while we looked
            pid, parent = int(entry.name), int(fields[1])
            children.setdefault(parent, []).append(pid)
            stats[pid] = (parent, sum(int(x) for x in fields[11:15]) / ticks)  # utime stime cutime cstime
        todo, total = [os.getpid()], 0.0
        while todo:
            pid = todo.pop()
            total += stats.get(pid, (0, 0.0))[1]
            todo += children.get(pid, [])
        return total
    except (OSError, ValueError):
        return None


def _ps_seconds(text: str) -> float:
    """``ps`` CPU time such as ``1:02:03``, ``12:34.56`` or ``1-02:03:04`` as seconds."""
    days, _, clock = text.rpartition("-")
    seconds = 0.0
    for part in clock.split(":"):
        seconds = seconds * 60 + float(part)
    return seconds + (int(days) * 86400 if days else 0)


def _tree_cpu_seconds_ps() -> float | None:
    """The same figure from ``ps`` (macOS has no /proc); children that already ended are not included."""
    try:
        out = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,time="], capture_output=True, text=True, timeout=10, check=True).stdout
        children: dict[int, list[int]] = {}
        used: dict[int, float] = {}
        for line in out.splitlines():
            pid, parent, cpu = line.split()
            children.setdefault(int(parent), []).append(int(pid))
            used[int(pid)] = _ps_seconds(cpu)
        todo, total = [os.getpid()], 0.0
        while todo:
            pid = todo.pop()
            total += used.get(pid, 0.0)
            todo += children.get(pid, [])
        return total
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _with_cpu(doc: dict, previous: tuple[float, float] | None) -> tuple[dict, tuple[float, float] | None]:
    """``doc`` with ``cpu_percent`` (of one core, so 200 = two cores busy) since the previous reading."""
    used, now = _tree_cpu_seconds(), time.time()
    if used is None:
        doc["cpu_unavailable"] = True
        return doc, None
    if previous and now > previous[0] and used >= previous[1]:
        doc["cpu_percent"] = round((used - previous[1]) / (now - previous[0]) * 100)
    return doc, (now, used)


def _beat(path: Path) -> None:
    reading = _with_cpu({}, None)[1]
    while True:
        time.sleep(HEARTBEAT_SECONDS)
        with _lock:
            doc = _current[path]
            doc["updated_at"] = time.time()
            doc["cores"] = os.cpu_count()
            _, reading = _with_cpu(doc, reading)
            try:
                _write(path, doc)
            except OSError:
                pass  # a full disk must not stop the service


def set_phase(service: str, phase: str, **detail) -> None:
    """Record the service's current phase; ``started_at`` only moves when the phase text changes."""
    path, now = _path(service), time.time()
    with _lock:
        old = _current.get(path)
        started = old["started_at"] if old and old["phase"] == phase else now
        doc = {"service": service, "phase": phase, "detail": detail, "started_at": started, "updated_at": now,
               **{k: old[k] for k in ("cpu_percent", "cores", "cpu_unavailable") if old and k in old}}  # keep the last CPU reading
        _current[path] = doc
        try:
            _write(path, doc)
        except OSError:
            return
        if path not in _beats:
            _beats.add(path)
            threading.Thread(target=_beat, args=(path,), daemon=True).start()


def read_all() -> list[dict]:
    """Every readable status file of this computer, sorted by service name."""
    docs = []
    for file in sorted(status_dir().glob("*.json")):
        try:
            doc = json.loads(file.read_text())
            if isinstance(doc, dict) and {"service", "phase", "updated_at"} <= doc.keys():
                docs.append(doc)
        except (OSError, ValueError):
            continue
    return docs
