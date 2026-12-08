"""``python cotrain.py``: contribute training time to the shared checkpoint."""

from __future__ import annotations

import argparse
import getpass
import os
import subprocess
from pathlib import Path

from . import dashboard, store, workflow
from .github import GitHubError, Release, find_token

DEFAULT_REPO = "jervismo714/poker"
TAG = "cotrain-data"
DEFAULT_MINUTES = 120.0


def _who() -> str:
    try:
        name = subprocess.run(["git", "config", "user.name"], capture_output=True, text=True).stdout.strip()
    except OSError:
        name = ""
    return store.clean_name(name or getpass.getuser())


def main(argv: list[str] | None = None, default_workdir: Path = Path(".cotrain")) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=os.environ.get("COTRAIN_REPO", DEFAULT_REPO))
    parser.add_argument("--workdir", type=Path, default=default_workdir)
    sub = parser.add_subparsers(dest="command")
    run = sub.add_parser("run", help="train for a while and upload the result (default)")
    run.add_argument("--minutes", type=float, default=DEFAULT_MINUTES)
    run.add_argument("--workers", type=int, default=None, help="default: chosen from CPU and memory")
    run.add_argument("--name", default=None, help="your name on the contribution list")
    run.add_argument("--round-seconds", type=float, default=120.0, help=argparse.SUPPRESS)
    run.add_argument("--fresh", action="store_true", help="ignore an unfinished round")
    run.add_argument("--no-merge", action="store_true", help="do not try to merge afterwards")
    merge = sub.add_parser("merge", help="combine waiting contributions into the next shared checkpoint")
    merge.add_argument("--force", action="store_true", help="ignore the memory check")
    sub.add_parser("status", help="show the shared checkpoint and who contributed")
    init = sub.add_parser("init", help="(once) publish a checkpoint as the starting point")
    init.add_argument("checkpoint", type=Path)
    init.add_argument("--force", action="store_true")
    submit = sub.add_parser("submit", help="upload a checkpoint trained outside this tool")
    submit.add_argument("checkpoint", type=Path)
    submit.add_argument("--base-version", type=int, default=None)
    submit.add_argument("--name", default=None)
    strategy = sub.add_parser("strategy", help="download the playable strategy of the shared checkpoint")
    strategy.add_argument("--out", type=Path, default=Path("cotrain-strategy.pkl"))
    board = sub.add_parser("dashboard", help="publish the training dashboard page on GitHub Pages")
    board.add_argument("--file", type=Path, default=Path("runs/dashboard.html"))
    board.add_argument("--every", type=float, default=None, metavar="MINUTES",
                       help="keep republishing at this interval (default: once)")
    args = parser.parse_args(argv)

    if args.command is None:
        args = parser.parse_args([*(argv or []), "run"])
    command = args.command
    try:
        release = Release(args.repo, TAG, find_token())
        args.workdir.mkdir(parents=True, exist_ok=True)
        if command == "run":
            workflow.contribute(release, args.workdir, args.name and store.clean_name(args.name) or _who(),
                                args.minutes, args.workers, args.fresh, not args.no_merge,
                                args.round_seconds)
        elif command == "merge":
            workflow.merge(release, args.workdir, args.force)
        elif command == "status":
            workflow.status(release, args.workdir)
        elif command == "init":
            workflow.init(release, args.checkpoint, args.workdir, args.force)
        elif command == "submit":
            workflow.submit(release, args.checkpoint, args.workdir,
                            args.name and store.clean_name(args.name) or _who(), args.base_version)
        elif command == "dashboard":
            dashboard.run(args.file, args.repo, release, args.every)
        elif command == "strategy":
            workflow.fetch_strategy(release, args.out)
    except GitHubError as exc:
        raise SystemExit(f"\n{exc}")


if __name__ == "__main__":
    main()
