"""Keep the shared bot version with the highest measured EV (the champion).

Training adds iterations; it does not say whether the new average strategy plays better. Run
``python cotrain.py champion --every 30`` beside the trainer. Each new shared version is played

* against the rule-based field (2 TAG, TAG + maniac, 2 stations, 2 maniacs),
* against a best attacker trained on it and against bots that bet off-tree sizes, and
* head-to-head against the current champion (one copy of the candidate against two of the champion,
  every seat rotated, same deals),

and replaces the champion only when it wins head-to-head and its composite EV is not clearly lower.
Equity scoring and two harder opponents (a trained best attacker and off-tree bet sizers, see
``adversaries``) join the field; the gate compares the composite of all three.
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

from . import stats, status, workflow
from .github import GitHubError, Release
from .workflow import CoTrainError

FIELD = ("2 TAG", "TAG + maniac", "2 stations", "2 maniacs")
CHAMPION_FILE, CHAMPION_INFO, HISTORY = "champion.pkl", "champion.json", "history.jsonl"
TIMEOUT = 3 * 3600
# Weights of the composite EV (bb/100): rule-based field, off-tree sizers, the champion's result against its attacker.
COMPOSITE_WEIGHTS = {"field": 0.5, "offtree": 0.25, "attacker": 0.25}
FIELD_TOLERANCE_SE = 1.0  # a challenger may trail the champion's field EV by this many standard errors
WIN_MARGIN_SE = 2.0  # head-to-head lead needed to take the title; at 2,000 deals one SE is ~15 bb/100


def field_ev(rows: list[dict]) -> tuple[float, float]:
    """Inverse-variance weighted mean bb/100 over the field tables and its standard error.

    Weighting keeps the noisy, huge calling-station results from drowning out the TAG table."""
    cells = [r for r in rows if r.get("role") == "field" and r.get("se", 0) > 0]
    if not cells:
        raise ValueError("no field results to average")
    weights = [1 / r["se"] ** 2 for r in cells]
    total = sum(weights)
    return sum(w * r["mean"] for w, r in zip(weights, cells)) / total, math.sqrt(1 / total)


def composite_ev(rows: list[dict]) -> tuple[float, float]:
    """Weighted bb/100 of the field, off-tree and attacker results and its standard error.

    Parts that were not played are left out and the remaining weights renormalised, so a low-memory skip does not
    count as a zero."""
    field, field_se = field_ev(rows)
    parts = {"field": (field, field_se)}
    for role in ("offtree", "attacker"):
        if row := next((r for r in rows if r.get("role") == role and "mean" in r and r.get("se", 0) > 0), None):
            parts[role] = (row["mean"], row["se"])
    total = sum(COMPOSITE_WEIGHTS[k] for k in parts)
    mean = sum(COMPOSITE_WEIGHTS[k] * v[0] for k, v in parts.items()) / total
    se = math.sqrt(sum((COMPOSITE_WEIGHTS[k] * v[1]) ** 2 for k, v in parts.items())) / total
    return mean, se


def should_promote(champion: dict | None, ev: float, ev_se: float, head: dict | None, hands: int | None = None,
                   field: tuple[float, float] | None = None) -> tuple[bool, str]:
    """Decide from the composite EV and the head-to-head row ``{"mean", "se"}`` (``None`` when it could not be played).

    ``ev`` is compared with the champion's stored ``composite_ev``. A champion saved before the harder tests
    existed has only ``field_ev``; the candidate's own ``field`` (EV, SE) is then compared with it instead, since a
    composite is not on the same scale. The next promotion stores a composite."""
    if champion is None:
        return True, "first version scored"
    if champion.get("hands") not in (None, hands):
        return False, "champion was scored with a different number of deals"
    if head is None:
        return False, "head-to-head not played (low memory or different game rules)"
    if head["mean"] <= WIN_MARGIN_SE * head["se"]:
        return False, f"head-to-head {head['mean']:+.1f} ± {head['se']:.1f} bb/100 is not a clear win (needs > {WIN_MARGIN_SE:.0f} SE)"
    key = "composite" if "composite_ev" in champion else "field"
    if key == "field" and field is not None:
        ev, ev_se = field
    ref = champion.get(f"{key}_ev", champion.get("field_ev"))
    slack = FIELD_TOLERANCE_SE * math.hypot(ev_se, champion.get(f"{key}_se", champion.get("field_se", 0.0)))
    if ev < ref - slack:
        return False, f"wins head-to-head but {key} EV {ev:+.1f} trails champion {ref:+.1f}"
    return True, f"wins head-to-head ({head['mean']:+.1f} ± {head['se']:.1f}) with {key} EV {ev:+.1f}"


def measure(candidate: Path, champion: Path | None, hands: int, attack_iterations: int = 0,
            equity_samples: int = 0) -> list[dict]:
    """Field rows (role "field"), the harder rows (roles "attacker", "offtree") when ``attack_iterations`` > 0,
    and, when a champion exists, one head-to-head row (role "champion"). All-in hands are scored by equity when
    ``equity_samples`` > 0."""
    import random

    from ..adversaries import hard_rows
    from ..agent import StrategyAgent
    from ..bots import standard_bots
    from ..evaluate import TABLES, match
    from ..train import load_strategy

    if (short := stats._low_memory(candidate)):
        raise MemoryError(short)
    strategy, cfg = load_strategy(candidate)
    bots = standard_bots(random.Random(7))
    rows = []
    for table in FIELD:
        agent = StrategyAgent(strategy, seed=5)
        mean, se = match(agent.choose, [bots[k] for k in TABLES[table]], hands, cfg, seed=1, equity_samples=equity_samples)
        rows.append({"table": table, "role": "field", "mean": round(mean, 2), "se": round(se, 2), "hands": hands})
    if attack_iterations > 0:
        rows += hard_rows(strategy, cfg, hands, attack_iterations, equity_samples)
    if champion is not None:
        if (short := stats._low_memory(champion)):
            rows.append({"table": "vs champion", "role": "champion", "skipped": short})
        else:
            other, other_cfg = load_strategy(champion)
            if other_cfg != cfg:
                rows.append({"table": "vs champion", "role": "champion", "skipped": "different game rules"})
            else:
                agent, rival = StrategyAgent(strategy, seed=5), StrategyAgent(other, seed=9)
                mean, se = match(agent.choose, [rival.choose] * (cfg.players - 1), hands, cfg, seed=1,
                             equity_samples=equity_samples)
                rows.append({"table": "vs champion", "role": "champion", "mean": round(mean, 2), "se": round(se, 2),
                             "hands": hands})
    return rows


def _scorer_first_to_die() -> None:
    """In the scorer process: be the one the kernel kills when memory runs out, never the trainer."""
    if hasattr(os, "nice"):
        os.nice(19)
    try:
        Path("/proc/self/oom_score_adj").write_text("1000")
    except OSError:
        pass


def measure_in_subprocess(candidate: Path, champion: Path | None, hands: int,
                          attack_iterations: int = stats.ATTACK_ITERATIONS,
                          equity_samples: int = stats.EQUITY_SAMPLES) -> list[dict]:
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(Path(__file__).resolve().parents[2]), os.environ.get("PYTHONPATH", "")])}
    cmd = [sys.executable, "-m", "multiway_cfr.cotrain.champion", str(candidate), str(hands), str(champion or ""),
           str(attack_iterations), str(equity_samples)]
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=TIMEOUT,
                              preexec_fn=_scorer_first_to_die)
    except subprocess.TimeoutExpired as exc:
        raise GitHubError(f"scoring took more than {TIMEOUT // 60} minutes") from exc
    if done.returncode != 0:
        raise GitHubError(f"scoring failed: {done.stderr.strip()[-300:]}")
    return json.loads(done.stdout)


def _log(out: Path, entry: dict) -> None:
    with (out / HISTORY).open("a") as f:
        f.write(json.dumps(entry) + "\n")


def step(release: Release, workdir: Path, hands: int) -> dict | None:
    """Score the latest shared version if it has not been scored; returns the history entry, else ``None``."""
    out = workdir / "champion"
    out.mkdir(parents=True, exist_ok=True)
    pool = stats._pool(release, workdir)
    seen = {json.loads(line)["version"] for line in (out / HISTORY).read_text().splitlines()} if (out / HISTORY).exists() else set()
    if pool["version"] in seen:
        status.set_phase("champion", "Idle: no new shared bot to test yet", checked=pool["version"])
        return None
    path = stats._download_strategy(release, out)
    if path is None:
        return None
    champion = stats._read_json(out / CHAMPION_INFO)
    try:
        has_champion = champion is not None and (out / CHAMPION_FILE).exists()
        status.set_phase("champion", f"Testing new shared bot v{pool['version']} against the standard opponents and the current champion, to decide if it becomes champion", challenger=pool["version"],
                         champion=champion.get("version") if has_champion else None, hands=hands)
        try:
            rows = measure_in_subprocess(path, out / CHAMPION_FILE if has_champion else None, hands)
            ev, ev_se = composite_ev(rows)
            field, field_se = field_ev(rows)
        except (GitHubError, ValueError) as exc:  # record it so a version that cannot be scored is not retried forever
            _log(out, {"version": pool["version"], "at": time.time(), "promoted": False, "why": f"not scored: {exc}"})
            raise
        head = next((r for r in rows if r.get("role") == "champion" and "mean" in r), None)
        promote, why = should_promote(champion if has_champion else None, ev, ev_se, head, hands, (field, field_se))
        if promote:
            shutil.copyfile(path, out / CHAMPION_FILE)
            info = {"version": pool["version"], "iterations": pool["iterations"], "composite_ev": round(ev, 2),
                    "composite_se": round(ev_se, 2), "field_ev": round(field, 2), "field_se": round(field_se, 2),
                    "hands": hands, "since": time.time()}
            (out / CHAMPION_INFO).write_text(json.dumps(info))
    finally:
        path.unlink(missing_ok=True)
    entry = {"version": pool["version"], "iterations": pool["iterations"], "at": time.time(), "composite_ev": round(ev, 2),
             "composite_se": round(ev_se, 2), "field_ev": round(field, 2), "field_se": round(field_se, 2), "head_to_head": head, "promoted": promote, "why": why, "rows": rows}
    _log(out, entry)
    return entry


def run(release: Release, workdir: Path, hands: int, every_minutes: float | None) -> None:
    if hasattr(os, "nice"):
        os.nice(19)
    failures = 0
    while True:
        try:
            entry = step(release, workdir, hands)
            if entry:
                print(f"{time.strftime('%H:%M')} v{entry['version']}: composite EV {entry['composite_ev']:+.1f} ± {entry['composite_se']:.1f} bb/100 (field {entry['field_ev']:+.1f}), "
                      f"{'NEW CHAMPION' if entry['promoted'] else 'not promoted'} ({entry['why']})", flush=True)
        except (GitHubError, CoTrainError, OSError, KeyError, ValueError, MemoryError) as exc:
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
    print(json.dumps(measure(Path(sys.argv[1]), Path(sys.argv[3]) if sys.argv[3] else None, int(sys.argv[2]),
                             int(sys.argv[4]), int(sys.argv[5]))))
