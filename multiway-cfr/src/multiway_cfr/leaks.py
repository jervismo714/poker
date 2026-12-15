"""Where the trained 6-max bot wins or loses against rules + EV compared with the untrained bot it started from.

Read only: plays the rules + EV score's deals twice per seat, once with the trained bot (``strategy.pkl``, the learned
rows over the champion hybrid) and once with the untrained base (the champion hybrid with its fallback alone, the
``field`` of an unpromoted run), the other seats rules + EV both times. The difference of the two results in that
seat is filed under the first decision where the two bots acted differently (seat, street, situation, the trained
bot's action against the base's, the hand), so the groups add up to the gap between the two rules + EV scores.

    PYTHONPATH=src python3 -m multiway_cfr.leaks --strategy ~/poker-bot/strategy.pkl \\
        --champion ~/poker-bot/champion.pkl --deals 2500 --workers 4 --out ~/poker-bot/leaks.json

Prints the gap and the biggest groups (bb/100, the score's own unit); ``--out`` keeps every group. Nothing is
written anywhere else and no service is touched.
"""

from __future__ import annotations

import argparse
import json
import math
import multiprocessing
import random
import time
from collections import defaultdict
from pathlib import Path

from . import coarse, safe_pickle
from .abstraction import signature
from .blackrain import hand_label, strength
from .evaluate import play_adjusted
from .exploit import SCORE_EQUITY, SCORE_SEED, is_tie
from .export_compare import make_bot
from .game import ALL_IN, CALL, FOLD, Config, Deal, State
from .hybrid import _config, load, three_handed
from .playstats import position
from .rules_bot import DEFAULT_ITERATIONS, RulesBot, advisor_spot

STREETS = ("preflop", "flop", "turn", "river")


def action_name(state: State, action: str) -> str:
    """fold, check, call, bet, raise or all-in."""
    if action == FOLD:
        return "fold"
    if action == CALL:
        return "call" if state.top > state.bets[state.to_move] else "check"
    if action == ALL_IN:
        return "all-in"
    return "raise" if state.top > state.bets[state.to_move] or state.street == 0 else "bet"


def situation(state: State, player: int) -> str:
    """What the player faces: preflop the advisor's ``facing`` (none, limp, raise, threebet), after the flop
    whether there is a bet to call, with how many opponents."""
    kind, inp = advisor_spot(state, player)
    if kind == "pre":
        return {"none": "first in", "limp": "after limpers", "raise": "facing a raise",
                "threebet": "facing a 3-bet+"}[inp["facing"]]
    facing = "facing a bet" if inp["toCall"] > 0 else "checked to" if state.history.split("/")[-1] else "first to act"
    return f"{facing}, {inp['opponents']} opp"


def hand(state: State, player: int) -> str:
    hole = tuple(state.deal.hole[player])
    if state.street == 0:
        return hand_label(hole)
    return strength(hole, tuple(state.deal.board[: (0, 3, 4, 5)[state.street]]))


class Recorder:
    """Wraps the policy in one seat and keeps what it did there: ``(street, situation, hand, action)``."""

    def __init__(self, policy, seat: int) -> None:
        self.policy, self.seat, self.moves, self.states = policy, seat, [], []

    def __call__(self, state: State, player: int) -> str:
        action = self.policy(state, player)
        if player == self.seat and len(state.legal_actions()) > 1:
            self.states.append(state)
            self.moves.append((state.street, situation(state, player), hand(state, player),
                               action_name(state, action)))
        return action


def pot_class(state: State) -> str:
    pot = state.pot / state.cfg.big_blind
    return "pot<4bb" if pot < 4 else "pot 4-12bb" if pot < 12 else "pot 12-30bb" if pot < 30 else "pot 30bb+"


def cause(state: State, player: int, rows: dict[str, dict]) -> str:
    """Which export step made the learned action differ: ``rows`` are variants ``C``, ``D`` (no TAG slack) and ``E``
    (no TAG preference) of ``export_compare``."""
    n = len(state.legal_actions())
    c, d, e = (coarse.row_for(rows[v], state, player, n) for v in ("C", "D", "E"))
    if c is None:
        return "no row (base)"
    if is_tie(c):
        return "tied actions"
    if c != d:
        return "TAG slack"
    return "TAG weighting" if d != e else "plain greedy row"


def first_difference(mine: list, base: list) -> tuple | None:
    """The trained bot's first move that differs from the base's on the same deal, or ``None`` when every move
    the two made matched (the seat's results then differ only by the other seats' own sampling)."""
    for a, b in zip(mine, base):
        if a[3] != b[3]:
            return a[0], a[1], a[2], a[3], b[3]
    return None


_JOB: dict = {}


def _work(args: tuple[int, int]) -> dict:
    start, stop = args
    learned, champion, cfg3, cfg = _JOB["learned"], _JOB["champion"], _JOB["cfg3"], _JOB["cfg"]
    seed, luck_samples = _JOB["seed"], _JOB["luck"]
    rules = RulesBot(_JOB["iterations"])
    try:
        # two bots of their own, re-seeded per deal and seat: the lines shared one stateful base before, which made
        # them disagree by chance (15 Dec review)
        bot = make_bot(learned, champion, cfg3, rules.choose, _JOB["base"], 77)
        base = make_bot(_JOB["other"], champion, cfg3, rules.choose, _JOB["base"], 77)
        rng = random.Random(seed)
        rows = []
        for i in range(stop):
            deal = Deal.random(rng, cfg.players)
            if i < start:
                continue
            settle = lambda: random.Random(seed * 1_000_003 + i)  # noqa: E731
            luck = seed * 1_000_003 + i
            for seat in range(cfg.players):
                lines, results, states = [], [], []
                for policy in (bot, base):
                    rec = Recorder(policy, seat)
                    policies = [rec if p == seat else rules.choose for p in range(cfg.players)]
                    _raw, adj = play_adjusted(deal, policies, cfg, settle(), SCORE_EQUITY, luck_samples, luck)
                    lines.append(rec.moves)
                    states.append(rec.states)
                    results.append(adj[seat])
                diff = (results[0] - results[1]) / cfg.big_blind
                where = first_difference(*lines)
                extra = {}
                if where is not None:
                    k = next(i for i, (a, b) in enumerate(zip(*lines)) if a[3] != b[3])
                    at = states[0][k]
                    extra = {"eligible": "folded to BTN (3-max chart)" if three_handed(at, cfg3) is not None
                             else "earlier position (fallback)", "pot": pot_class(at)}
                    if _JOB["explain"]:
                        extra["cause"] = cause(at, seat, _JOB["explain"])
                rows.append((seat, diff, where, extra))
    finally:
        rules.close()
    return {"rows": rows}


def compare(learned: dict, champion: dict, cfg3: Config, cfg: Config, deals: int, workers: int, seed: int = SCORE_SEED,
            luck: int = 200, iterations: int = DEFAULT_ITERATIONS, base: str = "tag", other: dict | None = None,
            explain: dict | None = None) -> dict:
    """The gap (trained minus base, bb/100 over the deals and seats) and its groups. ``other``: the rows of the bot
    compared against (default none, the untrained base); ``explain``: see ``cause``."""
    _JOB.update(other=other or {}, explain=explain, learned=learned, champion=champion, cfg3=cfg3, cfg=cfg, seed=seed, luck=luck,
                iterations=iterations, base=base)
    per = -(-deals // max(workers, 1))
    jobs = [(k * per, min((k + 1) * per, deals)) for k in range(workers) if k * per < deals]
    if workers > 1:
        with multiprocessing.get_context("fork").Pool(len(jobs)) as pool:
            parts = pool.map(_work, jobs)
    else:
        parts = [_work(job) for job in jobs]
    rows = [r for part in parts for r in part["rows"]]
    return summarise_rows(rows, deals, cfg.players)


def summarise_rows(rows: list, deals: int, players: int) -> dict:
    """bb/100 of each group: a group's sum over ``deals * players`` seat-deals, so the groups add up to the gap."""
    scale = 100 / (deals * players)
    per_deal = defaultdict(float)
    for k, (seat, diff, *_) in enumerate(rows):
        per_deal[k // players] += diff
    values = [v / players * 100 for v in per_deal.values()]
    mean = sum(values) / len(values) if values else 0.0
    se = math.sqrt(sum((v - mean) ** 2 for v in values) / max(len(values) - 1, 1) / max(len(values), 1)) if values else 0.0
    groups: dict[str, dict[str, list[float]]] = {name: defaultdict(lambda: [0.0, 0, 0.0]) for name in
                                                  ("seat", "street", "spot", "hand")}
    for seat, diff, where, *extra in rows:
        pos = position(players, seat)
        if where is None:
            keys = {"seat": pos, "street": "same play", "spot": f"{pos} same play", "hand": "same play"}
        else:
            street, sit, held, mine, theirs = where
            spot = f"{pos} {STREETS[street]} {sit}: bot {mine}, base {theirs}"
            keys = {"seat": pos, "street": STREETS[street], "spot": spot, "hand": f"{spot} [{held}]"}
        keys.update({k: v for k, v in (extra[0] if extra else {}).items()})
        for name, key in keys.items():
            groups.setdefault(name, defaultdict(lambda: [0.0, 0, 0.0]))
            cell = groups[name][key]
            cell[0] += diff
            cell[1] += 1
            cell[2] += diff * diff
    out = {"gap": round(mean, 2), "se": round(se, 2), "deals": deals}
    for name, table in groups.items():
        ordered = sorted(table.items(), key=lambda kv: kv[1][0])
        out[name] = [{"key": k, "bb100": round(v[0] * scale, 2), "count": v[1],
                      # rough: counts the seats of a deal as independent
                      "ci95": round(1.96 * math.sqrt(max(v[2] - v[0] ** 2 / (deals * players), 0.0)) * scale, 2)}
                     for k, v in ordered]
    return out


def report(result: dict, top: int = 8) -> str:
    lines = [f"Trained minus base against rules + EV: {result['gap']:+.1f} ± {result['se']:.1f} bb/100 "
             f"over {result['deals']} deals"]
    for name in ("seat", "street"):
        lines.append(f"By {name}: " + ", ".join(f"{g['key']} {g['bb100']:+.1f}" for g in result[name]))
    lines.append("Biggest losses (where the two first acted differently):")
    lines += [f"  {g['bb100']:+6.1f}  {g['key']}  ({g['count']} times)" for g in result["spot"][:top]]
    lines.append("Biggest gains:")
    lines += [f"  {g['bb100']:+6.1f}  {g['key']}  ({g['count']} times)" for g in result["spot"][::-1][:top // 2]]
    lines.append("Hands behind the biggest losses:")
    lines += [f"  {g['bb100']:+6.1f}  {g['key']}  ({g['count']} times)" for g in result["hand"][:top]]
    return "\n".join(lines)


def read_strategy(path: Path) -> tuple[dict, Config]:
    state = safe_pickle.loads(path.read_bytes())
    if state.get("abstraction") != signature():
        raise SystemExit(f"{path} was saved under another card abstraction")
    return state["strategy"], _config(state["cfg"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--strategy", type=Path, required=True, help="the run's strategy.pkl (learned rows)")
    parser.add_argument("--champion", type=Path, required=True, help="the 3-player champion the run is built on")
    parser.add_argument("--deals", type=int, default=2500)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--luck-samples", type=int, default=200)
    parser.add_argument("--base", choices=("tag", "rules"), default="tag", help="the run's --base")
    parser.add_argument("--top", type=int, default=8)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.deals < 1 or args.workers < 1:
        parser.error("--deals and --workers must be 1 or more")
    learned, cfg = read_strategy(args.strategy)
    champion, cfg3 = load(args.champion)
    started = time.time()
    result = compare(learned, champion, cfg3, cfg, args.deals, args.workers, luck=args.luck_samples, base=args.base)
    result["minutes"] = round((time.time() - started) / 60, 1)
    print(report(result, args.top))
    if args.out:
        args.out.write_text(json.dumps(result, indent=1))
        print(f"All groups: {args.out}")


if __name__ == "__main__":
    main()
