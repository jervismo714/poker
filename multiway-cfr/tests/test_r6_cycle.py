"""r6_cycle.py against a fake kit: the real kit is private and is not in this repository."""
import fcntl
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import r6_cycle as rc  # noqa: E402

KIT_MODULES = ("tick", "bridge", "fresh_pool", "intake_coordinator")

FAKES = {
    "intake_coordinator.py": '''
import hashlib, json
from pathlib import Path
CONTROL = Path(__file__).resolve().parent.parent / "control.json"
def ctl(): return json.loads(CONTROL.read_text())
def raw_hash(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def load_adapter(p, h): return {}
def intake(source, store, adapter, pin, *, v0_path, after_iteration):
    c = ctl()
    open_jobs = [d for d in (Path(store).parent / "jobs").iterdir() if not (d / "capture.json").exists()]
    assert not any((d / "run.json").exists() or (d / "manifest.json").exists() for d in open_jobs)
    if c.get("torn"): raise ValueError("checkpoint checksum mismatch: /private/seat3")
    if c["epoch"] <= after_iteration: return {"status": "skip"}
    d = Path(store) / ("s%d" % c["epoch"]); d.mkdir(exist_ok=True)
    (d / "capture.tar").write_bytes(b"x")
    return {"status": "ready", "snapshot_id": d.name, "archive_sha256": raw_hash(d / "capture.tar"),
            "captured_utc": "2026-12-22T0%d:00:00.500000+00:00" % (c["epoch"] % 10), "iterations": [c["epoch"]] * 6}
class Coordinator:
    @staticmethod
    def verify_independent(*a): pass
''',
    "bridge.py": '''
import json
from pathlib import Path
def need(ok, msg):
    if not ok: raise ValueError(msg)
def checked(root, ref): return Path(root) / ref["path"]
def persist(path, value):
    data = json.dumps(value)
    if path.exists(): need(path.read_text() == data, "frozen")
    else: path.write_text(data)
def prepare(root, d, run_id, capture, selection, profile, registry):
    need(json.loads((d / "capture.json").read_text()) == capture, "copy not saved")
    need(json.loads((d / "run.json").read_text()) == {"run_id": run_id}, "run id not saved")
    need(d.name.split("-")[-1] != run_id.split("-")[-1], "folder id used for deals")
    if json.loads((root / "control.json").read_text()).get("prepare") == "crash": raise KeyboardInterrupt()
    persist(d / "manifest.json", {"run_id": run_id, "capture": capture["snapshot_id"]})
def interval(row): return {"bb100": round(row["bb100"], 2), "ci95": [round(x, 2) for x in row["ci95"]]}
''',
    "fresh_pool.py": '''
import sqlite3
def connect(p): return sqlite3.connect(str(p))
''',
    "policy_fingerprint.py": "",
    "tick.py": '''
import json, subprocess, sys
import intake_coordinator as i
def pin_table(root, profile): pass
def prove_worker_idle(root): pass
def run_verify(root, profile, job, out, man):
    if i.ctl().get("verify") == "timeout":
        raise subprocess.TimeoutExpired("verify", 1)
    if i.ctl().get("verify") == "oserror":
        raise OSError("gone")
    if i.ctl().get("verify") == "mismatch":
        raise subprocess.CalledProcessError(1, "verify")
    v = out / "independent-verification.json"
    v.write_text("{}")
    return out / "score-receipt.json", v
''',
}
WORKER = '''
import json, sys
from pathlib import Path
root = Path(__file__).resolve().parent
ctl = json.loads((root / "control.json").read_text())
a = dict(zip(sys.argv[2::2], sys.argv[3::2]))
out = Path(a["--out"]); out.mkdir()
if ctl.get("worker") == "fail": sys.exit(1)
if ctl.get("worker") == "fail-once" and not (root / "failed-once").exists():
    (root / "failed-once").touch()
    sys.exit(1)
man = json.loads(Path(a["--manifest"]).read_text())
epoch = int(man["capture"][1:])
def arm(v): return {"bb100": v, "ci95": [v - 3, v + 3], "se": 1.5}
m = ctl.get("mean", 12.0)
(out / "candidate.unversioned.native.pkl").write_bytes(b"p")
(out / "score-receipt.json").write_text(json.dumps({
    "captured_utc": "2026-12-22T0%d:00:00.500000+00:00" % (epoch % 10), "epoch_per_seat": epoch,
    "valid_six_rotation_deals": 10000, "evidence_sha256": "e",
    "scores": {"candidate": arm(m), "frozen_seed": arm(5.0), "candidate_minus_seed": arm(m - 5.0)}}))
'''


class Kit:
    def __init__(self, tmp: Path):
        self.root = tmp / "bundle"
        self.outbox = tmp / "r6-cycle" / "public" / "r6-cycle-scores.json"
        here = self.root / "r6-auto-score-v1"
        here.mkdir(parents=True)
        for name, source in FAKES.items():
            (here / name).write_text(source)
        (self.root / "worker.py").write_text(WORKER)
        (self.root / "evaluation.json").write_text("{}")
        ref = lambda p: {"path": p, "sha256": ""}
        profile = {
            "workflow": {n: hashlib.sha256((here / n).read_bytes()).hexdigest() for n in FAKES},
            "adapter": ref("evaluation.json"), "evaluation": ref("evaluation.json"), "worker": ref("worker.py"),
            "runtime": {"wall_seconds": 60}, "epoch_floor": 643300,
            "min_free_bytes": 2 * 1024**3, "spool_cap_bytes": 8 * 1024**3, "trainer": "unused", "v0_path": "unused"}
        raw = json.dumps(profile).encode()
        (here / "profile.json").write_bytes(raw)
        (here / "AUTHORIZED").write_text(json.dumps({
            "schema": "r6-score-local-install-v1", "scope": "automatic private scoring; no promotion, no deployment",
            "profile_sha256": hashlib.sha256(raw).hexdigest(), "approved": True}))
        self.set(epoch=643401)

    def set(self, **control):
        (self.root / "control.json").write_text(json.dumps(control))

    def run(self, active=True, free=10**12, now=5 * 3600):  # 1 h left in the slot: no second attempt
        for name in KIT_MODULES:
            sys.modules.pop(name, None)
        sys.path[:] = [p for p in sys.path if not p.endswith("r6-auto-score-v1")]
        code = rc.Cycle(self.root, active=lambda: active, free=lambda p: free,
                        now=lambda: now).run(self.outbox)
        return code, rc.read_public(self.outbox) if self.outbox.exists() else None

    def jobs(self):
        return sorted((self.root / "r6-cycle-private" / "jobs").glob("job-*"))


@pytest.fixture
def kit(tmp_path):
    before = list(sys.path)
    yield Kit(tmp_path)
    sys.path[:] = before
    for name in KIT_MODULES:
        sys.modules.pop(name, None)


def test_a_full_cycle_publishes_one_row_with_no_private_strings(kit):
    code, doc = kit.run()
    assert code == 0 and doc["last_attempt"]["reason"] == "ok"
    row = doc["rows"][0]
    assert row["seq"] == 1 and row["proof"] == rc.PROOF and row["difference"]["bb100"] == 7.0
    assert row["captured_utc"] == "2026-12-22T01:00:00Z" and row["traversals_per_seat"] == 643401
    text = kit.outbox.read_text()
    assert not any(s in text for s in (str(kit.root), "bundle", "r6c-", "job-", "stopped", "V3"))


def test_trainer_down_low_disk_and_nothing_new_skip_and_keep_the_last_score(kit):
    kit.run()
    assert kit.run(active=False)[1]["last_attempt"]["reason"] == "trainer-not-running"
    assert kit.run(free=10**9)[1]["last_attempt"]["reason"] == "low-disk"
    code, doc = kit.run()  # the trainer has not moved past the scored checkpoint
    assert code == 0 and doc["last_attempt"] == {**doc["last_attempt"], "status": "skipped",
                                                 "reason": "no-new-checkpoint"}
    assert len(doc["rows"]) == 1 and len(kit.jobs()) == 1


def test_a_negative_score_is_published_and_rows_only_append(kit):
    kit.run()
    first = rc.read_public(kit.outbox)["rows"]
    kit.set(epoch=643402, mean=-20.0)
    doc = kit.run()[1]
    assert doc["rows"][:1] == first and doc["rows"][1]["difference"]["bb100"] == -25.0


def test_torn_copy_and_scorer_failure(kit):
    kit.set(epoch=643401, torn=True)
    code, doc = kit.run()
    assert code == 1 and doc["last_attempt"]["reason"] == "capture-failed" and doc["rows"] == []
    assert "seat3" not in kit.outbox.read_text()
    kit.set(epoch=643402, worker="fail")
    assert kit.run()[1]["last_attempt"]["reason"] == "scorer-failed"
    job = kit.jobs()[-1]
    manifest = (job / "manifest.json").read_bytes()
    kit.set(epoch=643403, worker="fail")  # the retry is the same capture and deals, not the newer checkpoint
    kit.run()
    assert (job / "manifest.json").read_bytes() == manifest and (job / "failed.json").exists()
    kit.set(epoch=643403)
    doc = kit.run()[1]
    assert [r["traversals_per_seat"] for r in doc["rows"]] == [643403]


def test_verify_mismatch_keeps_the_last_good_score_and_gives_up_after_two_tries(kit):
    kit.run()
    good = rc.read_public(kit.outbox)["rows"]
    kit.set(epoch=643402, verify="mismatch")
    for _ in range(2):
        code, doc = kit.run()
        assert code == 1 and doc["last_attempt"]["reason"] == "verify-failed" and doc["rows"] == good
    assert (kit.jobs()[-1] / "failed.json").exists()


def test_a_finished_score_survives_a_crash_even_if_the_trainer_stopped(kit, monkeypatch):
    monkeypatch.setattr(rc.Cycle, "finish", lambda *a: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        kit.run()
    monkeypatch.undo()
    kit.set(epoch=643409)
    doc = kit.run(active=False)[1]
    assert [r["traversals_per_seat"] for r in doc["rows"]] == [643401] and len(kit.jobs()) == 1


def test_an_overlapping_cycle_does_nothing(kit):
    kit.run()
    before = kit.outbox.read_bytes()
    with (kit.root / "r6-cycle-private" / "cycle.lock").open("a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        kit.set(epoch=643402)
        assert kit.run()[0] == 0
    assert kit.outbox.read_bytes() == before and len(kit.jobs()) == 1


def test_refuses_without_the_owner_files_and_publishes_nothing(kit, capsys):
    (kit.root / "r6-auto-score-v1" / "AUTHORIZED").unlink()
    code, doc = kit.run()
    assert code == 1 and doc is None and "REFUSED" in capsys.readouterr().err


def test_retention_removes_only_old_copies_and_exports(kit, monkeypatch):
    monkeypatch.setattr(rc, "KEEP_COPIES", 1)
    monkeypatch.setattr(rc, "KEEP_EXPORTS", 1)
    kit.run()
    kit.set(epoch=643402)
    kit.run()
    assert [p.name for p in (kit.root / "r6-cycle-private" / "snapshots").iterdir()] == ["s643402"]
    assert len(list(kit.root.glob("r6-cycle-private/jobs/*/attempt-1/*.pkl"))) == 1
    assert len(list(kit.root.glob("r6-cycle-private/jobs/*/attempt-1/score-receipt.json"))) == 2


def test_import_outbox_rejects_invalid_or_rewritten_history(kit, tmp_path):
    kit.run()
    published = tmp_path / "published.json"
    assert rc.import_outbox(kit.outbox, published)
    good = published.read_bytes()
    doc = json.loads(good)
    bad = tmp_path / "bad.json"
    for change in (lambda d: d["rows"].clear(), lambda d: d["rows"][0]["difference"].update(bb100=99),
                   lambda d: d.update(note="/home/ubuntu/private")):
        other = json.loads(good)
        change(other)
        bad.write_text(json.dumps(other))
        assert not rc.import_outbox(bad, published) and published.read_bytes() == good
    bad.write_text("{")
    assert rc.main(["import-outbox", str(bad), str(published)]) == 1 and doc["rows"]


def test_run_id_is_drawn_after_the_copy_and_reused_on_resume(kit):
    kit.set(epoch=643401, prepare="crash")  # the fakes check the order: copy saved, run id saved, then drawing
    with pytest.raises(KeyboardInterrupt):
        kit.run()
    job = kit.jobs()[-1]
    saved = (job / "run.json").read_bytes()
    kit.set(epoch=643409)
    doc = kit.run()[1]
    assert (job / "run.json").read_bytes() == saved and len(kit.jobs()) == 1
    assert json.loads((job / "manifest.json").read_text())["run_id"] == json.loads(saved)["run_id"]
    assert doc["rows"][0]["traversals_per_seat"] == 643401


@pytest.mark.parametrize("failure", ["timeout", "oserror"])
def test_a_verifier_that_cannot_run_stops_blocking_and_keeps_the_receipt(kit, monkeypatch, failure):
    monkeypatch.setattr(rc, "KEEP_COPIES", 1)
    monkeypatch.setattr(rc, "KEEP_EXPORTS", 1)
    kit.set(epoch=643401, verify=failure)
    for _ in range(2):
        code, doc = kit.run()
        assert code == 1 and doc["last_attempt"]["reason"] == "verify-unavailable"
    job = kit.jobs()[-1]
    assert (job / "failed.json").exists()
    kit.set(epoch=643402)
    assert [r["traversals_per_seat"] for r in kit.run()[1]["rows"]] == [643402]
    assert (job / "attempt-1" / "score-receipt.json").exists() and list(job.glob("attempt-1/*.pkl"))
    assert (kit.root / "r6-cycle-private" / "snapshots" / "s643401").is_dir()
    for mark in [job / "failed.json", *job.glob("verify-rejected-*")]:  # manual recovery
        mark.unlink()
    assert [r["traversals_per_seat"] for r in kit.run()[1]["rows"]] == [643402, 643401]


def test_second_attempt_runs_in_the_same_slot_only_with_room(kit):
    kit.set(epoch=643401, worker="fail-once")
    code, doc = kit.run(now=6 * 3600 - rc.RETRY_ROOM)
    assert code == 0 and len(doc["rows"]) == 1 and len(list(kit.jobs()[0].glob("attempt-*"))) == 2
    (kit.root / "failed-once").unlink()
    kit.set(epoch=643402, worker="fail-once")
    assert kit.run(now=6 * 3600 - rc.RETRY_ROOM + 1)[0] == 1
    assert len(list(kit.jobs()[-1].glob("attempt-*"))) == 1


def test_profile_limits_and_stale_partial_copies(kit, monkeypatch):
    kit.run()
    kit.set(epoch=643402)
    assert kit.run(free=rc.MIN_FREE - 1)[1]["last_attempt"]["reason"] == "low-disk"
    store = kit.root / "r6-cycle-private" / "snapshots"
    (store / ".intake-old").mkdir()
    with monkeypatch.context() as m:
        m.setattr(rc, "CYCLE_BYTES", 8 * 1024**3 + 1)  # no pruning can make room
        assert kit.run()[1]["last_attempt"] | {"utc": ""} == {"utc": "", "status": "failed", "reason": "spool-full"}
    assert not (store / ".intake-old").exists() and len(kit.jobs()) == 1
    assert rc.KEEP_COPIES * 110e6 + rc.KEEP_EXPORTS * 26e6 + rc.CYCLE_BYTES < 6 * 1024**3


def test_a_full_spool_drops_the_oldest_copy_and_recovers(kit, monkeypatch):
    kit.run()
    kit.set(epoch=643402)
    store = kit.root / "r6-cycle-private" / "snapshots"
    first, = store.iterdir()
    (first / "big").write_bytes(b"x" * 10_000)
    receipts = kit.root / "r6-cycle-private" / "jobs" / "receipts-grow"
    receipts.write_bytes(b"x" * 100_000)  # never pruned, so it must not count against the cap
    monkeypatch.setattr(rc, "CYCLE_BYTES", 8 * 1024**3 - 5_000)
    assert kit.run()[1]["last_attempt"]["reason"] == "ok"
    assert not first.exists() and receipts.exists()


def test_a_copy_no_job_names_is_removed(kit):
    kit.run()
    store = kit.root / "r6-cycle-private" / "snapshots"
    (store / "orphan").mkdir()
    kit.set(epoch=643402)
    kit.run()
    assert sorted(p.name for p in store.iterdir()) == ["s643401", "s643402"]


def test_both_publishers_fingerprint_the_same_files():
    root = SCRIPTS.parent.parent
    lists = [[line for line in (root / p).read_text().splitlines() if "code=$(cat " in line][0].strip()
             for p in ("scripts/publish_dashboard.sh", ".github/workflows/dashboard.yml")]
    assert lists[0] == lists[1] and "r6-cycle-scores.json" in lists[0] and "r6_cycle.py" in lists[0]


@pytest.fixture
def monitor():
    spec = importlib.util.spec_from_file_location("monitor_r6_cycle", SCRIPTS / "monitor.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_card_and_publication_check(kit, monitor, monkeypatch):
    doc = kit.run()[1]
    scored = monitor.datetime.fromisoformat(doc["rows"][0]["scored_utc"].replace("Z", "+00:00")).timestamp()
    card = monitor.r6_cycle_card(doc, scored + 60)
    assert rc.row_html(doc["rows"][0]) in card and "⚠️" not in card
    stamp = "2026-12-22T17:27:43Z"
    assert rc.row_time(stamp) == monitor.zh_when(rc.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp())
    assert card.index("配對差額") < card.index("訓練緊嘅版本")
    assert "超過 8 個鐘" in monitor.r6_cycle_card(doc, scored + 9 * 3600)
    failed = {**doc, "last_attempt": {"utc": doc["last_attempt"]["utc"], "status": "failed", "reason": "scorer-failed"}}
    assert "最近一次失敗" in monitor.r6_cycle_card(failed, scored)
    assert monitor.r6_cycle_card(None, scored) == ""
    assert card in monitor.static_page({"r6_cycle": doc}, scored + 60)

    pages = {rc.PUBLIC_JSON_URL: kit.outbox.read_bytes(), rc.PAGE_URL: card.encode()}
    assert rc.verify_published(kit.outbox, 0, 1, 0, get=pages.__getitem__)
    pages[rc.PAGE_URL] = b"<html>old</html>"
    assert not rc.verify_published(kit.outbox, 0, 2, 0, get=pages.__getitem__)
    record = json.loads((kit.outbox.parent.parent / "published-check.json").read_text())
    assert record["main"] is True and record["page"] is False
