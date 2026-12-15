"""The trained bot's preflop chart, for the after-play session review (poker-advisor/tools/session-review).

The review shows, next to each hand at a 4 to 7 player table, what the bot at a bigger table would do before the
flop in the same spot: first in (everyone before folded), or facing one raise with everyone in between folded. It
reads only the JSON this writes; nothing here runs while anyone plays.

    python -m multiway_cfr.review_chart --champion ~/exploit9/champion.pkl --strategy ~/exploit6/strategy.pkl \\
        --out ~/bot-chart-6max.json

``--history`` names the run's history file, so the chart is labelled with its newest version (6人-R1-v4) without
typing it, and ``--upload`` puts the chart on the shared release (as ``bot-chart-6max.json``) so a review run
somewhere else can fetch it. Only the chart goes up; no hand of the player's is in it.

``--strategy`` is the ``strategy.pkl`` an exploit run writes at each score (its learned rows). Where it has no row,
the bot plays its base (the 3-player champion on three-handed spots, the BlackRain TAG elsewhere), so the chart says
which hands come from training (``learned``) and which from the base (``base``, sampled).
"""

from __future__ import annotations

import argparse
import json
import random
import time
from dataclasses import replace
from pathlib import Path

from . import coarse
from . import abstraction, exploit, runs, safe_pickle
from .agent import lookup
from .blackrain import BlackRainTag
from .cards import RANKS
from .game import ALL_IN, CALL, FOLD, Config, Deal, State
from .hybrid import Hybrid, load

SIZES = ("s", "l")  # the first raise before the flop: the 3bb open, or the big open
SAMPLES = 60


def order(players: int) -> list[int]:
    """Seats in preflop acting order: early seats, button, small blind, big blind."""
    return [*range(3, players), 0, 1, 2]


def spots(players: int):
    """``(key, history, seat)`` for each spot the chart covers."""
    seats = order(players)
    for i, seat in enumerate(seats[:-1]):
        yield f"first|{seat}", "f" * i, seat
    for i, opener in enumerate(seats[:-1]):
        for size in SIZES:
            for j in range(i + 1, len(seats)):
                yield f"open|{opener}|{size}|{seats[j]}", "f" * i + size + "f" * (j - i - 1), seats[j]


def hands() -> dict[str, tuple[int, int]]:
    """Every starting hand class (AA, AKs, AKo, ...) with one pair of cards for it."""
    out = {}
    for hi in range(12, -1, -1):
        for lo in range(hi, -1, -1):
            if hi == lo:
                out[RANKS[hi] * 2] = (hi * 4, hi * 4 + 1)
            else:
                out[RANKS[hi] + RANKS[lo] + "s"] = (hi * 4, lo * 4)
                out[RANKS[hi] + RANKS[lo] + "o"] = (hi * 4, lo * 4 + 1)
    return out


def spot_state(cfg: Config, history: str, seat: int, hole: tuple[int, int]) -> State:
    rest = [c for c in range(52) if c not in hole]
    random.Random(1).shuffle(rest)
    cards = iter(rest)
    holes = tuple(hole if p == seat else (next(cards), next(cards)) for p in range(cfg.players))
    state = State(Deal(holes, tuple(next(cards) for _ in range(5))), cfg)
    for action in history:
        state = state.apply(action)
    if state.to_move != seat or state.street != 0:
        raise ValueError(f"history {history!r} does not reach seat {seat}")
    return state


def action_names(state: State) -> list[str]:
    bb = state.cfg.big_blind
    targets = dict(state.raise_targets())
    names = []
    for action in state.legal_actions():
        if action == FOLD:
            names.append("fold")
        elif action == CALL:
            names.append("check" if state.bets[state.to_move] == state.top else f"call {state.top / bb:g}bb")
        elif action == ALL_IN:
            names.append("all-in")
        else:
            names.append(f"raise to {targets[action] / bb:g}bb")
    return names


def chart(learned: dict, champion: dict, cfg3: Config, cfg: Config) -> dict:
    base = Hybrid(champion, cfg3, BlackRainTag(seed=13).choose, seed=5).choose
    out = {}
    for key, history, seat in spots(cfg.players):
        spot = {"actions": None, "names": None, "hands": {}}
        for label, hole in hands().items():
            state = spot_state(cfg, history, seat, hole)
            actions = state.legal_actions()
            if spot["actions"] is None:
                spot["actions"], spot["names"] = actions, action_names(state)
            row = coarse.row_for(learned, state, seat, len(actions))
            if row is not None:
                total = sum(row) or 1.0
                spot["hands"][label] = {"p": [round(x / total, 3) for x in row], "src": "learned"}
                continue
            counts = [0] * len(actions)
            for _ in range(SAMPLES):
                counts[actions.index(base(state, seat))] += 1
            spot["hands"][label] = {"p": [round(c / SAMPLES, 3) for c in counts], "src": "base"}
        out[key] = spot
    return out


def newest_label(history: Path) -> str:
    """The newest version's name in a run's history file, or "" when it has none."""
    entries = json.loads(history.read_text())
    return runs.assign(entries, history.name)[-1]["label"] if entries else ""


def upload(path: Path, name: str) -> None:
    """Put ``path`` on the shared release as ``name``, replacing an older copy."""
    import os
    from .cotrain.__main__ import DEFAULT_REPO, TAG
    from .cotrain.github import Release, find_token
    release = Release(os.environ.get("COTRAIN_REPO", DEFAULT_REPO), TAG, find_token())
    if (old := release.assets().get(name)) is not None:
        release.delete(old)
    release.upload(path, name)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--champion", type=Path, required=True, help="the 3-player champion the run started from")
    parser.add_argument("--strategy", type=Path, required=True, help="strategy.pkl in the run's workdir")
    parser.add_argument("--label", default="", help="the version's name to show in the review, e.g. 6人-R1-v3")
    parser.add_argument("--history", type=Path, default=None, help="the run's history file, to label the chart")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--upload", action="store_true", help="also put the chart on the shared release")
    args = parser.parse_args()
    if not args.label and args.history is not None:
        args.label = newest_label(args.history)
    champion, cfg3 = load(args.champion)
    state = safe_pickle.loads(args.strategy.read_bytes())
    if state.get("abstraction") != abstraction.signature():
        raise SystemExit(f"{args.strategy} was trained under another card abstraction")
    cfg = replace(cfg3, **{k: v for k, v in state["cfg"].items() if k in ("players", "open_bb")})
    exploit.BASE = "tag"
    data = {"v": 1, "players": cfg.players, "label": args.label, "made": time.strftime("%Y-%m-%d %H:%M"),
            "big_blind": cfg.big_blind, "order": order(cfg.players),
            "spots": chart(state["strategy"], champion, cfg3, cfg)}
    tmp = args.out.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")))
    tmp.replace(args.out)
    learned = sum(h["src"] == "learned" for s in data["spots"].values() for h in s["hands"].values())
    total = sum(len(s["hands"]) for s in data["spots"].values())
    print(f"{args.out}: {data['label'] or 'unlabelled'}, {len(data['spots'])} spots, {learned:,} of {total:,} hands from training")
    if args.upload:
        upload(args.out, "bot-chart-6max.json")
        print("uploaded as bot-chart-6max.json")


if __name__ == "__main__":
    main()
