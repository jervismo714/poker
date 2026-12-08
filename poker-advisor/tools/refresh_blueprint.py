"""Re-export the latest training snapshot for the advisor page and commit it.

    python3 tools/refresh_blueprint.py ~/Desktop/poker/multiway-cfr/runs/shared/blueprint3-latest.pkl.xz [--push] [--branch main]

Reads the snapshot (and the iteration count from the ``.json`` that ``scripts/snapshot.py`` writes
beside it), writes ``dist/blueprint.mwb.gz``, rebuilds ``dist/index.html`` (it embeds the file's hash
as a cache-buster) and commits both. The checked-out branch must be ``--branch`` (default ``main``,
the one GitHub Pages serves); ``--push`` pushes exactly that branch. Does nothing when the snapshot
has not changed since the last export. Snapshots saved before abstraction signatures existed need
``--trust-unsigned``. Needs
``pip install -e ../multiway-cfr``; each export adds about 3 MB to the repository's history, so run it
every few hours rather than every few minutes.
"""
import argparse
import json
import subprocess
from pathlib import Path

from multiway_cfr.export import export

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "dist" / "blueprint.mwb.gz"
PAGE = ROOT / "dist" / "index.html"


def snapshot_info(snapshot: Path) -> dict:
    """Iteration count and save time from the ``.json`` that scripts/snapshot.py writes beside a snapshot."""
    info = snapshot.with_name(snapshot.name.removesuffix(".xz").removesuffix(".pkl") + ".json")
    return json.loads(info.read_text()) if info.exists() else {}


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True, capture_output=True, text=True).stdout


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--push", action="store_true", help="push --branch after committing")
    parser.add_argument("--branch", default="main", help="the only branch this may commit to")
    parser.add_argument("--trust-unsigned", action="store_true", help="accept a snapshot without a signature")
    args = parser.parse_args()
    current = git("rev-parse", "--abbrev-ref", "HEAD").strip()
    if current != args.branch:
        raise SystemExit(f"checked out {current!r}, expected {args.branch!r}; switch branches or pass --branch")

    info = snapshot_info(args.snapshot)
    iterations = info.get("iterations")
    summary = export(args.snapshot, TARGET, iterations, args.trust_unsigned,
                     int(info["saved_at"]) if "saved_at" in info else None)
    print(json.dumps(summary))
    if not git("status", "--porcelain", "--", str(TARGET)).strip():
        print("blueprint unchanged")
        return
    subprocess.run(["python3", str(ROOT / "build.py")], check=True)
    git("add", str(TARGET), str(PAGE))
    label = f"{iterations:,} iterations" if iterations else "latest snapshot"
    git("commit", "-m", f"Refresh advisor blueprint ({label})", "--", str(TARGET), str(PAGE))
    if args.push:
        git("push", "origin", args.branch)


if __name__ == "__main__":
    main()
