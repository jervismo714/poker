"""Rebuild the advisor's blueprint from the shared pool on the cotrain-data release.

    python3 tools/sync_blueprint.py [--repo OWNER/REPO] [--min-growth 0.10] [--force]

Downloads the playable strategy of the latest shared version, exports it to ``dist/blueprint.mwb.gz`` and
rebuilds ``dist/index.html``. Prints one JSON line and, when ``GITHUB_OUTPUT`` is set, ``changed=true|false``.
It leaves the working tree alone (and says "unchanged") when

* the strategy on the release is not yet the latest version's (a merge is mid-publish), or
* the pool has not grown by ``--min-growth`` (fraction of iterations) since the shipped blueprint, unless
  ``--force``. Every export adds several MB to git history, so tiny refreshes are skipped.

The export refuses a strategy trained under a different card abstraction. A strategy saved before
signatures existed (the whole pool so far) is accepted as unsigned, which the blueprint header records.
It fails, rather than ships, a blueprint above ``MAX_BYTES``: GitHub Pages dislikes big files, so past
that point the export needs down-sampling instead. Needs ``pip install -e ../multiway-cfr``.
"""
import argparse
import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from multiway_cfr.cotrain import stats, workflow
from multiway_cfr.cotrain.github import Release, find_token
from multiway_cfr.export import export

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build  # noqa: E402

TAG = "cotrain-data"
TARGET = build.OUT / "blueprint.mwb.gz"
MAX_BYTES = 40 * 2**20


def shipped_iterations() -> int:
    return int(build.blueprint_header(TARGET).get("iterations") or 0)


def latest_meta(release: Release, workdir: Path) -> dict:
    assets = release.assets()
    return workflow._base_meta(release, assets, workflow._latest(assets), workdir)


def report(summary: dict) -> None:
    print(json.dumps(summary))
    if path := os.environ.get("GITHUB_OUTPUT"):
        with open(path, "a") as f:
            f.write(f"changed={'true' if summary['changed'] else 'false'}\n"
                    f"iterations={summary.get('iterations') or 0}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "jervismo714/poker"))
    parser.add_argument("--min-growth", type=float, default=0.10)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    release = Release(args.repo, TAG, find_token())
    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name)
        meta = latest_meta(release, tmp)
        iterations, shipped = int(meta.get("iteration", 0)), shipped_iterations()
        if not args.force and shipped and iterations < shipped * (1 + args.min_growth):
            report({"changed": False, "reason": f"pool at {iterations:,} iterations, shipped {shipped:,}"})
            return 0
        strategy = stats._download_strategy(release, tmp)
        if strategy is None:
            report({"changed": False, "reason": "strategy on the release is not the latest version yet"})
            return 0
        saved_at = int(datetime.fromisoformat(meta["created"]).timestamp()) if meta.get("created") else None
        out = tmp / "blueprint.mwb.gz"
        summary = export(strategy, out, iterations, trust_unsigned=True, saved_at=saved_at)
        if out.stat().st_size > MAX_BYTES:
            raise SystemExit(f"blueprint is {out.stat().st_size >> 20} MB (limit {MAX_BYTES >> 20}); down-sample the export")
        TARGET.write_bytes(out.read_bytes())
    build.main()
    report({"changed": True, "version": meta.get("version"), **summary})
    return 0


if __name__ == "__main__":
    sys.exit(main())
