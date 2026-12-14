"""Name every scored version as table-run-version, e.g. ``9人-R2-v3``: the 9-player table, its second training
run, the third version of that run.

A run is one stretch of training under the same settings. Each score the exploit trainer writes records its
``settings`` (table size, what plays the unlearned spots, the training mix, promotion and league, the luck
adjustment, the bet sizes, how many deals each score uses and which champion it started from), and a new run starts
whenever they differ from the score before. Versions count again from v1 in each new run, so only scores taken
under the same settings share a line on the dashboard.

Histories written before settings were recorded are mapped, never rewritten: their scores belong to one run until
a measurement the two scores both record changes (the benchmark key, or how many deals the TAG or mixed-table score
used), which is how a restart with new settings shows up in them. The first run of a history keeps its original
version numbers (v0 is the untrained starting point); later ones count from v1. A history kept beside another one
for the same table (``exploit.py --history``) starts its run numbers after that one's, as ``RUN_OFFSET`` says.

The shared self-play bot is outside all this: it is ``3人-共用-v34`` and so on (``shared_label``).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

# Runs already used by another history of the same table: exploit3-tag-history.json is the 3-player run that came
# after exploit-history.json's (3人-R1, 11 Dec), so its first run is 3人-R2.
RUN_OFFSET = {"exploit3-tag-history.json": 1}
LEGACY_KEYS = ("bench", "tag_hands", "pool_hands")  # recorded by old scores; a change means a restart with new settings
SHARED = "共用"
CHAMPION_MARK = "冠軍"


def table_of(entry: dict) -> int:
    """Table size of a history entry: ``exploit`` is the 3-player series, ``exploitN`` the N-player one."""
    if isinstance(entry.get("settings"), dict) and entry["settings"].get("players"):
        return int(entry["settings"]["players"])
    digits = str(entry.get("series") or "exploit").removeprefix("exploit")
    return int(digits) if digits.isdigit() else 3


def same_run(before: dict, after: dict) -> bool:
    """Whether ``after`` was scored in the same run as ``before`` (the score just before it)."""
    a, b = before.get("settings"), after.get("settings")
    if isinstance(a, dict) and isinstance(b, dict):
        return a == b
    # one of them predates recorded settings: compare what both recorded
    return all(before[k] == after[k] for k in LEGACY_KEYS if k in before and k in after)


def assign(history: list[dict], history_name: str = "") -> list[dict]:
    """The entries of a history (in the order written) with ``run``, ``run_version`` and ``label`` filled in.

    Copies; the history itself is left as it is."""
    offset = RUN_OFFSET.get(Path(history_name).name, 0)
    out: list[dict] = []
    run, version = offset + 1, 0
    for i, entry in enumerate(history):
        if i == 0:
            version = 1
        elif same_run(history[i - 1], entry):
            version += 1
        else:
            run, version = run + 1, 1
        if run == offset + 1 and "settings" not in entry:  # a history's first, unrecorded run keeps its own numbers
            version = int(entry.get("version", version))
        label = f"{table_of(entry)}人-R{run}-v{version}"
        out.append({**entry, "run": run, "run_version": version, "label": label})
    return out


def runs(history: list[dict], history_name: str = "") -> list[list[dict]]:
    """The labelled entries grouped by run, oldest run first."""
    groups: list[list[dict]] = []
    for entry in assign(history, history_name):
        if groups and groups[-1][-1]["run"] == entry["run"]:
            groups[-1].append(entry)
        else:
            groups.append([entry])
    return groups


def run_name(entry: dict) -> str:
    """``9人-R2`` for a labelled entry."""
    return entry["label"].rsplit("-", 1)[0]


def champion(history: list[dict], history_name: str = "") -> dict | None:
    """The labelled entry of the bot the trainer plays against now (the last one promoted), or ``None``."""
    labelled = assign(history, history_name)
    promoted = [e for e in labelled if e.get("promoted")]
    return promoted[-1] if promoted else None


def describe(settings: dict | None) -> str:
    """The main settings of a run in a few words, for the dashboard."""
    if not isinstance(settings, dict):
        return "未有記錄設定（舊版）"
    parts = [("TAG 底層" if settings.get("base") == "tag" else "rules + EV 底層") if settings.get("players", 3) > 3 else ""]
    if (settings.get("rules_version") or 1) >= 2:
        parts.append("新 rules + EV")
    if settings.get("open_bb"):
        parts.append(f"開局 {settings['open_bb']:g}bb")
    for key, name in (("rules_share", "rules + EV"), ("tag_share", "TAG"), ("pool_share", "混合桌"),
                      ("lag_share", "LAG"), ("counter_share", "識反擊 TAG"),
                      ("aggro_share", "大注詐唬跟注站"), ("shover_share", "全押狂人")):
        share = settings.get(key) or 0
        if share:
            parts.append(f"{name} {share:.0%}")
    if settings.get("promote"):
        parts.append("會升級" + (f"、聯賽 {settings['league']}" if (settings.get("league") or 0) > 1 else ""))
    if settings.get("luck"):
        parts.append("減運氣評分")
    tag_version = settings.get("tag_version") or 1
    if tag_version >= 2:
        parts.append("新 TAG" if tag_version == 2 else f"新 TAG v{tag_version}")
    if settings.get("bet_sizes") and settings["bet_sizes"] != "default":
        parts.append(f"注碼 {settings['bet_sizes']}")
    return "、".join(p for p in parts if p)


def file_digest(path: Path) -> str:
    """A short fingerprint of a file (the champion a run started from)."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()[:12]


def shared_label(version: int) -> str:
    """The shared self-play bot's name: ``3人-共用-v34``."""
    return f"3人-{SHARED}-v{version}"
