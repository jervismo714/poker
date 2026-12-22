"""Six-hour R6 scoring cycle: coherent copy, fresh deals, the owner's private kit, a public aggregate.

    r6_cycle.py run --kit BUNDLE [--outbox FILE]     one cycle (systemd timer, deploy/r6-cycle/)
    r6_cycle.py import-outbox OUTBOX PUBLISHED       used by scripts/publish_dashboard.sh
    r6_cycle.py verify-published [--outbox FILE]     is the newest row on main and on the Pages site?

The kit (tick.py, bridge.py, intake_coordinator.py, score_worker.py, verify_score.py) is private and stays on
the training computer; this file only calls it, and only under the kit's own AUTHORIZED / profile.json pins.
The trainer is never stopped, signalled or locked. Nothing here promotes a model.
"""
import argparse
import contextlib
import fcntl
import hashlib
import html
import json
import math
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

PROOF = "live-coherent-copy-fresh-10000-recomputed"
TRAINER_UNIT = "poker-r6a-fresh.service"
MIN_FREE = 5 * 10**9
MAX_PUBLIC = 4_000_000
MAX_TRIES = 2  # scorer runs, or failed verifications, per captured checkpoint
SLOT = 6 * 3600  # the timer's UTC slots
RETRY_ROOM = 2.5 * 3600  # a second attempt starts in the same slot only with this long left before the next
INTAKE_TRIES = 5  # each waits up to 120 s inside the kit for a closed sweep
KEEP_COPIES, KEEP_EXPORTS = 28, 56  # about 4.6 GB at 110 MB a copy and 26 MB an export
CYCLE_BYTES = 200 * 10**6  # room one new capture and export need under the profile's spool_cap_bytes
ARMS = ("candidate", "frozen_r6a", "difference")
ROW_KEYS = {"seq", "captured_utc", "scored_utc", "traversals_per_seat", "deals", "rotations", *ARMS, "proof"}
REASONS = {
    "ok": "ok",
    "trainer-not-running": "skipped", "low-disk": "skipped", "no-new-checkpoint": "skipped", "scorer-busy": "skipped",
    "not-authorized": "failed", "capture-failed": "failed", "prepare-failed": "failed", "scorer-failed": "failed",
    "spool-full": "failed", "verify-failed": "failed", "verify-unavailable": "failed", "internal-error": "failed",
}
PUBLIC_JSON_URL = "https://raw.githubusercontent.com/jervismo714/poker/main/dashboard/r6-cycle-scores.json"
PAGE_URL = "https://jervismo714.github.io/poker/dashboard/"
DEFAULT_OUTBOX = Path.home() / "r6-cycle/public/r6-cycle-scores.json"


# ---------------------------------------------------------------- the public file (one strict reader for everyone)

def utc(stamp: str | None = None) -> str:
    t = datetime.fromisoformat(stamp) if stamp else datetime.now(timezone.utc)
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _check(ok: bool) -> None:
    if not ok:
        raise ValueError("invalid public score file")


def _stamp(s: object) -> None:
    _check(isinstance(s, str))
    datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")


def parse_public(raw: bytes) -> dict:
    def distinct(pairs):
        obj = dict(pairs)
        _check(len(obj) == len(pairs))
        return obj

    _check(0 < len(raw) <= MAX_PUBLIC)
    doc = json.loads(raw.decode("utf-8"), object_pairs_hook=distinct)
    _check(isinstance(doc, dict) and set(doc) == {"version", "last_attempt", "rows"}
           and type(doc["version"]) is int and doc["version"] == 1 and isinstance(doc["rows"], list))
    last = doc["last_attempt"]
    _check(isinstance(last, dict) and set(last) == {"utc", "status", "reason"}
           and last["reason"] in REASONS and last["status"] == REASONS[last["reason"]])
    _stamp(last["utc"])
    for n, row in enumerate(doc["rows"], 1):
        _check(isinstance(row, dict) and set(row) == ROW_KEYS and row["proof"] == PROOF
               and type(row["seq"]) is int and row["seq"] == n
               and type(row["traversals_per_seat"]) is int and 0 < row["traversals_per_seat"] <= 10**12
               and type(row["deals"]) is int and row["deals"] == 10_000
               and type(row["rotations"]) is int and row["rotations"] == 6)
        _stamp(row["captured_utc"])
        _stamp(row["scored_utc"])
        for arm in ARMS:
            v = row[arm]
            _check(isinstance(v, dict) and set(v) == {"bb100", "ci95"} and isinstance(v["ci95"], list)
                   and len(v["ci95"]) == 2)
            values = (v["ci95"][0], v["bb100"], v["ci95"][1])
            _check(all(type(x) in (int, float) and math.isfinite(x) and abs(x) <= 100_000 for x in values)
                   and values[0] <= values[1] <= values[2])
    return doc


def read_public(path: Path) -> dict:
    with Path(path).open("rb") as src:
        return parse_public(src.read(MAX_PUBLIC + 1))


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    with tmp.open("wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def encode(doc: object) -> bytes:
    return (json.dumps(doc, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def import_outbox(outbox: Path, published: Path) -> bool:
    """Copy the outbox over the published file only if it is valid and keeps every published row."""
    try:
        raw = outbox.read_bytes()
        new = parse_public(raw)
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return False
    try:
        old = read_public(published)
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        old = None
    if old and new["rows"][:len(old["rows"])] != old["rows"]:
        return False
    atomic_write(published, raw)
    return True


def cell(v: dict) -> str:
    return f'{v["bb100"]:+.2f}<br><small>{v["ci95"][0]:+.2f} 至 {v["ci95"][1]:+.2f}</small>'


def row_time(stamp: str) -> str:
    """Both of the dashboard's time zones, like monitor.zh_when."""
    t = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    paris, sg = t.astimezone(ZoneInfo("Europe/Paris")), t.astimezone(ZoneInfo("Asia/Singapore"))
    day = f"{sg.month}月{sg.day}日 " if sg.date() != paris.date() else ""
    return f"{paris.month}月{paris.day}日 {paris:%H:%M} 巴黎 · {day}{sg:%H:%M} 新加坡"


def row_html(row: dict) -> str:
    """One history row. The dashboard card and verify-published both use it, so they must agree exactly:
    after changing it, reinstall this script on the VM (docs/vm-rollout-r6-cycle.md)."""
    when = html.escape(row["scored_utc"])
    return (f'<tr data-r6-cycle="{int(row["seq"])}"><th scope="row"><time datetime="{when}">'
            f'{row_time(when)}</time></th><td><b>{cell(row["difference"])}</b></td>'
            f'<td>{cell(row["candidate"])}</td><td>{cell(row["frozen_r6a"])}</td>'
            f'<td>{row["traversals_per_seat"]:,}</td></tr>')


def publish_outbox(outbox: Path, reason: str, new_rows: list[dict]) -> None:
    """Append-only: published rows are kept as they are; an unreadable outbox is never overwritten."""
    rows = read_public(outbox)["rows"] if outbox.exists() else []
    seen = {r["captured_utc"] for r in rows}
    for row in new_rows:
        if row["captured_utc"] not in seen:
            rows.append({**row, "seq": len(rows) + 1})
    raw = encode({"version": 1, "rows": rows,
                  "last_attempt": {"utc": utc(), "status": REASONS[reason], "reason": reason}})
    parse_public(raw)
    atomic_write(outbox, raw)
    os.chmod(outbox, 0o644)


# ---------------------------------------------------------------- the cycle

class Stop(Exception):
    """A cycle that ends with a public reason code (never a path or private text)."""


@contextlib.contextmanager
def step(reason: str):
    try:
        yield
    except Stop:
        raise
    except Exception as exc:  # detail goes to the private journal only
        print(f"{reason}: {exc!r}", file=sys.stderr)
        raise Stop(reason) from exc


def trainer_active() -> bool:
    r = subprocess.run(["systemctl", "is-active", TRAINER_UNIT], capture_output=True, text=True, check=False)
    return r.returncode == 0 and r.stdout.strip() == "active"


def load_kit(bundle: Path):
    """The same owner authorization tick.py requires, checked before any kit code is imported."""
    here = bundle / "r6-auto-score-v1"
    try:
        auth = json.loads((here / "AUTHORIZED").read_bytes())
        raw = (here / "profile.json").read_bytes()
        profile = json.loads(raw)
        digest = hashlib.sha256(raw).hexdigest()
        if auth != {"schema": "r6-score-local-install-v1",
                    "scope": "automatic private scoring; no promotion, no deployment",
                    "profile_sha256": digest, "approved": True}:
            raise ValueError("AUTHORIZED does not approve this exact profile.json")
        for name in ("tick.py", "bridge.py", "intake_coordinator.py", "fresh_pool.py", "policy_fingerprint.py"):
            if hashlib.sha256((here / name).read_bytes()).hexdigest() != profile["workflow"][name]:
                raise ValueError(f"{name} is not the pinned file")
        sys.dont_write_bytecode = True
        sys.path.insert(0, str(here))
        import bridge
        import fresh_pool
        import intake_coordinator
        import tick
        tick.pin_table(bundle, profile)
    except (OSError, ValueError, KeyError, TypeError, ImportError) as exc:
        print("REFUSED: the kit has no valid owner authorization (see docs/vm-rollout-r6-cycle.md and the "
              f"private runbook): {exc}", file=sys.stderr)
        raise Stop("not-authorized") from exc
    return profile, tick, bridge, fresh_pool, intake_coordinator


def parsed(path: Path) -> dict | None:
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None


def tree_bytes(root: Path) -> int:
    return sum(p.lstat().st_size for p in root.rglob("*") if p.is_file() and not p.is_symlink())


def random_id(prefix: str) -> str:
    return f"{prefix}-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}-{secrets.token_hex(12)}"


class Cycle:
    def __init__(self, bundle: Path, active=trainer_active, free=lambda p: shutil.disk_usage(p).free,
                 now=time.time):
        self.root = Path(bundle).resolve()
        self.priv = self.root / "r6-cycle-private"
        self.jobs = self.priv / "jobs"
        self.snapshots = self.priv / "snapshots"
        self.active, self.free, self.now = active, free, now

    def rows(self) -> list[dict]:
        return [r for r in (parsed(p) for p in sorted(self.jobs.glob("*/row.json"))) if r]

    def pending(self) -> Path | None:
        open_jobs = [d for d in sorted(self.jobs.glob("job-*"))
                     if not (d / "row.json").exists() and not (d / "failed.json").exists()]
        return open_jobs[-1] if open_jobs else None

    @staticmethod
    def receipt(job: Path) -> Path | None:
        done = [a for a in sorted(job.glob("attempt-*")) if parsed(a / "score-receipt.json")]
        return done[-1] if done else None

    def finish(self, job: Path, out: Path) -> None:
        """Verify in a separate process with the kit's own checks, then write this job's one row."""
        i, b = self.i, self.b
        with step("verify-failed"):
            manifest = job / "manifest.json"
            partial = out / "independent-verification.json"
            if partial.exists() and parsed(partial) is None:
                partial.unlink()  # our verifier was killed mid-write
            capture = parsed(job / "capture.json")
            queued = {"id": parsed(job / "run.json")["run_id"], "manifest_sha": i.raw_hash(manifest), "archive": capture["archive_sha256"]}
            try:
                score, verification = self.tick.run_verify(self.root, self.profile, queued, out, manifest)
                receipt, proof = parsed(score), parsed(verification)
                evaluation = parsed(b.checked(self.root, self.profile["evaluation"]))
                i.Coordinator.verify_independent(proof, queued, receipt, i.raw_hash(score),
                                                 receipt["evidence_sha256"], evaluation)
                b.need(receipt["epoch_per_seat"] == capture["iterations"][0], "score is for another checkpoint")
                draft = receipt["scores"]
                row = {"captured_utc": utc(receipt["captured_utc"]), "scored_utc": utc(),
                       "traversals_per_seat": receipt["epoch_per_seat"],
                       "deals": receipt["valid_six_rotation_deals"], "rotations": 6,
                       "candidate": b.interval(draft["candidate"]), "frozen_r6a": b.interval(draft["frozen_seed"]),
                       "difference": b.interval(draft["candidate_minus_seed"]), "proof": PROOF}
                parse_public(encode({"version": 1, "rows": [{**row, "seq": 1}],
                                     "last_attempt": {"utc": utc(), "status": "ok", "reason": "ok"}}))
            except Exception as exc:  # a verifier that cannot run counts too, or it would block every cycle
                unavailable = isinstance(exc, (OSError, subprocess.TimeoutExpired))
                reason = "verify-unavailable" if unavailable else "verify-failed"
                marks = len(list(job.glob("verify-rejected-*")))
                (job / f"verify-rejected-{marks + 1}").touch()
                if marks + 1 >= MAX_TRIES:  # the receipt stays in its attempt folder for manual recovery
                    b.persist(job / "failed.json", {"reason": reason})
                    print(f"{job.name}: gave up on a completed score; receipt kept in {out.name}", file=sys.stderr)
                print(f"{reason}: {exc!r}", file=sys.stderr)
                raise Stop(reason) from exc
            b.persist(job / "row.json", row)

    def one(self) -> str:
        i = self.i
        job = self.pending()
        if job and self.receipt(job):  # a completed score is never dropped, whatever the trainer is doing now
            self.finish(job, self.receipt(job))
            return "ok"
        if not self.active():
            return "trainer-not-running"
        if self.free(self.priv) < max(MIN_FREE, self.profile["min_free_bytes"]):
            return "low-disk"
        if job and not (job / "capture.json").exists():
            shutil.rmtree(job)  # nothing captured, so no deals were drawn
            job = None
        if job is None:
            if not self.make_room():
                return "spool-full"
            job = self.jobs / random_id("job")  # names the folder only; the deals come from run.json's run id
            job.mkdir(mode=0o700)
            with step("capture-failed"):
                captures = [parsed(p) for p in self.jobs.glob("*/capture.json")]
                previous = max([self.profile["epoch_floor"], *(c["iterations"][0] for c in captures if c)])
                before = datetime.now(timezone.utc).isoformat()
                self.b.persist(job / "selection.json", {
                    "previous_equal_traversals": previous, "minimum_equal_traversals": previous + 1,
                    "created_utc": before, "not_before_utc": before, "observed_complete_sweep": True})
                adapter_path = self.b.checked(self.root, self.profile["adapter"])
                pin = self.profile["adapter"]["sha256"]
                adapter = i.load_adapter(adapter_path, pin)
                for _ in range(INTAKE_TRIES):
                    capture = i.intake(self.profile["trainer"], self.snapshots, adapter, pin,
                                       v0_path=self.profile["v0_path"], after_iteration=previous)
                    if capture["status"] == "ready":
                        break
                else:
                    shutil.rmtree(job)
                    return "no-new-checkpoint"
                self.b.persist(job / "capture.json", capture)
        manifest = job / "manifest.json"
        if not manifest.exists():
            # Deals come only now: the copy is hashed and closed, and the run id that seeds them is fresh randomness.
            # It is saved before drawing, so a resume reuses it and never rerolls.
            try:
                with step("prepare-failed"), contextlib.closing(self.fresh.connect(self.priv / "physical-decks.sqlite")) as db:
                    if not (job / "run.json").exists():
                        self.b.persist(job / "run.json", {"run_id": random_id("r6c")})
                    self.b.prepare(self.root, job, parsed(job / "run.json")["run_id"], parsed(job / "capture.json"),
                                   parsed(job / "selection.json"), self.profile, db)
            except Stop:
                if (job / "prepare-rejected").exists():  # second time: give this capture up, or it blocks every cycle
                    self.b.persist(job / "failed.json", {"reason": "prepare-failed"})
                (job / "prepare-rejected").touch()
                raise
        try:
            self.tick.prove_worker_idle(self.root)
        except BlockingIOError:
            return "scorer-busy"
        attempt = len(list(job.glob("attempt-*"))) + 1
        if attempt > MAX_TRIES:
            self.b.persist(job / "failed.json", {"reason": "scorer-failed"})
            return "scorer-failed"
        out = job / f"attempt-{attempt}"
        try:
            with step("scorer-failed"):
                worker = self.b.checked(self.root, self.profile["worker"])
                subprocess.run([sys.executable, "-B", str(worker), "run", "--manifest", str(manifest),
                                "--expect", i.raw_hash(manifest), "--out", str(out)],
                               check=True, timeout=self.profile["runtime"]["wall_seconds"] + 5)
                self.b.need(parsed(out / "score-receipt.json") is not None, "scorer wrote no receipt")
        except Stop:
            out.mkdir(exist_ok=True)  # the attempt counts even if the worker died before creating its folder
            if attempt >= MAX_TRIES:
                self.b.persist(job / "failed.json", {"reason": "scorer-failed"})
            raise
        self.finish(job, out)
        return "ok"

    def finished(self) -> list[Path]:
        """Jobs whose copy and export may go, oldest first. A score without a row keeps both, for manual recovery."""
        keep = self.pending()
        return [d for d in sorted(self.jobs.glob("job-*"))
                if d != keep and ((d / "row.json").exists() or not self.receipt(d))]

    def copies(self, jobs: list[Path]) -> list[Path]:
        captures = [c for c in (parsed(d / "capture.json") for d in jobs) if c]
        named = [self.snapshots / Path(c["snapshot_id"]).name for c in captures]
        return [p for p in named if p.is_dir() and not p.is_symlink()]

    @staticmethod
    def exports(jobs: list[Path]) -> list[Path]:
        return [p for d in jobs for p in sorted(d.glob("attempt-*/candidate.unversioned.native.pkl"))]

    def prune(self) -> None:
        """Only files this cycle made: old seat copies and old exports. Every receipt stays."""
        done = self.finished()
        for copy in self.copies(done[:-KEEP_COPIES]):
            shutil.rmtree(copy)
        for export in self.exports(done)[:-KEEP_EXPORTS]:
            export.unlink()

    def make_room(self) -> bool:
        """Drop the oldest finished copies, then exports, until one more cycle fits under the cap.

        The cap covers copies and exports only: receipts and the deal registry are never deleted, so counting them
        would block the cycle for good. The free-disk stop still covers everything."""
        def fits() -> bool:
            exports = sum(p.stat().st_size for p in self.exports(sorted(self.jobs.glob("job-*"))))
            return tree_bytes(self.snapshots) + exports + CYCLE_BYTES <= self.profile["spool_cap_bytes"]

        done = self.finished()
        for old in [*self.copies(done), *self.exports(done)]:
            if fits():
                return True
            shutil.rmtree(old) if old.is_dir() else old.unlink()
        return fits()

    def drop_partial_copies(self) -> None:
        """Copies in our own store that no job names: an interrupted intake left them. Only call holding the lock."""
        named = set(self.copies(list(self.jobs.glob("job-*"))))
        for partial in [p for p in self.snapshots.iterdir() if p not in named]:
            if partial.is_dir() and not partial.is_symlink():
                shutil.rmtree(partial)
            else:
                partial.unlink()

    def attempts(self) -> str:
        """One cycle, plus the second attempt at once if the slot still has room for it."""
        try:
            return self.one()
        except Stop as stop:
            left = SLOT - self.now() % SLOT
            retry = str(stop) in ("scorer-failed", "verify-failed", "verify-unavailable")
            if not (retry and self.pending() and left >= RETRY_ROOM):
                raise
            print(f"cycle: {stop}; second attempt in this slot")
            return self.one()

    def run(self, outbox: Path) -> int:
        os.umask(0o077)
        for d in (self.priv, self.jobs, self.snapshots):
            d.mkdir(mode=0o700, exist_ok=True)
        with (self.priv / "cycle.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print("another cycle is running; nothing done")
                return 0
            try:
                with step("internal-error"):
                    self.profile, self.tick, self.b, self.fresh, self.i = load_kit(self.root)
                    self.drop_partial_copies()
                    try:
                        reason = self.attempts()
                    finally:
                        self.prune()
            except Stop as stop:
                reason = str(stop)
            # A refused install must not start a public card by itself.
            if reason != "not-authorized" or outbox.exists():
                publish_outbox(outbox, reason, self.rows())
            print(f"cycle: {reason}")
            return 1 if REASONS[reason] == "failed" else 0


# ---------------------------------------------------------------- publication check

def fetch(url: str) -> bytes:
    req = urllib.request.Request(f"{url}?t={int(time.time())}", headers={"User-Agent": "r6-cycle-check"})
    with urllib.request.urlopen(req, timeout=60) as res:
        return res.read(20_000_000)


def verify_published(outbox: Path, delay: float, tries: int, every: float, get=fetch) -> bool:
    rows = read_public(outbox)["rows"] if outbox.exists() else []
    if not rows:
        print("no score yet; nothing to check")
        return True
    row = rows[-1]
    time.sleep(delay)
    main_ok = page_ok = False
    for n in range(tries):
        if n:
            time.sleep(every)
        try:
            main_ok = row in parse_public(get(PUBLIC_JSON_URL))["rows"]
            page_ok = row_html(row) in get(PAGE_URL).decode("utf-8")
        except (OSError, ValueError, TypeError, KeyError) as exc:
            print(f"check {n + 1}: {exc!r}", file=sys.stderr)
        if main_ok and page_ok:
            break
    atomic_write(outbox.parent.parent / "published-check.json", encode(
        {"utc": utc(), "seq": row["seq"], "scored_utc": row["scored_utc"], "main": main_ok, "page": page_ok}))
    print(f"row {row['seq']}: main={main_ok} page={page_ok}")
    return main_ok and page_ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run")
    run.add_argument("--kit", type=Path, required=True)
    run.add_argument("--outbox", type=Path, default=DEFAULT_OUTBOX)
    imp = sub.add_parser("import-outbox")
    imp.add_argument("outbox", type=Path)
    imp.add_argument("published", type=Path)
    check = sub.add_parser("verify-published")
    check.add_argument("--outbox", type=Path, default=DEFAULT_OUTBOX)
    check.add_argument("--delay", type=float, default=900)
    check.add_argument("--tries", type=int, default=5)
    check.add_argument("--every", type=float, default=600)
    a = parser.parse_args(argv)
    if a.cmd == "run":
        return Cycle(a.kit).run(a.outbox)
    if a.cmd == "import-outbox":
        if import_outbox(a.outbox, a.published):
            return 0
        print("r6-cycle outbox rejected; the published file is unchanged", file=sys.stderr)
        return 1
    return 0 if verify_published(a.outbox, a.delay, a.tries, a.every) else 1


if __name__ == "__main__":
    sys.exit(main())
