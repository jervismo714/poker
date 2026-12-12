"""``python cotrain.py``: contribute training time to the shared checkpoint."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from . import champion, dashboard, rulesets, stats, store, workflow
from .github import GitHubError, Release, find_token

DEFAULT_REPO = "jervismo714/poker"
TAG = os.environ.get("COTRAIN_TAG", "cotrain-data")
DEFAULT_MINUTES = 120.0
COMMANDS = {"run", "merge", "status", "init", "submit", "strategy", "dashboard", "stats", "slumbot", "champion", "rulesets"}


def build_parser(default_workdir: Path) -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", default=os.environ.get("COTRAIN_REPO", DEFAULT_REPO))
    common.add_argument("--workdir", type=Path, default=default_workdir)
    name = argparse.ArgumentParser(add_help=False)
    name.add_argument("--name", default=None,
                      help="label for your contributions (public!); default: a random id kept on this computer")

    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    classic_help = "merge with the old dict-based tables (about 2.5 GB per million situations) instead of the compact ones"
    run = sub.add_parser("run", parents=[common, name], help="train for a while and upload the result (default)")
    run.add_argument("--minutes", type=float, default=DEFAULT_MINUTES)
    run.add_argument("--workers", type=int, default=None, help="default: chosen from CPU and memory")
    run.add_argument("--round-seconds", type=float, default=120.0, help=argparse.SUPPRESS)
    run.add_argument("--fresh", action="store_true", help="throw away an unfinished round and start over")
    run.add_argument("--no-merge", action="store_true", help="do not try to merge afterwards")
    run.add_argument("--classic-merge", action="store_true", help=classic_help)
    merge = sub.add_parser("merge", parents=[common], help="combine waiting contributions into the next shared checkpoint")
    merge.add_argument("--classic-merge", action="store_true", help=classic_help)
    merge.add_argument("--force", action="store_true", help="ignore the memory check")
    merge.add_argument("--dry-run", action="store_true", help="show what would be merged or deleted, change nothing")
    sub.add_parser("status", parents=[common], help="show the shared checkpoint and who contributed")
    init = sub.add_parser("init", parents=[common], help="(once) publish a checkpoint as the starting point")
    init.add_argument("checkpoint", type=Path)
    init.add_argument("--force", action="store_true")
    submit = sub.add_parser("submit", parents=[common, name], help="upload a checkpoint trained outside this tool")
    submit.add_argument("checkpoint", type=Path)
    submit.add_argument("--base-version", type=int, default=None, help="default: worked out from the file")
    strategy = sub.add_parser("strategy", parents=[common], help="download the playable strategy of the shared checkpoint")
    strategy.add_argument("--out", type=Path, default=Path("cotrain-strategy.pkl"))
    board = sub.add_parser("dashboard", parents=[common], help="publish the training dashboard page (commits one file to main)")
    board.add_argument("--file", type=Path, default=Path("runs/dashboard.html"))
    board.add_argument("--every", type=float, default=None, metavar="MINUTES",
                       help="keep republishing at this interval (default: once)")
    pub = sub.add_parser("stats", parents=[common], help="publish the shared bot's strength and this computer's load for the hosted dashboard")
    pub.add_argument("--hands", type=int, default=1000, help="deals per table when a new shared version is scored")
    pub.add_argument("--every", type=float, default=None, metavar="MINUTES",
                     help="keep republishing at this interval (default: once)")
    champ = sub.add_parser("champion", parents=[common], help="score each new shared version on EV and keep the best one as champion")
    champ.add_argument("--hands", type=int, default=2000, help="deals per table (each played from every seat)")
    champ.add_argument("--every", type=float, default=None, metavar="MINUTES",
                       help="keep checking at this interval (default: once)")
    rules = sub.add_parser("rulesets", parents=[common], help="compare the champion with the advisor's rules + EV model for the dashboard's Rulesets tab")
    rules.add_argument("--hands", type=int, default=rulesets.HANDS, help="deals per table (as the champion runner)")
    rules.add_argument("--target-se", type=float, default=rulesets.TARGET_SE, help="stop the head-to-head at this standard error (bb/100)")
    rules.add_argument("--max-hands", type=int, default=rulesets.MAX_H2H_HANDS, help="most head-to-head deals per direction")
    rules.add_argument("--every", type=float, default=None, metavar="MINUTES",
                       help="keep checking for a new champion at this interval (default: once)")
    slumbot = sub.add_parser("slumbot", parents=[common], help="publish a Slumbot benchmark result (from holdem_cfr.slumbot --json)")
    slumbot.add_argument("result", type=Path)
    return parser


COMMON_OPTIONS = ("--repo", "--workdir")


def with_default_command(argv: list[str]) -> list[str]:
    """``python cotrain.py --minutes 60`` means ``run --minutes 60``.

    ``--repo``/``--workdir`` may also come before the command
    (``--repo OWNER/NAME merge``); they are moved after it, where the subcommand parsers read them.
    """
    if argv and argv[0] in ("-h", "--help"):
        return argv
    i = 0
    while i < len(argv) and argv[i].split("=", 1)[0] in COMMON_OPTIONS:
        i += 1 if "=" in argv[i] else 2
    if i < len(argv) and argv[i] in COMMANDS:
        return [argv[i], *argv[:i], *argv[i + 1:]]
    return ["run", *argv]


def main(argv: list[str] | None = None, default_workdir: Path = Path(".cotrain")) -> None:
    args = build_parser(default_workdir).parse_args(with_default_command(list(argv or [])))
    try:
        release = Release(args.repo, TAG, find_token())
        args.workdir.mkdir(parents=True, exist_ok=True)
        nickname = getattr(args, "name", None)
        who = store.clean_name(nickname) if nickname else workflow.anonymous_id(args.workdir)
        if args.command == "run":
            workflow.contribute(release, args.workdir, who, args.minutes, args.workers, args.fresh,
                                not args.no_merge, args.round_seconds, args.classic_merge)
        elif args.command == "merge":
            workflow.merge(release, args.workdir, args.force, args.dry_run, args.classic_merge)
        elif args.command == "status":
            workflow.status(release, args.workdir)
        elif args.command == "init":
            workflow.init(release, args.checkpoint, args.workdir, args.force)
        elif args.command == "submit":
            workflow.submit(release, args.checkpoint, args.workdir, who, args.base_version)
        elif args.command == "dashboard":
            dashboard.run(args.file, args.repo, args.every)
        elif args.command == "stats":
            stats.run(release, args.workdir / "stats", args.hands, args.every)
        elif args.command == "champion":
            champion.run(release, args.workdir, args.hands, args.every)
        elif args.command == "rulesets":
            rulesets.run(release, args.workdir, args.hands, args.every, args.target_se, args.max_hands)
        elif args.command == "slumbot":
            result = stats.upload_slumbot(release, args.workdir / "stats", args.result)
            print(f"published Slumbot result: {result['bb100']:+.1f} bb/100 over {result['hands']:,} hands")
        elif args.command == "strategy":
            workflow.fetch_strategy(release, args.out)
    except GitHubError as exc:
        raise SystemExit(f"\n{exc}")


if __name__ == "__main__":
    main()
