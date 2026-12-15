#!/usr/bin/env python3
"""P1a: the R4 mix (control) against more rules + EV and less real-table opponent (trial), from copies of one state.
Runbook: docs/mac-p1a.md. Prints the command and stops unless --approved (Jervis's yes).

    PYTHONPATH=src python3 scripts/p1a.py run control --state R4_COPY --champion champion.pkl --unit unit --out DIR --hours 24
    PYTHONPATH=src python3 scripts/p1a.py match DIR 24      # both arms' snapshots at equal traversals per seat
"""
import argparse
import os
import pickle
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from multiway_cfr.export_compare import unit_options

ARMS = {"control": {"rules_share": "0.2", "real_share": "0.3"}, "trial": {"rules_share": "0.4", "real_share": "0.1"}}
SHARES = ("rules", "tag", "pool", "lag", "counter", "aggro", "shover", "real")
STATE = ("seat*.ckpt", "field.pkl", "field-score.json", "field-sides.json", "league", "rules-table-*.json.gz",
         "rotation.json")


def arm_argv(unit_text: str, arm: str, champion: Path, workdir: Path) -> list[str]:
    opts = unit_options(unit_text)
    for name in ("replay_hands", "history"):
        opts.pop(name, None)
    opts.update(ARMS[arm], champion=str(champion), workdir=str(workdir), history=f"p1a-{arm}-history.json",
                promote=True, promote_hold=True, score_minutes="100000")  # one score at the start, field never written
    total = sum(float(opts.get(f"{n}_share", 0)) for n in SHARES)
    assert abs(total - 0.9) < 1e-9, f"named shares are {total}; the field must get the other 0.10"
    argv = []
    for name, value in opts.items():
        argv.append("--" + name.replace("_", "-"))
        if value is not True:
            argv.append(str(value))
    return argv


def run(args) -> None:
    work = args.out / args.arm
    argv = [sys.executable, "-u", "-m", "multiway_cfr.exploit", *arm_argv(args.unit.read_text(), args.arm,
                                                                         args.champion.resolve(), work.resolve())]
    print(" ".join(argv))
    if not args.approved:
        raise SystemExit("not started: pass --approved once Jervis has said yes")
    work.mkdir(parents=True)  # never continue into or over an earlier run
    for pattern in STATE:
        for src in args.state.glob(pattern):
            copy = shutil.copytree if src.is_dir() else shutil.copyfile
            copy(src, work / src.name)
    for path in work.rglob("*"):
        path.chmod(path.stat().st_mode | 0o200)
    # no upload: a history from here must never replace the VM's on the public release
    env = {**os.environ, "COTRAIN_REPO": "invalid/none", "GH_TOKEN": "", "GITHUB_TOKEN": ""}
    proc = subprocess.Popen(argv, env=env, start_new_session=True)
    start, n = time.time(), 0
    try:
        while proc.poll() is None and time.time() - start < args.hours * 3600:
            time.sleep(30)
            if time.time() - start >= (n + 1) * 1800:
                n += 1
                snap = args.out / f"{args.arm}-snapshots" / f"{n:04d}"
                snap.mkdir(parents=True)
                for ckpt in work.glob("seat*.ckpt"):  # saved by rename, so each copy is a whole file
                    shutil.copyfile(ckpt, snap / ckpt.name)
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGTERM)  # its own process group: trainers and node workers
    print(f"{args.arm}: stopped after {(time.time() - start) / 3600:.1f} h")


def traversals(path: Path) -> int:
    with path.open("rb") as f:
        return pickle.load(f)["iteration"]  # our own arm's checkpoint, never a downloaded file


def match(args) -> None:
    """DIR/matched-<hours>h/<arm>: per seat, each arm's snapshot nearest the smaller arm's count at HOURS."""
    snaps = {a: sorted((args.out / f"{a}-snapshots").iterdir()) for a in ARMS}
    last = {a: snaps[a][min(int(args.hours * 2), len(snaps[a])) - 1] for a in ARMS}
    for ckpt in sorted(last["control"].glob("seat*.ckpt")):
        target = min(traversals(last[a] / ckpt.name) for a in ARMS)
        for arm in ARMS:
            counts = {s: traversals(s / ckpt.name) for s in snaps[arm] if (s / ckpt.name).exists()}
            best = min(counts, key=lambda s: abs(counts[s] - target))
            out = args.out / f"matched-{args.hours:g}h" / arm
            out.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(best / ckpt.name, out / ckpt.name)
            print(f"{ckpt.name} {arm}: {counts[best]:,} traversals (target {target:,})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(required=True)
    p = sub.add_parser("run")
    p.add_argument("arm", choices=ARMS)
    for name in ("state", "champion", "unit", "out"):
        p.add_argument(f"--{name}", type=Path, required=True)
    p.add_argument("--hours", type=float, required=True)
    p.add_argument("--approved", action="store_true")
    p.set_defaults(func=run)
    p = sub.add_parser("match")
    p.add_argument("out", type=Path)
    p.add_argument("hours", type=float)
    p.set_defaults(func=match)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
