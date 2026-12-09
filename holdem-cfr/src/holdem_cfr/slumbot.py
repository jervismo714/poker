"""Client for the public Slumbot benchmark API (https://www.slumbot.com).

Slumbot plays heads-up no-limit Hold'em with 50/100 blinds and 20,000 stacks.
Action strings use ``k`` check, ``c`` call, ``f`` fold, ``b<N>`` bet/raise to a
total of N chips on the current street, and ``/`` between streets. The client
position is 0 for the big blind and 1 for the small blind (button).

The protocol follows Slumbot's official sample_api.py. This module has not been run
against the live service (the build sandbox could not reach slumbot.com); parsing is
unit-tested against hand-written action strings only. Run ``python -m holdem_cfr.slumbot strategy.pkl --hands 20``
first and check the output before running long matches. Please be considerate:
the service is free and shared.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
import time
from dataclasses import dataclass
from pathlib import Path

from .agent import StrategyAgent, off_tree_action, real_raise_target, translate_raise
from .games.cards import parse_card
from .games.nlhe import CALL, DEFAULT_CONFIG, FOLD, Deal, NLHEConfig, NLHEState
from .train_nlhe import load_strategy

API = "https://slumbot.com/slumbot/api"
_TOKEN = re.compile(r"[kcf]|b\d+|/")


@dataclass
class Replay:
    """The hand so far, as seen by an abstract state plus real chip counts."""

    state: NLHEState
    real_bets: tuple[int, int]
    street_base: int
    min_raise: int
    over: bool
    off_tree: bool = False  # the abstract state no longer matches the real hand


def replay(action: str, seat: int, hole: tuple[int, int], board: tuple[int, ...],
           cfg: NLHEConfig = DEFAULT_CONFIG, salt: str | None = None) -> Replay:
    """Rebuild abstract and real state from a Slumbot action string.

    ``seat`` is our seat in this module's convention (0 = small blind). With a
    ``salt`` (one per hand), off-tree raises are mapped randomly by pseudo-harmonic
    probability; the draw depends only on the salt and the action prefix, so
    replaying the same hand always gives the same abstract line.
    """
    padded = tuple(board) + tuple(range(52 - (5 - len(board)), 52))  # unused filler cards
    opponent_hole = (padded[-1], padded[-2])
    holes = (hole, opponent_hole) if seat == 0 else (opponent_hole, hole)
    state = NLHEState(Deal(holes, padded[:5], abstraction=cfg.card_abstraction), cfg)
    real = [cfg.small_blind, cfg.big_blind]
    base = 0
    min_raise = cfg.big_blind
    street, actor = 0, 0
    off_tree = False
    tokens = _TOKEN.findall(action)
    if "".join(tokens) != action:
        raise ValueError(f"unparseable action string: {action!r}")
    consumed = ""
    for tok in tokens:
        consumed += tok
        if tok == "/":
            base = real[0]  # both players are matched when a street ends
            min_raise = cfg.big_blind
            street, actor = street + 1, 1
            continue
        off_tree = off_tree or state.is_terminal() or (state.street, state.player()) != (street, actor)
        top, to_call = max(real), max(real) - real[actor]
        if tok == "f":
            if not off_tree:
                state = state.apply(FOLD if state.bets[0] != state.bets[1] else CALL)
        elif tok in "kc":
            real[actor] = top
            if not off_tree:
                state = state.apply(CALL)
        else:
            target = base + int(tok[1:])
            off_tree = off_tree or not state.raise_targets()  # raise beyond the abstract cap
            if not off_tree:
                u = random.Random(f"{salt}|{consumed}").random() if salt else None
                label = translate_raise(state, target, sum(real), top, to_call, u)
                if label is None:  # a jam the abstract tree does not offer here
                    off_tree = True
                else:
                    state = state.apply(label)
            min_raise = max(target - top, cfg.big_blind)
            real[actor] = target
        actor = 1 - actor
    # A near-all-in maps to all-in, so the abstract hand can end while chips remain behind.
    over = state.is_terminal() and not off_tree and (
        state.folded >= 0 or max(real) >= cfg.stack or (street == 3 and not action.endswith("/")))
    if not over:
        off_tree = off_tree or state.is_terminal() or (state.street, state.player()) != (street, actor)
    return Replay(state, (real[0], real[1]), base, min_raise, over, off_tree)


def to_slumbot(label: str, rp: Replay, seat: int, cfg: NLHEConfig = DEFAULT_CONFIG) -> str:
    """Convert an abstract action into Slumbot's action syntax."""
    real_to_call = max(rp.real_bets) - rp.real_bets[seat]
    if label == FOLD:
        return "f" if real_to_call > 0 else "k"
    if label == CALL:
        return "c" if real_to_call > 0 else "k"
    if max(rp.real_bets) >= cfg.stack:  # opponent is already all-in: cannot raise
        return "c"
    target = real_raise_target(rp.state, label, rp.real_bets, seat, rp.min_raise)
    return f"b{target - rp.street_base}"


def choose(agent: StrategyAgent, rp: Replay, seat: int, hole: tuple[int, int],
           board: tuple[int, ...]) -> str:
    """Strategy action, or a pot-odds call/fold (counted as a fallback) off the tree."""
    if rp.off_tree:
        agent.decisions += 1
        agent.fallbacks += 1
        return off_tree_action(hole, board, rp.real_bets, seat)
    return agent.choose(rp.state, seat)


def parse_cards(texts: list[str]) -> tuple[int, ...]:
    return tuple(parse_card(t) for t in texts)


def summarise(winnings: list[int], big_blind: int, bot: str, now: float | None = None) -> dict:
    """bb/100 and its standard error over per-hand chip results, in the format the dashboard publishes."""
    n = len(winnings)
    if n == 0:
        raise ValueError("no hands played")
    per_hand = [w / big_blind for w in winnings]
    mean = sum(per_hand) / n
    var = sum((x - mean) ** 2 for x in per_hand) / max(n - 1, 1)
    return {"at": now if now is not None else time.time(), "bb100": mean * 100,
            "se": math.sqrt(var / n) * 100, "hands": n, "bot": bot}


def run(strategy_path: Path, hands: int, seed: int, json_out: Path | None = None,
        bot: str = "heads-up bot", harmonic: bool = True, min_prob: float = 0.15) -> None:
    import requests  # imported lazily so the rest of the package needs no network stack

    agent = StrategyAgent(load_strategy(strategy_path), seed=seed, min_prob=min_prob)
    session = requests.Session()
    token = None
    total = 0
    results: list[int] = []

    def post(endpoint: str, body: dict) -> dict:
        if token:
            body = {**body, "token": token}
        resp = session.post(f"{API}/{endpoint}", json=body, timeout=30)
        resp.raise_for_status()
        return resp.json()

    for n in range(1, hands + 1):
        r = post("new_hand", {})
        hand_salt = f"{seed}:{n}" if harmonic else None
        token = r.get("token", token)
        while "winnings" not in r:
            seat = 1 - r["client_pos"]  # slumbot pos 1 = small blind = our seat 0
            hole = parse_cards(r["hole_cards"])
            board = parse_cards(r.get("board", []))
            rp = replay(r["action"], seat, hole, board, salt=hand_salt)
            label = choose(agent, rp, seat, hole, board)
            r = post("act", {"incr": to_slumbot(label, rp, seat)})
            token = r.get("token", token)
        total += r["winnings"]
        results.append(r["winnings"])
        print(f"hand {n}: {r['winnings']:+d}   total {total:+d} chips "
              f"({total / n / DEFAULT_CONFIG.big_blind * 100:+.1f} bb/100)")
    print(f"fallback rate: {agent.fallback_rate:.0%}")
    if json_out is not None:
        json_out.write_text(json.dumps(summarise(results, DEFAULT_CONFIG.big_blind, bot)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("strategy", type=Path)
    parser.add_argument("--hands", type=int, default=20)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--json", type=Path, default=None, help="write the result for `cotrain.py slumbot`")
    parser.add_argument("--bot", default="heads-up bot", help="name shown next to the result on the dashboard")
    parser.add_argument("--nearest", action="store_true",
                        help="map off-tree raises to the nearest size (old behaviour)")
    parser.add_argument("--min-prob", type=float, default=0.15,
                        help="drop actions the strategy plays less often than this")
    args = parser.parse_args()
    run(args.strategy, args.hands, args.seed, args.json, args.bot,
        harmonic=not args.nearest, min_prob=args.min_prob)


if __name__ == "__main__":
    main()
