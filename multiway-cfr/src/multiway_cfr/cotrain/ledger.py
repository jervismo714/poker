"""Who contributed what, and when: the data behind the dashboard's Machines tab.

A *machine* is the label a contribution was uploaded under (``who``: a random id kept on that
computer, or its ``--name``). Entries are plain dicts so they can be cached as JSON:
``who, name, base_version, iterations, finished (ISO UTC or None), train_seconds, cpu_seconds,
platform, merged (version it went into, or None while waiting)``. Missing numbers are ``None``.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import store

HOUR = timedelta(hours=1)


def finished_time(name: str, meta: dict) -> str | None:
    """When a contribution finished: its meta, else the timestamp in its file name."""
    if meta.get("finished"):
        return meta["finished"]
    found = store.CONTRIB_RE.match(name)
    if not found:
        return None
    stamp = datetime.strptime(found[3][:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    return stamp.isoformat(timespec="seconds")


def entry(name: str, who: str, base_version: int, iterations: int, meta: dict,
          merged: int | None = None) -> dict:
    return {"who": who, "name": name, "base_version": base_version, "iterations": iterations,
            "finished": finished_time(name, meta), "train_seconds": meta.get("train_seconds"),
            "cpu_seconds": meta.get("cpu_seconds"), "platform": meta.get("platform"), "merged": merged}


def collect(base_meta: dict, version: int, pending: list[dict]) -> list[dict]:
    """Entries merged into ``version`` (its ledger), older totals without detail, and ``pending``."""
    entries = [{**e, "merged": e.get("merged", version)} for e in base_meta.get("ledger", [])]
    known: dict[str, int] = {}
    for e in entries:
        known[e["who"]] = known.get(e["who"], 0) + e["iterations"]
    for who, total in base_meta.get("contributors", {}).items():  # merged before the ledger existed
        if total > known.get(who, 0):
            entries.append({"who": who, "name": None, "base_version": None, "finished": None,
                            "iterations": total - known.get(who, 0), "train_seconds": None,
                            "cpu_seconds": None, "platform": None, "merged": version})
    return entries + pending


def when(entry_: dict) -> datetime | None:
    return datetime.fromisoformat(entry_["finished"]) if entry_.get("finished") else None


def by_machine(entries: list[dict]) -> list[dict]:
    """One row per machine, biggest contributor first."""
    rows: dict[str, dict] = {}
    for e in entries:
        row = rows.setdefault(e["who"], {"who": e["who"], "batches": 0, "iterations": 0, "cpu_seconds": None,
                                         "last": None, "platform": None, "waiting": 0})
        row["iterations"] += e["iterations"]
        if e.get("name"):
            row["batches"] += 1
        row["waiting"] += e.get("merged") is None
        if e.get("cpu_seconds") is not None:
            row["cpu_seconds"] = (row["cpu_seconds"] or 0) + e["cpu_seconds"]
        if (t := when(e)) and (row["last"] is None or t > row["last"]):
            row["last"], row["platform"] = t, e.get("platform") or row["platform"]
        row["platform"] = row["platform"] or e.get("platform")
    return sorted(rows.values(), key=lambda r: -r["iterations"])


def hourly(entries: list[dict], now: datetime, hours: int = 24) -> tuple[list[datetime], dict[str, list[float]]]:
    """Iterations per machine in each of the last ``hours`` hours.

    A batch is spread evenly over the time it trained (a 2-hour round counts half in each hour);
    one with no known duration counts in the hour it finished.
    """
    end = now.replace(minute=0, second=0, microsecond=0) + HOUR
    starts = [end - HOUR * (hours - i) for i in range(hours)]
    series: dict[str, list[float]] = {}
    for e in entries:
        finish = when(e)
        if finish is None:
            continue
        span = e.get("train_seconds") or 0
        begin = finish - timedelta(seconds=span)
        bins = series.setdefault(e["who"], [0.0] * hours)
        for i, start in enumerate(starts):
            if span:
                overlap = (min(finish, start + HOUR) - max(begin, start)).total_seconds()
                bins[i] += e["iterations"] * max(overlap, 0.0) / span
            elif start <= finish < start + HOUR:
                bins[i] += e["iterations"]
    return starts, {who: bins for who, bins in series.items() if any(bins)}
