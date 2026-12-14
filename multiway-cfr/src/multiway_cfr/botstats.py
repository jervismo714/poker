"""Play stats (VPIP, PFR, won, c-bet, 3-bet, WTSD, W$SD) of every rule opponent, for the dashboard's bot table.

    python -m multiway_cfr.botstats --out dashboard/bot-stats.json

Each opponent plays one seat per deal in turn against rules + EV everywhere else (the same company the trained
versions' stats are measured in, so the rows compare), at 3 and 9 seats. The file records a hash of the code
that decides how these bots play; a run with an up-to-date file exits at once, so the dashboard publisher can call
it every time and the numbers follow the code on main. Offline only: simulated deals between scripted bots.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing
import os
import time
from pathlib import Path

from . import playstats
from .blackrain import BlackRainTag
from .bots import Policy
from .game import ALL_IN, CALL, FOLD, Config, State
from .rules_bot import RulesBot
from .styles import CallingStation, LooseAggressive, Nit

ROOT = Path(__file__).resolve().parents[2]  # multiway-cfr/
ADVISOR = ROOT.parent / "poker-advisor"
SIZES = (3, 6, 9)
DEALS = 990  # a multiple of 3, 6 and 9: every seat plays the same number of deals
BOTS = ("rules", "tag", "lag", "nit", "station", "raiser")


def always_raise(state: State, player: int) -> str:
    """A test bot: raises every hand preflop (up to a 3-bet), bets the flop once when checked to, then gives up."""
    actions = state.legal_actions()
    raises = [a for a in actions if a not in (FOLD, CALL, ALL_IN)]
    to_call = state.top - state.bets[player]
    if state.street == 0:
        if raises and state.raises < 2:
            return raises[0]
        return FOLD if to_call > 0 and FOLD in actions else CALL
    if to_call == 0:
        return raises[0] if state.street == 1 and raises else CALL
    return FOLD if FOLD in actions else CALL


def code_hash() -> str:
    """The code that decides how the measured bots play and how stats are counted."""
    here = Path(__file__).resolve().parent
    files = [here / f"{m}.py" for m in ("botstats", "playstats", "blackrain", "styles", "rules_bot", "game", "cards",
                                         "evaluate", "bots")]
    files += sorted(p for p in ADVISOR.rglob("*.js") if "node_modules" not in p.parts and "tests" not in p.parts)
    h = hashlib.sha256()
    for p in files:
        if p.exists():
            h.update(p.relative_to(ROOT.parent).as_posix().encode() + b"\0" + p.read_bytes())
    return h.hexdigest()[:16]


def policies(rules: RulesBot) -> dict[str, Policy]:
    return {"rules": rules.choose, "tag": BlackRainTag(seed=7).choose, "lag": LooseAggressive(seed=7).choose,
            "nit": Nit(seed=7).choose, "station": CallingStation(seed=7).choose, "raiser": always_raise}


def _one(job: tuple[int, str, int]) -> tuple[int, str, dict]:
    players, name, deals = job
    rules = RulesBot()
    try:
        return players, name, playstats.observe(policies(rules)[name], rules.choose, Config(players=players), deals)
    finally:
        rules.close()


def measure(deals: int = DEALS, sizes: tuple[int, ...] = SIZES, workers: int = 1) -> dict:
    """``{"3": {"tag": stats, ...}, "9": {...}}``; each bot and size is its own job (with its own rules worker)."""
    jobs = [(n, name, deals) for n in sizes for name in BOTS]
    if workers > 1:
        with multiprocessing.get_context("fork").Pool(workers) as pool:
            done = pool.map(_one, jobs, chunksize=1)
    else:
        done = [_one(job) for job in jobs]
    out: dict[str, dict] = {}
    for players, name, stats in done:
        out.setdefault(str(players), {})[name] = stats
    return out


def load(path: Path) -> dict | None:
    try:
        doc = json.loads(path.read_text())
        return doc if isinstance(doc, dict) and isinstance(doc.get("tables"), dict) else None
    except (OSError, ValueError):
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--deals", type=int, default=DEALS)
    parser.add_argument("--force", action="store_true", help="measure even when the file matches the code")
    parser.add_argument("--workers", type=int, default=1, help="processes to measure with (each starts its own node)")
    args = parser.parse_args()
    code = code_hash()
    old = load(args.out)
    if old and old.get("code") == code and old.get("deals") == args.deals and not args.force:
        print(f"{args.out} is up to date ({code})")
        return
    started = time.time()
    doc = {"code": code, "deals": args.deals, "opponents": "rules", "at": int(time.time()),
           "tables": measure(args.deals, workers=args.workers)}
    doc["minutes"] = round((time.time() - started) / 60, 1)
    tmp = args.out.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    os.replace(tmp, args.out)
    print(f"wrote {args.out} in {doc['minutes']} min ({code})")


if __name__ == "__main__":
    main()
