"""Seed MCCFR from PokerBench: solver-labelled 6-handed spots turned into a warm-start prior.

PokerBench (Zhuang et al. 2025, Apache-2.0, huggingface.co/datasets/RZ412/PokerBench) lists decision points of 100 bb
six-handed no-limit hold'em with the solver's action. Each row's betting line is replayed through our own game tree
(real bet sizes are translated onto the tree's sizes), the hero's cards give the bucket, and the label becomes one vote
for that action at that infoset. The output has the same layout as ``poker-advisor/tools/ev-prior.js``, so
``train.py --players 6 --warm-start pokerbench-prior.json.gz`` seeds regrets and strategy sums through ``EVPrior``
unchanged.

Preflop rows cover every seat and up to six players. Postflop rows are heads-up pots only (the data has no
multiway flops), so multiway postflop infosets keep falling back to ``warm_start.equity_policy``.

    python -m multiway_cfr.pokerbench build --preflop preflop_60k_train_set_game_scenario_information.csv \\
        --postflop postflop_500k_train_set_game_scenario_information.csv --out pokerbench-prior.json.gz
    python -m multiway_cfr.pokerbench check --prior pokerbench-prior.json.gz --preflop preflop_1k_test_set_...csv
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import multiprocessing as mp
import random
import re
import sys
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import abstraction
from .cards import parse_card
from .game import ALL_IN, CALL, FOLD, Config, Deal, State
from .translation import harmonic_weight_low

SUPPORTED_PLAYERS = (3, 6)  # three-max keeps the hands where only the button and blinds played
POSITIONS = ("BTN", "SB", "BB", "UTG", "HJ", "CO")  # index = seat in game.py with six players
STREETS = {"Flop": 1, "Turn": 2, "River": 3}
_CARD = re.compile(r"^[2-9TJQKA][cdhs]$")
SHOVE_SHARE = 0.97  # a raise-to this close to the stack is a shove


class Unusable(Exception):
    """The row cannot be mapped onto the tree; the message is the reason it is counted under."""


@dataclass
class Decision:
    group: str  # "<seat>:<history>", the infoset minus its card bucket
    bucket: int
    votes: dict[int, float]  # legal-action index -> weight (sums to 1)
    n_legal: int


class Shadow:
    """The real hand's chips in big blinds, kept beside the tree state so bet sizes translate as shares of the real pot."""

    def __init__(self, stack_bb: float, players: int) -> None:
        self.stack, self.players = stack_bb, players
        self.bets = [0.0] * players
        self.bets[1], self.bets[2] = 0.5, 1.0
        self.invested = list(self.bets)

    @property
    def top(self) -> float:
        return max(self.bets)

    @property
    def pot(self) -> float:
        return sum(self.invested)

    def remaining(self, seat: int) -> float:
        """Largest street total ``seat`` can reach."""
        return self.bets[seat] + self.stack - self.invested[seat]

    def to_call(self, seat: int) -> float:
        return self.top - self.bets[seat]

    def put(self, seat: int, street_total: float) -> None:
        street_total = min(street_total, self.remaining(seat))
        self.invested[seat] += street_total - self.bets[seat]
        self.bets[seat] = street_total

    def call(self, seat: int) -> None:
        self.put(seat, self.top)

    def next_street(self) -> None:
        self.bets = [0.0] * self.players


# -- action parsing -------------------------------------------------------------------------------------------------

def _preflop_action(token: str) -> tuple:
    if token in ("fold", "call", "check", "allin"):
        return {"fold": ("f",), "call": ("c",), "check": ("c",), "allin": ("a",)}[token]
    if token.endswith("bb"):
        return ("r", float(token[:-2]))
    raise Unusable("preflop token")


def _preflop_line(line: str, players: int) -> list[tuple[int, tuple]]:
    tokens = [t for t in line.split("/") if t]
    if len(tokens) % 2:
        raise Unusable("preflop line")
    out = []
    for pos, act in zip(tokens[::2], tokens[1::2]):
        if pos not in POSITIONS:
            raise Unusable("preflop line")
        seat, action = POSITIONS.index(pos), _preflop_action(act)
        if seat < players:
            out.append((seat, action))
        elif action != ("f",):  # a seat that is not at the table folding is the same hand
            raise Unusable("outside the table size")
    return out


def _postflop_action(token: str) -> tuple[str, tuple]:
    side, _, rest = token.partition("_")
    kind, _, amount = rest.partition("_")
    if side not in ("IP", "OOP"):
        raise Unusable("postflop token")
    if kind == "CHECK" or kind == "CALL":
        return side, ("c",)
    if kind == "FOLD":
        return side, ("f",)
    if kind in ("BET", "RAISE") and amount:
        return side, ("r", float(amount))
    raise Unusable("postflop token")


def _cards(text: str) -> tuple[int, ...]:
    if len(text) % 2 or not text:
        raise Unusable("cards")
    return tuple(parse_card(text[i:i + 2]) for i in range(0, len(text), 2))


# -- translation onto the tree --------------------------------------------------------------------------------------

def _soft(points: list[tuple[str, float]], frac: float) -> dict[str, float]:
    """Share of ``frac`` assigned to each bracketing tree size (the expectation of pseudo-harmonic translation)."""
    ordered = sorted(points, key=lambda p: p[1])
    if frac <= ordered[0][1]:
        return {ordered[0][0]: 1.0}
    if frac >= ordered[-1][1]:
        return {ordered[-1][0]: 1.0}
    for (low_label, low), (high_label, high) in zip(ordered, ordered[1:]):
        if low <= frac <= high:
            if high == low:
                return {low_label: 1.0}
            w = harmonic_weight_low(low, high, frac)
            return {low_label: w, high_label: 1.0 - w}
    return {ordered[-1][0]: 1.0}


def _label_weights(state: State, shadow: Shadow, act: tuple, is_label: bool) -> dict[str, float]:
    seat = state.to_move
    legal = state.legal_actions()
    kind = act[0]
    if kind == "a":
        if ALL_IN not in legal:
            raise Unusable("shove outside tree")
        return {ALL_IN: 1.0}
    if kind in ("f", "c"):
        label = FOLD if kind == "f" else CALL
        if label not in legal:
            raise Unusable("illegal fold")
        return {label: 1.0}
    total = act[1]
    if total >= SHOVE_SHARE * shadow.remaining(seat) and ALL_IN in legal:
        return {ALL_IN: 1.0}
    targets = state.raise_targets()
    if not targets:
        if is_label:  # the tree has no raise left here: the nearest action that continues is a call
            return {CALL: 1.0}
        raise Unusable("raise outside tree")
    real_top, real_pot = shadow.top, shadow.pot
    frac = (total - real_top) / (real_pot + shadow.to_call(seat))
    to_call = state.top - state.bets[seat]
    points = [(label, (target - state.top) / (state.pot + to_call)) for label, target in targets]
    return _soft(points, frac)


def _apply(state: State, shadow: Shadow, act: tuple, rng: random.Random | None) -> tuple[State, dict[int, float]]:
    """Apply one real action; returns the new state and the votes over the tree actions it stood for."""
    seat = state.to_move
    if act == ("a",) and rng is not None and ALL_IN not in state.legal_actions():
        act = ("r", shadow.stack)  # a shove the tree lacks is read as its largest raise, like any off-tree bet
    weights = _label_weights(state, shadow, act, rng is None)
    legal = state.legal_actions()
    votes = {legal.index(label): w for label, w in weights.items()}
    label = max(weights, key=weights.get) if rng is None else rng.choices(list(weights), list(weights.values()))[0]
    kind = act[0]
    if kind == "a":
        shadow.put(seat, shadow.stack)
    elif kind == "c":
        shadow.call(seat)
    elif kind == "r":
        shadow.put(seat, act[1])
    new = state.apply(label)
    if new.street != state.street:
        shadow.next_street()
    return new, votes


# -- replaying a row ------------------------------------------------------------------------------------------------

def _start(cfg: Config, hero_seat: int, hole: tuple[int, int], board: tuple[int, ...]) -> tuple[State, Shadow]:
    holes = [(0, 1)] * cfg.players
    holes[hero_seat] = hole
    return State(Deal(tuple(holes), board), cfg), Shadow(cfg.stack / cfg.big_blind, cfg.players)


def _replay_preflop(state: State, shadow: Shadow, line: list[tuple[int, tuple]], rng, stop_at: int | None) -> State:
    """Play the listed actions; seats the line skips fold (check/call when folding is illegal). Stops at ``stop_at``."""
    index = 0
    while not state.done and state.street == 0:
        seat = state.to_move
        if index >= len(line) and seat == stop_at:
            return state
        if index < len(line) and line[index][0] == seat:
            state, _ = _apply(state, shadow, line[index][1], rng)
            index += 1
        elif seat == stop_at:
            raise Unusable("hero skipped")
        else:
            state, _ = _apply(state, shadow, ("f",) if FOLD in state.legal_actions() else ("c",), rng)
    if index < len(line) or stop_at is not None:
        raise Unusable("line did not fit")
    return state


def _label(text: str) -> tuple:
    kind, _, amount = text.lower().partition(" ")
    if kind in ("check", "call"):
        return ("c",)
    if kind == "fold":
        return ("f",)
    if kind in ("bet", "raise") and amount:
        return ("r", float(amount))
    raise Unusable("label")


def preflop_decision(row: dict, cfg: Config, rng: random.Random) -> Decision:
    hero = POSITIONS.index(row["hero_pos"])
    if hero >= cfg.players:
        raise Unusable("outside the table size")
    holding = _cards(row["hero_holding"])
    state, shadow = _start(cfg, hero, (holding[0], holding[1]), ())
    state = _replay_preflop(state, shadow, _preflop_line(row["prev_line"], cfg.players), rng, hero)
    label = row["correct_decision"]
    act = ("f",) if label == "fold" else ("c",) if label == "call" else ("a",) if label == "allin" else _preflop_action(label)
    _, votes = _apply(state, shadow, act, None)
    return Decision(*state.infoset_parts(hero), votes, len(state.legal_actions()))


def postflop_decision(row: dict, cfg: Config, rng: random.Random, max_pot_drift: float) -> Decision:
    hero_side = row["hero_position"]
    holding = _cards(row["holding"])
    board = _cards(row["board_flop"]) + _cards(row["board_turn"]) + _cards(row["board_river"])
    if len(board) != 5:
        raise Unusable("board")
    preflop = _preflop_line(row["preflop_action"], cfg.players)
    state, shadow = _start(cfg, 0, (holding[0], holding[1]), board)  # hero seat is known only after the preflop replay
    state = _replay_preflop(state, shadow, preflop, rng, None)
    if state.street != 1 or len(state.active()) != 2:
        raise Unusable("not heads-up")
    seats = sorted(state.active(), key=lambda s: (s - 1) % cfg.players)  # postflop order: SB first, button last
    side_seat = {"OOP": seats[0], "IP": seats[1]}
    hero = side_seat[hero_side]
    state.deal.hole = tuple((holding[0], holding[1]) if s == hero else (0, 1) for s in range(cfg.players))
    state.deal._buckets.clear()
    for token in row["postflop_action"].split("/"):
        if token == "dealcards" or _CARD.match(token):
            continue
        side, act = _postflop_action(token)
        if state.done or state.to_move != side_seat[side]:
            raise Unusable("postflop order")
        state, _ = _apply(state, shadow, act, rng)
    street = STREETS[row["evaluation_at"]]
    if state.done or state.to_move != hero or state.street != street:
        raise Unusable("postflop position")
    real_pot, tree_pot = max(float(row["pot_size"]), 1.0), max(state.pot / cfg.big_blind, 1.0)
    if max(tree_pot / real_pot, real_pot / tree_pot) > max_pot_drift:
        raise Unusable("pot drifted")
    _, votes = _apply(state, shadow, _label(row["correct_decision"]), None)
    return Decision(*state.infoset_parts(hero), votes, len(state.legal_actions()))


# -- building and checking the prior --------------------------------------------------------------------------------

@dataclass
class Tally:
    nodes: dict[str, dict[int, list[float]]] = field(default_factory=dict)
    rows: int = 0
    kept: int = 0
    dropped: Counter = field(default_factory=Counter)

    def add(self, decision: Decision) -> None:
        counts = self.nodes.setdefault(decision.group, {}).setdefault(decision.bucket, [0.0] * decision.n_legal)
        for index, weight in decision.votes.items():
            counts[index] += weight
        self.kept += 1

    def merge(self, other: Tally) -> None:
        self.rows += other.rows
        self.kept += other.kept
        self.dropped.update(other.dropped)
        for group, buckets in other.nodes.items():
            mine = self.nodes.setdefault(group, {})
            for bucket, counts in buckets.items():
                dest = mine.setdefault(bucket, [0.0] * len(counts))
                for i, c in enumerate(counts):
                    dest[i] += c


def _read(path: Path, limit: int | None) -> list[dict]:
    with open(path, newline="") as handle:
        rows = csv.DictReader(handle)
        return [row for _, row in zip(range(limit), rows)] if limit else list(rows)


def _decide(kind: str, row: dict, cfg: Config, rng: random.Random, max_pot_drift: float) -> Decision:
    return preflop_decision(row, cfg, rng) if kind == "pre" else postflop_decision(row, cfg, rng, max_pot_drift)


def _tally_chunk(args: tuple) -> Tally:
    kind, rows, cfg, seed, max_pot_drift = args
    rng, tally = random.Random(seed), Tally()
    for row in rows:
        tally.rows += 1
        try:
            tally.add(_decide(kind, row, cfg, rng, max_pot_drift))
        except Unusable as why:
            tally.dropped[str(why)] += 1
        except (ValueError, KeyError, IndexError):
            tally.dropped["malformed"] += 1
    return tally


def build(files: list[tuple[str, list[dict]]], cfg: Config, workers: int, max_pot_drift: float, seed: int = 1) -> Tally:
    abstraction.warm_up()
    jobs = []
    for kind, rows in files:
        step = max(len(rows) // (workers * 8), 1)
        jobs += [(kind, rows[i:i + step], cfg, seed + len(jobs) + 1, max_pot_drift) for i in range(0, len(rows), step)]
    if workers > 1:
        with mp.get_context("fork").Pool(workers) as pool:
            parts = pool.map(_tally_chunk, jobs)
    else:
        parts = [_tally_chunk(job) for job in jobs]
    total = Tally()
    for part in parts:
        total.merge(part)
    return total


def write_prior(tally: Tally, cfg: Config, out: Path) -> None:
    doc = {"abstraction": abstraction.signature(), "cfg": asdict(cfg), "source": "pokerbench", "hands": tally.rows,
           "decisions": tally.kept, "nodes": {g: {str(b): c for b, c in buckets.items()} for g, buckets in tally.nodes.items()}}
    out.write_bytes(gzip.compress(json.dumps(doc).encode()))


def agreement(prior_nodes: dict[str, dict[int, list[float]]], files: list[tuple[str, list[dict]]], cfg: Config,
              max_pot_drift: float) -> dict[str, float]:
    """On held-out rows: share the prior has a row for, and share where its top action is the solver's top action."""
    rng = random.Random(7)
    seen = covered = agree = 0
    for kind, rows in files:
        for row in rows:
            try:
                d = _decide(kind, row, cfg, rng, max_pot_drift)
            except (Unusable, ValueError, KeyError, IndexError):
                continue
            seen += 1
            counts = prior_nodes.get(d.group, {}).get(d.bucket)
            if counts is None or len(counts) != d.n_legal:
                continue
            covered += 1
            agree += max(range(len(counts)), key=counts.__getitem__) == max(d.votes, key=d.votes.get)
    return {"mapped": seen, "covered": covered / max(seen, 1), "top_action_agreement": agree / max(covered, 1)}


def _load_nodes(path: Path) -> dict:
    doc = json.loads(gzip.decompress(path.read_bytes()))
    return {g: {int(b): c for b, c in buckets.items()} for g, buckets in doc["nodes"].items()}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("build", "check"):
        p = sub.add_parser(name)
        p.add_argument("--preflop", type=Path, help="PokerBench preflop *_game_scenario_information.csv")
        p.add_argument("--postflop", type=Path, help="PokerBench postflop *_game_scenario_information.csv")
        p.add_argument("--limit", type=int, default=None, help="rows to read from each file")
        p.add_argument("--max-pot-drift", type=float, default=2.0,
                       help="drop postflop rows whose translated pot is more than this factor above or below the real one")
        p.add_argument("--workers", type=int, default=4)
    for p in sub.choices.values():
        p.add_argument("--players", type=int, choices=SUPPORTED_PLAYERS, default=6,
                       help="3 keeps only hands where UTG, HJ and CO all folded (the three-max game); default 6")
    sub.choices["build"].add_argument("--out", type=Path, default=Path("pokerbench-prior.json.gz"))
    sub.choices["check"].add_argument("--prior", type=Path, required=True)
    args = parser.parse_args(argv)
    cfg = Config(players=args.players)
    files = [(kind, _read(path, args.limit)) for kind, path in (("pre", args.preflop), ("post", args.postflop)) if path]
    if not files:
        parser.error("give --preflop and/or --postflop")
    if args.command == "build":
        tally = build(files, cfg, args.workers, args.max_pot_drift)
        write_prior(tally, cfg, args.out)
        infosets = sum(len(b) for b in tally.nodes.values())
        print(f"{tally.kept:,} of {tally.rows:,} rows kept -> {infosets:,} infosets in {len(tally.nodes):,} histories, "
              f"written to {args.out}", file=sys.stderr)
        for reason, n in tally.dropped.most_common():
            print(f"  dropped {n:,}: {reason}", file=sys.stderr)
    else:
        print(json.dumps(agreement(_load_nodes(args.prior), files, cfg, args.max_pot_drift), indent=2))


if __name__ == "__main__":
    main()
