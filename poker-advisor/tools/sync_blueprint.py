"""Rebuild the advisor's blueprint from the cotrain-data release.

    python3 tools/sync_blueprint.py [--repo OWNER/REPO] [--min-growth 0.10] [--force]

When the release holds the bot trained against rules + EV (``exploit-strategy.pkl.xz`` and its ``.json``, uploaded by
``multiway_cfr.exploit``), that is the bot the advisor ships, re-exported whenever its version changes. Otherwise:

Downloads the playable strategy of the latest shared version, exports it to ``dist/blueprint.mwb.gz`` and
rebuilds ``dist/index.html``. ``--from-checkpoint`` exports from the latest shared checkpoint instead, straight from the
compact table (no strategy dict: the process holds about 0.25 GB per million infosets instead of 0.5; identical
output apart from the header's ``signed`` flag). A classic checkpoint is still read by a short-lived child that peaks at
about 0.8 GB per million, so the saving is only real once the pool's checkpoints are packed. Prints one JSON line and, when ``GITHUB_OUTPUT`` is set, ``changed=true|false``.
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
import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from multiway_cfr.cotrain import stats, workflow
from multiway_cfr.cotrain.github import GitHubError, Release, find_token
from multiway_cfr.cotrain import store
from multiway_cfr.export import export, export_checkpoint

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build  # noqa: E402

TAG = "cotrain-data"
EXPLOIT, EXPLOIT_INFO = "exploit-strategy.pkl.xz", "exploit-strategy.json"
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


def sync_exploit(release: Release, tmp: Path, force: bool) -> dict | None:
    """Ship the exploit bot when the release has one (``None``: no exploit bot, use the pool).

    Once an exploit bot is shipped the pool never replaces it without ``--force``, and half an upload is waited out."""
    assets = release.assets()
    shipped = build.blueprint_header(TARGET)
    if EXPLOIT not in assets or EXPLOIT_INFO not in assets:
        if EXPLOIT in assets or EXPLOIT_INFO in assets:
            return {"changed": False, "reason": "exploit bot upload in progress"}
        if shipped.get("source") == "exploit" and not force:
            return {"changed": False, "reason": "an exploit bot is shipped and the release has none; --force ships the pool"}
        return None
    try:
        release.download(assets[EXPLOIT_INFO], tmp / EXPLOIT_INFO)
    except GitHubError:  # swapped out between listing and download
        return {"changed": False, "reason": "exploit bot upload in progress"}
    info = json.loads((tmp / EXPLOIT_INFO).read_text())
    if not force and shipped.get("source") == "exploit" and shipped.get("exploit_version") == info["version"]:
        return {"changed": False, "reason": f"exploit v{info['version']} already shipped"}
    try:
        release.download(assets[EXPLOIT], tmp / EXPLOIT)
    except GitHubError:  # swapped out between listing and download
        return {"changed": False, "reason": "exploit bot upload in progress"}
    if info.get("sha256") and hashlib.sha256((tmp / EXPLOIT).read_bytes()).hexdigest() != info["sha256"]:
        return {"changed": False, "reason": "exploit bot and its info are mid-swap"}
    out = tmp / "blueprint.mwb.gz"
    summary = export(tmp / EXPLOIT, out, info.get("iterations"), saved_at=int(info["at"]) if info.get("at") else None,
                     extra={"source": "exploit", "exploit_version": info["version"]})
    return {"changed": True, "version": f"exploit v{info['version']}", **summary, "out": out}


def ship(out: Path) -> None:
    if out.stat().st_size > MAX_BYTES:
        raise SystemExit(f"blueprint is {out.stat().st_size >> 20} MB (limit {MAX_BYTES >> 20}); down-sample the export")
    TARGET.write_bytes(out.read_bytes())
    build.main()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "jervismo714/poker"))
    parser.add_argument("--min-growth", type=float, default=0.10)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--from-checkpoint", action="store_true", help="export from the latest shared checkpoint instead of the strategy asset")
    args = parser.parse_args()
    release = Release(args.repo, TAG, find_token())
    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name)
        exploit_summary = sync_exploit(release, tmp, args.force)
        if exploit_summary is not None:
            if exploit_summary["changed"]:
                ship(exploit_summary.pop("out"))
            report(exploit_summary)
            return 0
        meta = latest_meta(release, tmp)
        iterations, shipped = int(meta.get("iteration", 0)), shipped_iterations()
        if not args.force and shipped and iterations < shipped * (1 + args.min_growth):
            report({"changed": False, "reason": f"pool at {iterations:,} iterations, shipped {shipped:,}"})
            return 0
        saved_at = int(datetime.fromisoformat(meta["created"]).timestamp()) if meta.get("created") else None
        out = tmp / "blueprint.mwb.gz"
        if args.from_checkpoint:
            assets = release.assets()
            latest = workflow._unpacked(release, assets, store.base_name(workflow._latest(assets)), tmp, tmp)
            summary = export_checkpoint(latest, out, iterations, trust_unsigned=True, saved_at=saved_at)
        else:
            strategy = stats._download_strategy(release, tmp)
            if strategy is None:
                report({"changed": False, "reason": "strategy on the release is not the latest version yet"})
                return 0
            summary = export(strategy, out, iterations, trust_unsigned=True, saved_at=saved_at)
        ship(out)
    report({"changed": True, "version": meta.get("version"), **summary})
    return 0


if __name__ == "__main__":
    sys.exit(main())
