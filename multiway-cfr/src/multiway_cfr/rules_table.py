"""A lookup table of the rules + EV bot's answers, used only while training (``exploit --rules-table``).

Each real rules-bot answer is filed under a coarse key; once a key has been asked often enough and the bot has
given (nearly) the same answer every time, the table answers that key itself and the ``node`` worker is not asked.
Keys that stay mixed keep going to the real bot, so the table only replaces it where it is sure.

* Before the flop the key is the advisor's whole input with the two cards replaced by their hand class (AKs, 72o):
  the preflop chart and its EV check only look at the class, so the table agrees with the bot almost always.
* After the flop the key is the board size, the hand's strength against a random hand (``abstraction.ehs``,
  in twentieths), its draw level, the opponents, whether the pot was raised, the price of a call (in twentieths of
  the pot after calling), the bet's size against the pot, the stack-to-pot tier and whether the call puts most of the
  stack in. The bot's own answer comes from Monte Carlo equity against ranges, so this key only approximates it;
  hence the gate (``min_count`` answers, ``min_share`` of them the same).

Scoring never uses this table: ``score`` and the evaluations keep the real ``RulesBot``.
"""

from __future__ import annotations

import gzip
import json
import os
import time
from collections import Counter
from pathlib import Path

from .abstraction import draw_level, ehs, preflop_bucket
from .game import State
from .rules_bot import VERSION, RulesBot, advisor_spot, resolve

TABLE_VERSION = 1  # bump when the key changes
MIN_COUNT = 8
MIN_SHARE = 0.9


def _bin(x: float, edges: tuple[float, ...]) -> int:
    return next((i for i, e in enumerate(edges) if x <= e), len(edges))


def spot_key(state: State, player: int) -> str:
    """The table's key for what ``player`` faces (a short string)."""
    kind, inp = advisor_spot(state, player)
    hole = tuple(state.deal.hole[player])
    if kind == "pre":
        return "p|{players}|{posIndex}|{facing}|{limpers}|{callers}|{raiseTo}|{posted}|{stack}|".format(**inp) + str(
            preflop_bucket(hole))
    board = tuple(inp["board"])
    pot, to_call, stack = inp["pot"], inp["toCall"], inp["stack"]
    cost = min(to_call, stack)
    needed = cost / (pot + cost) if to_call > 0 and pot + cost > 0 else 0.0
    prior = pot - to_call
    bet_to_pot = to_call / prior if to_call > 0 and prior > 0 else 1.0
    spr = stack / pot if pot > 0 else 99.0
    return "|".join(str(v) for v in (
        "f", len(board), int(ehs(hole, board) * 20), draw_level(hole, board), inp["opponents"],
        int(inp["preflopRaised"]), int(to_call > 0), round(needed * 20), _bin(bet_to_pot, (0.4, 0.6, 0.85, 1.2)),
        0 if spr < 3 else 2 if spr > 8 else 1, int(cost >= stack * 0.6)))


def _answer(answer: dict) -> str:
    return json.dumps([answer.get("action"), answer.get("amount"), answer.get("betFrac")])


class RulesTable:
    """Policy ``(state, player) -> action`` that answers from the table where it is sure and asks ``rules`` elsewhere.

    ``rules`` is the real ``RulesBot``; every answer it gives is added to the table, so the table keeps growing
    while training runs. Counters: ``table_hits`` (answered by the table) and ``asked`` (sent to the real bot)."""

    def __init__(self, rules: RulesBot, min_count: int = MIN_COUNT, min_share: float = MIN_SHARE) -> None:
        self.rules = rules
        self.min_count, self.min_share = min_count, min_share
        self.cells: dict[str, Counter] = {}  # what this table was told (saved)
        self.base: dict[str, Counter] = {}  # what other seats' tables were told (read only, not saved again)
        self.sure: dict[str, dict] = {}  # keys the table answers, with the answer
        self.table_hits = self.asked = 0
        self.learn = True  # False: a frozen copy, so one scored bot never inherits another's answers

    def signature(self) -> dict:
        return {"table": TABLE_VERSION, "rules": VERSION, "iterations": self.rules.worker_iterations}

    def _refresh(self, key: str) -> None:
        counts = Counter(self.cells.get(key, ())) + Counter(self.base.get(key, ()))
        total = sum(counts.values())
        if total >= self.min_count:
            top, n = counts.most_common(1)[0]
            if n >= self.min_share * total:
                action, amount, bet_frac = json.loads(top)
                self.sure[key] = {"action": action, "amount": amount, "betFrac": bet_frac}
                return
        self.sure.pop(key, None)

    def choose(self, state: State, player: int) -> str:
        actions = state.legal_actions()
        if len(actions) == 1:
            return actions[0]
        key = spot_key(state, player)
        answer = self.sure.get(key)
        if answer is not None:
            self.table_hits += 1
            return resolve(state, answer)
        self.asked += 1
        answer = self.rules.headline(state, player)
        if self.learn:
            self.cells.setdefault(key, Counter())[_answer(answer)] += 1
            self._refresh(key)
        return resolve(state, answer)

    def hit_rate(self) -> float:
        return self.table_hits / max(self.table_hits + self.asked, 1)

    # -- files ------------------------------------------------------------------------------------------------
    def save(self, path: Path) -> None:
        """Write this table's own answers (``.json.gz``), atomically."""
        data = {**self.signature(), "cells": {k: dict(v) for k, v in self.cells.items()}}
        tmp = path.with_name(path.name + ".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            json.dump(data, f, separators=(",", ":"))
        os.replace(tmp, path)

    def _read(self, path: Path) -> dict[str, Counter] | None:
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError, EOFError):
            return None
        if not isinstance(data, dict) or any(data.get(k) != v for k, v in self.signature().items()):
            return None  # another key, rules version or number of equity draws: start that part afresh
        cells = data.get("cells")
        if not isinstance(cells, dict):
            return None
        out = {}
        for key, counts in cells.items():
            if isinstance(key, str) and isinstance(counts, dict):
                out[key] = Counter({str(a): int(n) for a, n in counts.items() if isinstance(n, int) and n > 0})
        return out

    def load(self, own: Path, others: list[Path] = ()) -> None:
        """Start from ``own`` (this seat's earlier answers) and read ``others`` (other seats' tables) as a base."""
        self.cells = (self._read(own) or {}) if own.exists() else {}
        self.base = {}
        for path in others:
            for key, counts in (self._read(path) or {}).items():
                self.base.setdefault(key, Counter()).update(counts)
        self.sure = {}
        for key in set(self.cells) | set(self.base):
            self._refresh(key)


def table_path(workdir: Path, seat: int) -> Path:
    return workdir / f"rules-table-{seat}.json.gz"


def other_tables(workdir: Path, seat: int) -> list[Path]:
    return sorted(p for p in workdir.glob("rules-table-*.json.gz") if p != table_path(workdir, seat))


def agreement(table: RulesTable, rules: RulesBot, spots: list[tuple[State, int]]) -> dict:
    """On ``spots`` (not used to fill the table): per street, how many the table answers itself (``cover``) and, of
    those, how many get the same engine action as the real bot (``agree``)."""
    out = {side: {"spots": 0, "cover": 0, "agree": 0} for side in ("pre", "post")}
    for state, player in spots:
        if len(state.legal_actions()) == 1:
            continue
        row = out["pre" if state.street == 0 else "post"]
        row["spots"] += 1
        answer = table.sure.get(spot_key(state, player))
        if answer is None:
            continue
        row["cover"] += 1
        row["agree"] += resolve(state, answer) == resolve(state, rules.headline(state, player))
    return out


def held_out_spots(cfg, seat: int, traversals: int, seed: int, rules: RulesBot) -> list[tuple[State, int]]:
    """The spots the rules bot faces in ``traversals`` training traversals against it (another seed than training)."""
    from .exploit import Exploiter

    spots: list[tuple[State, int]] = []

    def record(state: State, player: int) -> str:
        spots.append((state, player))
        return rules.choose(state, player)

    Exploiter(cfg, record, record, seat, 1.0, seed=seed).train(traversals)
    return spots


def build(workdir: Path, seat: int, minutes: float, cfg, rules: RulesBot, min_count: int, min_share: float) -> RulesTable:
    """Fill ``rules-table-<seat>.json.gz`` for ``minutes`` with training traversals against the rules bot alone
    (the seat's learner is thrown away), saving every minute. Several seats can build side by side."""
    from .exploit import Exploiter

    table = RulesTable(rules, min_count, min_share)
    path = table_path(workdir, seat)
    table.load(path)
    me = Exploiter(cfg, table.choose, table.choose, seat, 1.0, seed=1000 + seat + int(time.time()))
    start = saved = time.time()
    while time.time() - start < minutes * 60:
        me.train(5)
        if time.time() - saved >= 60:
            table.save(path)
            saved = time.time()
            print(f"seat {seat}: {(saved - start) / 60:.0f} min, {len(table.cells):,} keys, "
                  f"{len(table.sure):,} sure, table answers {table.hit_rate():.0%}", flush=True)
    table.save(path)
    return table


class _Iterations:
    """What ``RulesTable`` needs of a rules bot to read and write files, without starting node."""

    def __init__(self, iterations: int) -> None:
        self.worker_iterations = iterations


def main(argv: list[str] | None = None) -> None:
    """``check``: a workdir's tables against the real rules bot on spots they were not filled from.
    ``build``: fill one seat's table ahead of training (``--minutes``). ``merge``: add up a workdir's tables into
    ``--out`` (a pre-filled table to copy into another workdir as ``rules-table-prewarm.json.gz``)."""
    import argparse
    from dataclasses import replace

    from .game import DEFAULT_CONFIG

    parser = argparse.ArgumentParser(description="Rules + EV lookup table: check it against the real bot, or build it")
    parser.add_argument("what", choices=("check", "build", "merge"))
    parser.add_argument("--out", type=Path, help="merge: the one file to write (e.g. rules-table-prewarm.json.gz)")
    parser.add_argument("--workdir", type=Path, required=True, help="the exploit workdir (rules-table-*.json.gz)")
    parser.add_argument("--players", type=int, default=6)
    parser.add_argument("--traversals", type=int, default=60, help="check: training traversals to take test spots from")
    parser.add_argument("--minutes", type=float, default=30.0, help="build: how long")
    parser.add_argument("--seat", type=int, default=0, help="build: whose table file to fill")
    parser.add_argument("--rules-iterations", type=int, default=300, help="as the trainer's --rules-iterations")
    parser.add_argument("--min", type=int, default=MIN_COUNT, dest="min_count")
    parser.add_argument("--share", type=float, default=MIN_SHARE)
    parser.add_argument("--seed", type=int, default=99)
    args = parser.parse_args(argv)
    cfg = replace(DEFAULT_CONFIG, players=args.players)
    if args.what == "merge":
        if args.out is None:
            raise SystemExit("merge needs --out")
        files = sorted(p for p in args.workdir.glob("rules-table-*.json.gz") if p.resolve() != args.out.resolve())
        table = RulesTable(_Iterations(args.rules_iterations), args.min_count, args.share)
        table.load(args.workdir / "none", files)
        table.cells, table.base = table.base, {}
        table.save(args.out)
        print(f"{len(files)} files -> {args.out}: {len(table.cells):,} keys, {len(table.sure):,} the table answers")
        return
    rules = RulesBot(args.rules_iterations)
    try:
        if args.what == "build":
            args.workdir.mkdir(parents=True, exist_ok=True)
            build(args.workdir, args.seat, args.minutes, cfg, rules, args.min_count, args.share)
            return
        files = sorted(args.workdir.glob("rules-table-*.json.gz"))
        if not files:
            raise SystemExit(f"no rules-table-*.json.gz in {args.workdir}")
        table = RulesTable(rules, args.min_count, args.share)
        table.load(args.workdir / "none", files)
        spots = held_out_spots(cfg, args.seed % args.players, args.traversals, args.seed, rules)
        result = agreement(table, rules, spots)
    finally:
        rules.close()
    print(f"{len(files)} table files, {len(table.base):,} keys, {len(table.sure):,} the table answers itself")
    for side, row in result.items():
        if row["spots"]:
            print(f"{side:4}: {row['spots']:,} test spots, table answers {row['cover'] / row['spots']:.0%}, "
                  f"same action as the real bot {row['agree'] / max(row['cover'], 1):.1%}")


if __name__ == "__main__":
    main()
