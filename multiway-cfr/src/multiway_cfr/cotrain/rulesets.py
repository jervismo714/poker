"""Compare the shared champion with the advisor's rules + EV model and publish it for the dashboard's Rulesets tab.

Run ``python cotrain.py rulesets --every 60`` beside the champion runner (it starts from the champion it keeps in
``<workdir>/champion``, or the newest shared version when there is none). Per champion version:

1. the trained bot's rows on the champion's own tests (field, off-tree sizers, best attacker), reused from the
   champion runner's history when it scored this version with the same settings;
2. the rules bot's rows on the same tests (cached until the advisor code or a setting changes);
3. head-to-head chunks (one subject, two fillers, both ways round), repeated until the edge has standard error <= ``target_se`` (the dashboard shows 95%, twice that)
   bb/100 or ``max_hands`` deals are played; every chunk also counts the spots where the two disagree.

Each phase runs in a short-lived niced process (the strategy is millions of Python objects). Results go to
``<workdir>/rulesets/`` and, after every phase, to the ``rulesets.json`` asset of the cotrain-data release.
Nothing here is uploaded beyond figures, or names the owner.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from . import champion, stats, status, store
from .github import GitHubError, Release
from .workflow import CoTrainError

ASSET = "rulesets.json"
HISTORY, HISTORY_KEEP = "edge-history.json", 200
STATE, CHUNKS, RULES_ROWS, RULES_ATTACK, SUBJECT = "state.json", "chunks.jsonl", "rules-rows.json", "rules-attacker.json", "subject.pkl"
HANDS = 2000  # deals per table, as the champion runner
RULES_ITERATIONS = 1500  # Monte Carlo draws per equity estimate in the benchmark (the web page uses 6,000 to 10,000)
CHUNK_HANDS = 2500  # deals per direction per head-to-head chunk
TARGET_SE = 5.0  # standard error of the head-to-head edge, bb/100; the dashboard shows 95% (about 2x this)
MAX_H2H_HANDS = 30_000
PHASE_TIMEOUT = 24 * 3600  # the rules bot's attacker phase is hours on a shared 2-core VM
REPO_ROOT = Path(__file__).resolve().parents[4]


def rules_code_hash() -> str:
    """Changes whenever the advisor's rules, its worker or the adapter do (the rules bot's cached rows then expire)."""
    digest = hashlib.sha256()
    for path in (REPO_ROOT / "poker-advisor" / "src" / "core.js", REPO_ROOT / "poker-advisor" / "tools" / "rules-worker.js",
                 Path(__file__).resolve().parents[1] / "rules_bot.py"):
        digest.update(path.read_bytes() if path.exists() else b"")
    return digest.hexdigest()[:12]


# -- phases, each run as ``python -m multiway_cfr.cotrain.rulesets PHASE ...`` and printing JSON ------------------------
def phase_trained(path: Path, hands: int, attack: int, equity: int) -> list[dict]:
    return champion.measure(path, None, hands, attack, equity)


def phase_rules(hands: int, equity: int, iterations: int) -> dict:
    from ..compare import page_timing, rules_base_rows
    from ..game import DEFAULT_CONFIG
    from ..rules_bot import RulesBot

    bot = RulesBot(iterations)
    try:
        rows = rules_base_rows(bot, DEFAULT_CONFIG, hands, equity, champion.FIELD)
    finally:
        bot.close()
    return {"rows": rows, "timing": page_timing(DEFAULT_CONFIG, page_iterations=8000)}


def phase_attacker(hands: int, attack: int, equity: int, iterations: int) -> dict:
    from ..compare import rules_attacker_row
    from ..game import DEFAULT_CONFIG
    from ..rules_bot import RulesBot

    bot = RulesBot(iterations)
    try:
        return rules_attacker_row(bot, DEFAULT_CONFIG, hands, attack, equity)
    finally:
        bot.close()


def phase_chunk(path: Path, hands: int, seed: int, equity: int, iterations: int) -> dict:
    from ..compare import head_to_head_chunk
    from ..rules_bot import RulesBot
    from ..train import load_strategy

    strategy, cfg = load_strategy(path)
    bot = RulesBot(iterations)
    try:
        return head_to_head_chunk(strategy, bot, cfg, hands, seed, equity)
    finally:
        bot.close()


def _run_phase(*args: str, memory_path: Path | None = None) -> dict | list:
    if memory_path is not None and (short := stats._low_memory(memory_path)):
        raise MemoryError(short)
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(Path(__file__).resolve().parents[2]), os.environ.get("PYTHONPATH", "")])}
    try:
        done = subprocess.run([sys.executable, "-m", "multiway_cfr.cotrain.rulesets", *args], capture_output=True,
                              text=True, env=env, timeout=PHASE_TIMEOUT, preexec_fn=champion._scorer_first_to_die)
    except subprocess.TimeoutExpired as exc:
        raise GitHubError(f"{args[0]} took more than {PHASE_TIMEOUT // 3600} hours") from exc
    if done.returncode != 0:
        raise GitHubError(f"{args[0]} failed: {done.stderr.strip()[-300:]}")
    return json.loads(done.stdout)


# -- assembling the document -----------------------------------------------------------------------------------------
def _load(path: Path) -> dict | list | None:
    """JSON from ``path`` (an object or a list), or ``None`` when missing or unreadable."""
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def _participant(label: str, rows: list[dict], ms: dict) -> dict:
    ev, ev_se = champion.composite_ev(rows)
    field, field_se = champion.field_ev(rows)
    return {"label": label, "rows": rows, "composite_ev": round(ev, 2), "composite_se": round(ev_se, 2),
            "field_ev": round(field, 2), "field_se": round(field_se, 2), **ms}


def _with_attacker(cached: dict, attacker: dict | None, key: dict) -> dict:
    """The rules bot's rows, with the attacker row once it has been computed for the same settings."""
    if not attacker or attacker.get("key") != key:
        return cached
    return {**cached, "rows": [*cached["rows"], attacker["row"]]}


def update_history(path: Path, info: dict, head: dict | None) -> list[dict]:
    """Per-version head-to-head edge (bb/100 vs the rules + EV bot), kept beside the run so the dashboard can chart it."""
    history = _load(path) or []
    if head:
        entry = {"version": info["version"], "iterations": info["iterations"], "at": time.time(),
                 "mean": head["edge"]["mean"], "se": head["edge"]["se"], "hands": head["hands"]}
        history = [h for h in history if h["version"] != info["version"]] + [entry]
        history = history[-HISTORY_KEEP:]
        path.write_text(json.dumps(history))
    return history


def build_doc(info: dict, trained_rows: list[dict] | None, rules: dict | None, chunks: list[dict], settings: dict,
              history: list[dict] | None = None) -> dict:
    from ..compare import Disagreement, edge

    doc = {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "version": info["version"],
           "iterations": info["iterations"], "settings": settings, "trained": None, "rules": None,
           "head_to_head": None, "disagreement": None, "edge_history": history or []}
    trained_ms = rules_ms = None
    if chunks:
        seconds, decisions = sum(c["trained_seconds"] for c in chunks), sum(c["trained_decisions"] for c in chunks)
        trained_ms = round(seconds / max(decisions, 1) * 1000, 3)
        misses = sum(c["rules_decisions"] - c["rules_hits"] for c in chunks)
        rules_ms = round(sum(c["rules_worker_ms"] for c in chunks) / max(misses, 1), 2)
        doc["head_to_head"] = edge(chunks)
        doc["disagreement"] = Disagreement.merge([c["disagreement"] for c in chunks])
    partial = bool(rules) and not any(r.get("role") == "attacker" for r in rules["rows"])
    if trained_rows:  # until the rules bot's attacker row exists, both composites leave the attacker out so they stay comparable
        scored = [r for r in trained_rows if r.get("role") != "attacker"] if partial else trained_rows
        doc["trained"] = {**_participant(f"Trained bot v{info['version']}", scored, {"ms_per_decision": trained_ms}), "rows": trained_rows}
    if rules:
        doc["rules"] = {**_participant("Rules + EV model", rules["rows"], {"ms_per_decision": rules_ms, "page_timing": rules["timing"]}),
                        "partial": partial}
    return doc


def publish(release: Release, workdir: Path, doc: dict) -> None:
    local = workdir / ASSET
    store.write_json(doc, local.with_suffix(".tmp")).replace(local)
    with tempfile.TemporaryDirectory(dir=workdir) as tmp:
        path = store.write_json(doc, Path(tmp) / ASSET)
        old = release.assets().get(ASSET)
        if old is not None:
            release.delete(old)
        release.upload(path, ASSET)


def fetch(release: Release, workdir: Path) -> dict | None:
    """The published comparison, or ``None`` when there is none yet (or the file is unreadable)."""
    asset = release.assets().get(ASSET)
    if asset is None:
        return None
    path = workdir / ASSET
    release.download(asset, path)
    return stats._read_json(path)


# -- the loop ------------------------------------------------------------------------------------------------------
def _champion_rows(workdir: Path, version: int, hands: int, attack: int) -> list[dict] | None:
    """The champion runner's rows for this version when it scored it with the same settings."""
    history = workdir / "champion" / champion.HISTORY
    if not history.exists():
        return None
    for line in history.read_text().splitlines():
        entry = json.loads(line)
        rows = [r for r in entry.get("rows", []) if r.get("role") in ("field", "offtree", "attacker") and "mean" in r]
        if entry.get("version") == version and rows and all(r.get("hands") == hands for r in rows) \
                and next((r for r in rows if r["role"] == "attacker"), {}).get("attack_iterations") == attack:
            return rows
    return None


def _snapshot_champion(workdir: Path, out: Path) -> tuple[Path, dict]:
    """A private copy of the champion's file and its version.

    The champion runner replaces ``champion.pkl`` in place when it promotes a new version, so every phase of this
    run must read the copy; the version is read again after copying and the copy repeated if it moved."""
    source, info_path = workdir / "champion" / champion.CHAMPION_FILE, workdir / "champion" / champion.CHAMPION_INFO
    for _ in range(5):
        before = stats._read_json(info_path)
        if not before or not source.exists():
            raise CoTrainError("no champion yet")
        if source.stat().st_mtime_ns > info_path.stat().st_mtime_ns:  # promotion half done: file written, version not yet
            time.sleep(1)
            continue
        tmp = out / "subject.tmp"
        shutil.copyfile(source, tmp)
        if (stats._read_json(info_path) or {}).get("version") == before["version"] \
                and source.stat().st_mtime_ns <= info_path.stat().st_mtime_ns:
            tmp.replace(out / SUBJECT)
            return out / SUBJECT, {"version": before["version"], "iterations": before["iterations"]}
    raise CoTrainError("the champion kept changing while it was copied")


def _subject(release: Release, workdir: Path, out: Path) -> tuple[Path, dict, bool]:
    """The strategy to compare, as a private file: a snapshot of the runner's champion, else the newest shared version.

    The last element says whether the file is temporary (to be deleted after the step)."""
    try:
        path, info = _snapshot_champion(workdir, out)
        return path, info, True
    except CoTrainError:
        if (workdir / "champion" / champion.CHAMPION_FILE).exists():
            raise
    pool = stats._pool(release, workdir)
    path = stats._download_strategy(release, out)
    if path is None:
        raise CoTrainError("no shared strategy to compare yet")
    return path, {"version": pool["version"], "iterations": pool["iterations"]}, True


def step(release: Release, workdir: Path, hands: int = HANDS, target_se: float = TARGET_SE,
         max_hands: int = MAX_H2H_HANDS) -> dict:
    from ..compare import edge

    out = workdir / "rulesets"
    out.mkdir(parents=True, exist_ok=True)
    attack, equity = stats.ATTACK_ITERATIONS, stats.EQUITY_SAMPLES
    path, info, temporary = _subject(release, workdir, out)
    try:
        settings = {"hands": hands, "attack_iterations": attack, "equity_samples": equity,
                    "rules_iterations": RULES_ITERATIONS, "rules_code": rules_code_hash(), "target_se": target_se}
        state = stats._read_json(out / STATE) or {}
        if state.get("version") != info["version"]:  # a new champion: its results start afresh
            state = {"version": info["version"]}
            (out / CHUNKS).unlink(missing_ok=True)
            (out / "trained-rows.json").unlink(missing_ok=True)
            (out / STATE).write_text(json.dumps(state))
        chunks = [json.loads(x) for x in (out / CHUNKS).read_text().splitlines()] if (out / CHUNKS).exists() else []

        trained_rows = _load(out / "trained-rows.json")
        if trained_rows is None:
            status.set_phase("rulesets", "Scoring the trained bot against the standard opponents and a best-response attacker", bot=info["version"])
            trained_rows = _champion_rows(workdir, info["version"], hands, attack) or _run_phase(
                "trained", str(path), str(hands), str(attack), str(equity), memory_path=path)
            (out / "trained-rows.json").write_text(json.dumps(trained_rows))

        key = {k: settings[k] for k in ("hands", "attack_iterations", "equity_samples", "rules_iterations", "rules_code")}
        cached = _load(out / RULES_ROWS)
        if not cached or cached.get("key") != key:
            status.set_phase("rulesets", "Scoring the rules + EV bot against the standard opponents (TAG, station, maniac): the quick part", bot=info["version"])
            cached = {"key": key, **_run_phase("rules", str(hands), str(equity), str(RULES_ITERATIONS))}
            (out / RULES_ROWS).write_text(json.dumps(cached))
        attacker = _load(out / RULES_ATTACK)
        def make(rows: dict, done: list[dict]) -> dict:
            history = update_history(out / HISTORY, info, edge(done) if done else None)
            return build_doc(info, trained_rows, rows, done, settings, history)

        publish(release, out, make(_with_attacker(cached, attacker, key), chunks))
        while sum(c["hands"] for c in chunks) < max_hands:
            if chunks and edge(chunks)["edge"]["se"] <= target_se:
                break
            status.set_phase("rulesets", "Playing the trained bot against the rules + EV bot, deal by deal, until the result is precise enough", bot=info["version"],
                             deals=sum(c["hands"] for c in chunks), target_se=target_se)
            chunk = _run_phase("chunk", str(path), str(CHUNK_HANDS), str(1000 + 7 * len(chunks)), str(equity),
                               str(RULES_ITERATIONS), memory_path=path)
            chunks.append(chunk)
            with (out / CHUNKS).open("a") as f:
                f.write(json.dumps(chunk) + "\n")
            doc = make(_with_attacker(cached, attacker, key), chunks)
            publish(release, out, doc)
            h = doc["head_to_head"]
            print(f"{time.strftime('%H:%M')} v{info['version']}: edge {h['edge']['mean']:+.1f} ± {h['edge']['se']:.1f} bb/100 "
                  f"after {h['hands']:,} deals", flush=True)
        # The slow part goes last: the head-to-head headline must not wait hours for it on a shared VM.
        if not attacker or attacker.get("key") != key:
            status.set_phase("rulesets", "Training an attacker to exploit the rules + EV bot: the slow part, can take hours", bot=info["version"])
            attacker = {"key": key, "row": _run_phase("attacker", str(hands), str(attack), str(equity), str(RULES_ITERATIONS))}
            (out / RULES_ATTACK).write_text(json.dumps(attacker))
        cached = _with_attacker(cached, attacker, key)
        publish(release, out, make(cached, chunks))
        (out / STATE).write_text(json.dumps({**state, "done_hands": sum(c["hands"] for c in chunks)}))
        status.set_phase("rulesets", "Idle: waiting for a new champion to compare", bot=info["version"])
        return make(cached, chunks)
    finally:
        if temporary:
            path.unlink(missing_ok=True)


def run(release: Release, workdir: Path, hands: int, every_minutes: float | None, target_se: float = TARGET_SE,
        max_hands: int = MAX_H2H_HANDS) -> None:
    if hasattr(os, "nice"):
        os.nice(19)
    failures = 0
    while True:
        try:
            doc = step(release, workdir, hands, target_se, max_hands)
            t, r = doc["trained"], doc["rules"]
            print(f"{time.strftime('%H:%M')} rulesets v{doc['version']}: trained {t['composite_ev']:+.1f}, "
                  f"rules {r['composite_ev']:+.1f} composite bb/100", flush=True)
        except (GitHubError, CoTrainError, OSError, KeyError, ValueError, MemoryError) as exc:
            if every_minutes is None:
                raise
            print(f"{time.strftime('%H:%M')} rulesets run failed, will retry: {exc!r}", flush=True)
            failures += 1
            time.sleep(min(60 * 2 ** min(failures, 4), every_minutes * 60 * 4))
            continue
        failures = 0
        if every_minutes is None:
            return
        time.sleep(every_minutes * 60)


if __name__ == "__main__":
    phase, rest = sys.argv[1], sys.argv[2:]
    if phase == "trained":
        result = phase_trained(Path(rest[0]), int(rest[1]), int(rest[2]), int(rest[3]))
    elif phase == "rules":
        result = phase_rules(int(rest[0]), int(rest[1]), int(rest[2]))
    elif phase == "attacker":
        result = phase_attacker(int(rest[0]), int(rest[1]), int(rest[2]), int(rest[3]))
    else:
        result = phase_chunk(Path(rest[0]), int(rest[1]), int(rest[2]), int(rest[3]), int(rest[4]))
    print(json.dumps(result))
