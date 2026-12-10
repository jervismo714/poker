"""What each service on this computer is doing right now, for the dashboard's "Now running" panel.

A service calls ``set_phase`` when it starts a piece of work. The file ``<workdir>/status/<service>.json`` holds
``{service, phase, detail, started_at, updated_at}``; a background thread refreshes ``updated_at`` every minute while
the process lives, so a service that stopped shows up as stale even in the middle of a multi-hour phase.
The stats publisher copies these files into stats.json (``now_running``).
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

HEARTBEAT_SECONDS = 60
_lock = threading.Lock()
_current: dict[Path, dict] = {}  # one entry per status file written by this process
_beats: set[Path] = set()


def _path(workdir: Path, service: str) -> Path:
    return Path(workdir) / "status" / f"{service}.json"


def _write(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(doc))
    tmp.replace(path)


def _beat(path: Path) -> None:
    while True:
        time.sleep(HEARTBEAT_SECONDS)
        with _lock:
            doc = _current[path]
            doc["updated_at"] = time.time()
            try:
                _write(path, doc)
            except OSError:
                pass  # a full disk must not stop the service


def set_phase(workdir: Path, service: str, phase: str, **detail) -> None:
    """Record the service's current phase; ``started_at`` only moves when the phase text changes."""
    path, now = _path(workdir, service), time.time()
    with _lock:
        old = _current.get(path)
        started = old["started_at"] if old and old["phase"] == phase else now
        doc = {"service": service, "phase": phase, "detail": detail, "started_at": started, "updated_at": now}
        _current[path] = doc
        try:
            _write(path, doc)
        except OSError:
            return
        if path not in _beats:
            _beats.add(path)
            threading.Thread(target=_beat, args=(path,), daemon=True).start()


def read_all(workdir: Path) -> list[dict]:
    """Every readable status file under ``<workdir>/status``, oldest service name first."""
    docs = []
    for file in sorted((Path(workdir) / "status").glob("*.json")):
        try:
            doc = json.loads(file.read_text())
            if isinstance(doc, dict) and {"service", "phase", "updated_at"} <= doc.keys():
                docs.append(doc)
        except (OSError, ValueError):
            continue
    return docs
