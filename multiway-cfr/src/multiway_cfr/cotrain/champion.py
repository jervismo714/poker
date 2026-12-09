"""Keep the shared bot version with the highest measured EV (the champion).

Training adds iterations; it does not say whether the new average strategy plays better. Run
``python cotrain.py champion --every 30`` beside the trainer. Each new shared version is played

* against the rule-based field (2 TAG, TAG + maniac, 2 stations, 2 maniacs) and
* head-to-head against the current champion (one copy of the candidate against two of the champion,
  every seat rotated, same deals),

and replaces the champion only when it wins head-to-head and its field EV is not clearly lower.
Results are appended to ``champion/history.jsonl`` in the work directory; ``champion/champion.pkl`` is
the playable strategy of the best version so far, ``champion/champion.json`` its figures.
Nothing here is uploaded or names the owner.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import stats, workflow
from .github import GitHubError, Release
from .workflow import CoTrainError

FIELD = ("2 TAG", "TAG + maniac", "2 stations", "2 maniacs")
CHAMPION_FILE, CHAMPION_INFO, HISTORY = "champion.pkl", "champion.json", "history.jsonl"
TIMEOUT = 3 * 3600
FIELD_TOLERANCE_SE = 1.0  # a challenger may trail the champion's field EV by this many standard errors


def field_ev(rows: list[dict]) -> tuple[float, float]:
    """Mean bb/100 over the field tables and the standard error of that mean (tables are independent)."""
    cells = [r for r in rows if r.get("role") == "field"]
    mean = sum(r["mean"] for r in cells) / len(cells)
    return mean, math.sqrt(sum(r["se"] ** 2 for r in cells)) / len(cells)


def should_promote(champion: dict | None, ev: float, ev_se: float, head: dict | None) -> tuple[bool, str]:
    """Decide from the field EV and the head-to-head row ``{"mean", "se"}`` (``None`` when it could not be played)."""
    if champion is None:
        return True, "first version scored"
    if head is None:
        return False, "head-to-head not played (low memory or different game rules)"
    if head["mean"] <= 0:
        return False, f"loses head-to-head ({head['mean']:+.1f} bb/100)"
    slack = FIELD_TOLERANCE_SE * math.hypot(ev_se, champion.get("field_se", 0.0))
    if ev < champion["field_ev"] - slack:
        return False, f"wins head-to-head but field EV {ev:+.1f} trails champion {champion['field_ev']:+.1f}"
    return True, f"wins head-to-head ({head['mean']:+.1f} ± {head['se']:.1f}) with field EV {ev:+.1f}"


def measure(candidate: Path, champion: Path | None, hands: int) -> list[dict]:
    """Field rows (role "field") and, when a champion exists, one head-to-head row (role "champion")."""
    import random

    from ..agent import StrategyAgent
    from ..bots import standard_bots
    from ..evaluate import TABLES, match
    from ..train import load_strategy

    strategy, cfg = load_strategy(candidate)
    bots = standard_bots(random.Random(7))
    rows = []
    for table in FIELD:
        agent = StrategyAgent(strategy, seed=5)
        mean, se = match(agent.choose, [bots[k] for k in TABLES[table]], hands, cfg, seed=1)
        rows.append({"table": table, "role": "field", "mean": round(mean, 2), "se": round(se, 2), "hands": hands})
    if champion is not None:
        if (short := stats._low_memory(champion)):
            rows.append({"table": "vs champion", "role": "champion", "skipped": short})
        else:
            other, other_cfg = load_strategy(champion)
            if other_cfg != cfg:
                rows.append({"table": "vs champion", "role": "champion", "skipped": "different game rules"})
            else:
                agent, rival = StrategyAgent(strategy, seed=5), StrategyAgent(other, seed=9)
                mean, se = match(agent.choose, [rival.choose] * (cfg.players - 1), hands, cfg, seed=1)
                rows.append({"table": "vs champion", "role": "champion", "mean": round(mean, 2), "se": round(se, 2),
                             "hands": hands})
    return rows


def measure_in_subprocess(candidate: Path, champion: Path | None, hands: int) -> list[dict]:
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(Path(__file__).resolve().parents[2]), os.environ.get("PYTHONPATH", "")])}
    cmd = [sys.executable, "-m", "multiway_cfr.cotrain.champion", str(candidate), str(hands), str(champion or "")]
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=TIMEOUT,
                              preexec_fn=(lambda: os.nice(19)) if hasattr(os, "nice") else None)
    except subprocess.TimeoutExpired as exc:
        raise GitHubError(f"scoring took more than {TIMEOUT // 60} minutes") from exc
    if done.returncode != 0:
        raise GitHubError(f"scoring failed: {done.stderr.strip()[-300:]}")
    return json.loads(done.stdout)


def step(release: Release, workdir: Path, hands: int) -> dict | None:
    """Score the latest shared version if it has not been scored; returns the history entry, else ``None``."""
    out = workdir / "champion"
    out.mkdir(parents=True, exist_ok=True)
    pool = stats._pool(release, workdir)
    seen = {json.loads(line)["version"] for line in (out / HISTORY).read_text().splitlines()} if (out / HISTORY).exists() else set()
    if pool["version"] in seen:
        return None
    path = stats._download_strategy(release, workdir)
    if path is None:
        return None
    champion = stats._read_json(out / CHAMPION_INFO)
    try:
        has_champion = champion is not None and (out / CHAMPION_FILE).exists()
        rows = measure_in_subprocess(path, out / CHAMPION_FILE if has_champion else None, hands)
        ev, ev_se = field_ev(rows)
        head = next((r for r in rows if r.get("role") == "champion" and "mean" in r), None)
        promote, why = should_promote(champion if has_champion else None, ev, ev_se, head)
        if promote:
            shutil.copyfile(path, out / CHAMPION_FILE)
            info = {"version": pool["version"], "iterations": pool["iterations"], "field_ev": round(ev, 2),
                    "field_se": round(ev_se, 2), "since": time.time()}
            (out / CHAMPION_INFO).write_text(json.dumps(info))
    finally:
        path.unlink(missing_ok=True)
    entry = {"version": pool["version"], "iterations": pool["iterations"], "at": time.time(), "field_ev": round(ev, 2),
             "field_se": round(ev_se, 2), "head_to_head": head, "promoted": promote, "why": why, "rows": rows}
    with (out / HISTORY).open("a") as f:
        f.write(json.dumps(entry) + "\n")
    return entry


def run(release: Release, workdir: Path, hands: int, every_minutes: float | None) -> None:
    if hasattr(os, "nice"):
        os.nice(19)
    failures = 0
    while True:
        try:
            entry = step(release, workdir, hands)
            if entry:
                print(f"{time.strftime('%H:%M')} v{entry['version']}: field EV {entry['field_ev']:+.1f} ± {entry['field_se']:.1f} bb/100, "
                      f"{'NEW CHAMPION' if entry['promoted'] else 'not promoted'} ({entry['why']})", flush=True)
        except (GitHubError, CoTrainError, OSError, KeyError, ValueError) as exc:
            if every_minutes is None:
                raise
            print(f"{time.strftime('%H:%M')} champion check failed, will retry: {exc!r}", flush=True)
            failures += 1
            time.sleep(min(60 * 2 ** min(failures, 4), every_minutes * 60 * 4))
            continue
        failures = 0
        if every_minutes is None:
            return
        time.sleep(every_minutes * 60)


if __name__ == "__main__":
    print(json.dumps(measure(Path(sys.argv[1]), Path(sys.argv[3]) if sys.argv[3] else None, int(sys.argv[2]))))
