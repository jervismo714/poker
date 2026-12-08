"""Re-export the latest training snapshot for the advisor page and commit it.

    python3 tools/refresh_blueprint.py ~/Desktop/poker/multiway-cfr/runs/shared/blueprint3-latest.pkl.xz [--push]

Reads the snapshot (and the iteration count from the ``.json`` that ``scripts/snapshot.py`` writes
beside it), writes ``dist/blueprint.mwb.gz``, and commits it. ``--push`` also pushes the current
branch. Does nothing when the snapshot has not changed since the last export. Needs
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


def iterations_of(snapshot: Path) -> int | None:
    info = snapshot.with_name(snapshot.name.removesuffix(".xz").removesuffix(".pkl") + ".json")
    return json.loads(info.read_text()).get("iterations") if info.exists() else None


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True, capture_output=True, text=True).stdout


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--push", action="store_true", help="push the current branch after committing")
    args = parser.parse_args()

    iterations = iterations_of(args.snapshot)
    summary = export(args.snapshot, TARGET, iterations)
    print(json.dumps(summary))
    if not git("status", "--porcelain", "--", str(TARGET)).strip():
        print("blueprint unchanged")
        return
    git("add", str(TARGET))
    label = f"{iterations:,} iterations" if iterations else "latest snapshot"
    git("commit", "-m", f"Refresh advisor blueprint ({label})", "--", str(TARGET))
    if args.push:
        git("push")


if __name__ == "__main__":
    main()
