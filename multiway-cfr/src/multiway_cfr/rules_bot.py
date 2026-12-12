"""The advisor's rules + EV model (``poker-advisor/src/core.js``) as a bot for the match runner.

Each decision turns the engine state into the advisor's inputs, takes the headline the web page would show
(preflop chart with the EV override, postflop equity rules), and resolves its action and size to the nearest
action the abstract game offers. The bot is stateless: a decision depends only on the state in front of it, and
the Monte Carlo draws are seeded from the spot, so equal spots give equal answers (and can be cached).

The JavaScript runs in one long-lived ``node`` worker (``poker-advisor/tools/rules-worker.js``).
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import time
import zlib
from pathlib import Path

from .game import ALL_IN, CALL, FOLD, State

WORKER = Path(os.environ.get("RULES_WORKER", Path(__file__).resolve().parents[3] / "poker-advisor" / "tools" / "rules-worker.js"))
VERSION = 2  # 2: the blinds defend steals and an opener continues against a re-raise at 3 players or fewer (core.js SHORT_*)
DEFAULT_ITERATIONS = 1500  # Monte Carlo draws per equity estimate; the web page itself uses 6,000 to 10,000
CACHE_SIZE = 200_000


class RulesWorker:
    """A ``node`` process answering one JSON request per line."""

    def __init__(self, iterations: int = DEFAULT_ITERATIONS) -> None:
        env = {**os.environ, "RULES_ITERATIONS": str(iterations)}
        self.proc = subprocess.Popen(["node", str(WORKER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     text=True, bufsize=1, env=env)
        self.next_id = 0

    def ask(self, kind: str, inp: dict, seed: int) -> dict:
        self.next_id += 1
        self.proc.stdin.write(json.dumps({"id": self.next_id, "kind": kind, "inp": inp, "seed": seed}) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("the rules worker stopped (is node installed?)")
        answer = json.loads(line)
        if "error" in answer:
            raise RuntimeError(f"rules worker: {answer['error']}")
        return answer

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.stdin.close()
            self.proc.wait(timeout=5)


# -- engine state -> advisor input ----------------------------------------------------------------------------
def advisor_spot(state: State, player: int) -> tuple[str, dict]:
    """``("pre" | "post", input)`` describing what ``player`` faces, in chips (the advisor reads ``bb`` as the blind)."""
    cfg = state.cfg
    hole = list(state.deal.hole[player])
    stack = cfg.stack - state.invested[player] + state.bets[player]  # at the start of this street
    opponents = len(state.active()) - 1
    if state.street > 0:
        board = list(state.deal.board[: (0, 3, 4, 5)[state.street]])
        remaining = cfg.stack - state.invested[player]
        preflop = state.history.split("/")[0]
        return "post", {"hole": hole, "board": board, "opponents": opponents, "pot": state.pot,
                        "toCall": min(state.top - state.bets[player], remaining), "stack": remaining,
                        "preflopRaised": any(a not in (FOLD, CALL) for a in preflop), "profile": "normal"}
    history = state.history
    raised = state.raises
    first = next((i for i, a in enumerate(history) if a not in (FOLD, CALL)), None)
    calls = lambda part: sum(a == CALL for a in part)  # noqa: E731
    # engine seats are 0 = button, 1 = small blind, 2 = big blind, 3.. = early; the advisor counts from the first to act
    inp = {"hole": hole, "players": cfg.players, "posIndex": (player - 3) % cfg.players, "bb": cfg.big_blind, "stack": stack,
           "facing": "none" if raised == 0 and not calls(history) else "limp" if raised == 0
           else "raise" if raised == 1 else "threebet",
           "limpers": calls(history if first is None else history[:first]),
           "callers": 0 if first is None else calls(history[first + 1:]),
           "raiseTo": state.top, "posted": state.bets[player], "profile": "normal"}
    return "pre", inp


def spot_seed(state: State, player: int) -> int:
    return zlib.crc32(f"{player}|{state.deal.hole[player]}|{state.deal.board[: (0, 3, 4, 5)[state.street]]}|{state.history}".encode())


# -- advisor headline -> engine action ----------------------------------------------------------------------
def _nearest_raise(state: State, wanted_to: float) -> str | None:
    """The abstract raise whose size is closest, by ratio, to a raise to ``wanted_to`` chips (street total)."""
    targets = [(label, to) for label, to in state.raise_targets() if label != ALL_IN]
    if not targets:
        return None
    return min(targets, key=lambda t: abs(math.log(max(t[1], 1) / max(wanted_to, 1))))[0]


def resolve(state: State, answer: dict) -> str:
    legal = state.legal_actions()
    action = answer["action"]
    raises = [a for a in legal if a not in (FOLD, CALL)]
    if action == "FOLD":
        return FOLD if FOLD in legal else CALL
    if action in ("CHECK", "CALL"):
        return CALL
    if action == "ALL-IN":
        return ALL_IN if ALL_IN in legal else (raises[-1] if raises else CALL)
    if not raises:
        return CALL
    if answer.get("amount") is not None and state.street == 0:
        wanted = answer["amount"]
    elif action == "BET":
        wanted = state.top + (answer.get("betFrac") or 0.5) * state.pot
    else:  # postflop RAISE: about three times their bet
        wanted = 3 * state.top
    pick = _nearest_raise(state, wanted)
    return pick if pick is not None else (ALL_IN if ALL_IN in legal else CALL)


class RulesBot:
    """Policy ``(state, player) -> action``. Keeps counters for decisions, cache hits and worker time."""

    def __init__(self, iterations: int = DEFAULT_ITERATIONS, cache: bool = True) -> None:
        self.worker_iterations = iterations
        self.worker = RulesWorker(iterations)
        self.cache: dict[tuple, dict] | None = {} if cache else None
        self.decisions = self.hits = 0
        self.worker_ms = 0.0  # time inside the advisor, cache misses only
        self.python_ms = 0.0  # wall time of misses including the round trip

    def headline(self, state: State, player: int) -> dict:
        """The advisor's answer for this spot (action, amount, headline, override)."""
        kind, inp = advisor_spot(state, player)
        key = (kind, json.dumps(inp, sort_keys=True), spot_seed(state, player))
        self.decisions += 1
        if self.cache is not None and key in self.cache:
            self.hits += 1
            return self.cache[key]
        t0 = time.perf_counter()
        answer = self.worker.ask(kind, inp, key[2])
        self.python_ms += (time.perf_counter() - t0) * 1000
        self.worker_ms += answer["ms"]
        if self.cache is not None:
            if len(self.cache) >= CACHE_SIZE:
                self.cache.clear()
            self.cache[key] = answer
        return answer

    def choose(self, state: State, player: int) -> str:
        actions = state.legal_actions()
        if len(actions) == 1:
            return actions[0]
        return resolve(state, self.headline(state, player))

    @property
    def misses(self) -> int:
        return self.decisions - self.hits

    def ms_per_decision(self) -> float:
        """Mean advisor time of a decision that was actually computed (cache hits excluded)."""
        return self.worker_ms / max(self.misses, 1)

    def close(self) -> None:
        self.worker.close()
