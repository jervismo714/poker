"""Heads-up no-limit Hold'em with action and card abstraction.

Seat 0 is the small blind / button (acts first preflop, last postflop); seat 1
is the big blind. Chips are integers, stacks reset every hand (default 200bb,
50/100 blinds, matching Slumbot).

Action abstraction
------------------
``f`` fold, ``c`` check/call, ``a`` all-in, plus raises named by a one-letter
label whose size is a fraction of the pot after calling:
``raise_to = highest_bet + fraction * (pot + amount_to_call)``.

Chance is sampled up front: the whole deal (hole cards and board) lives in a
``Deal`` and is revealed street by street, so the state has no chance nodes.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from .abstraction import postflop_bucket, postflop_bucket_v2, preflop_bucket
from .cards import evaluate

FOLD, CALL, ALL_IN = "f", "c", "a"


@dataclass(frozen=True)
class NLHEConfig:
    stack: int = 20_000
    small_blind: int = 50
    big_blind: int = 100
    preflop_sizes: tuple[tuple[str, float], ...] = (("s", 0.5), ("l", 1.5))
    postflop_sizes: tuple[tuple[str, float], ...] = (("h", 0.5), ("p", 1.0))
    max_raises: tuple[int, int] = (3, 2)  # per street: (preflop, postflop)
    shove_threshold: float = 0.6  # drop sized raises above this share of the stack
    allin_spr: float = 2.0  # all-in offered if chips behind <= this many pots, or no sized raise fits
    card_abstraction: int = 2  # 1 = strength percentile buckets, 2 = EHS + texture


DEFAULT_CONFIG = NLHEConfig()


@dataclass
class Deal:
    hole: tuple[tuple[int, int], tuple[int, int]]
    board: tuple[int, ...]
    _buckets: dict = field(default_factory=dict)
    abstraction: int = 2

    @classmethod
    def random(cls, rng: random.Random, abstraction: int = 2) -> Deal:
        cards = rng.sample(range(52), 9)
        return cls(((cards[0], cards[1]), (cards[2], cards[3])), tuple(cards[4:]),
                   abstraction=abstraction)

    def bucket(self, player: int, street: int) -> int:
        key = (player, street)
        if key not in self._buckets:
            if street == 0:
                self._buckets[key] = preflop_bucket(self.hole[player])
            else:
                board = self.board[: 2 + street]
                fn = postflop_bucket_v2 if self.abstraction == 2 else postflop_bucket
                self._buckets[key] = fn(self.hole[player], board)
        return self._buckets[key]


class NLHEState:
    __slots__ = ("deal", "cfg", "street", "bets", "to_move", "acts", "raises",
                 "last_raise", "folded", "showdown", "history")

    def __init__(self, deal: Deal, cfg: NLHEConfig = DEFAULT_CONFIG) -> None:
        self.deal, self.cfg = deal, cfg
        self.street = 0
        self.bets = (cfg.small_blind, cfg.big_blind)
        self.to_move = 0
        self.acts = 0
        self.raises = 0
        self.last_raise = cfg.big_blind
        self.folded = -1
        self.showdown = False
        self.history = ""

    def _copy(self) -> NLHEState:
        new = NLHEState.__new__(NLHEState)
        for name in self.__slots__:
            setattr(new, name, getattr(self, name))
        return new

    # -- protocol used by the solvers ------------------------------------
    def is_terminal(self) -> bool:
        return self.folded >= 0 or self.showdown

    def is_chance(self) -> bool:
        return False

    def player(self) -> int:
        return self.to_move

    @property
    def pot(self) -> int:
        return self.bets[0] + self.bets[1]

    def raise_targets(self) -> list[tuple[str, int]]:
        """Abstract raises available now as (label, total bet after raising)."""
        cfg = self.cfg
        top = max(self.bets)
        limit = cfg.max_raises[0 if self.street == 0 else 1]
        if top >= cfg.stack or self.raises >= limit:
            return []
        to_call = top - self.bets[self.to_move]
        sizes = cfg.preflop_sizes if self.street == 0 else cfg.postflop_sizes
        floor = top + max(self.last_raise, cfg.big_blind)
        targets, seen = [], set()
        for label, frac in sizes:
            target = max(int(round(top + frac * (self.pot + to_call))), floor)
            if target > cfg.shove_threshold * cfg.stack or target in seen:
                continue
            seen.add(target)
            targets.append((label, target))
        behind = cfg.stack - top
        if not targets or behind <= cfg.allin_spr * (self.pot + to_call):
            targets.append((ALL_IN, cfg.stack))
        return targets

    def legal_actions(self) -> list[str]:
        actions = [CALL]
        if self.bets[0] != self.bets[1]:
            actions.insert(0, FOLD)
        actions.extend(label for label, _ in self.raise_targets())
        return actions

    def apply(self, action: str) -> NLHEState:
        new = self._copy()
        me = self.to_move
        new.history = self.history + action
        new.acts = self.acts + 1
        bets = list(self.bets)
        if action == FOLD:
            new.folded = me
            return new
        if action == CALL:
            bets[me] = max(bets)
            new.bets = (bets[0], bets[1])
            if bets[0] == bets[1] and new.acts >= 2:
                new._end_street()
            else:
                new.to_move = 1 - me
            return new
        target = dict(self.raise_targets())[action]
        new.last_raise = target - max(bets)
        bets[me] = target
        new.bets = (bets[0], bets[1])
        new.raises = self.raises + 1
        new.to_move = 1 - me
        return new

    def _end_street(self) -> None:
        all_in = max(self.bets) >= self.cfg.stack
        if self.street == 3 or all_in:
            self.showdown = True
            return
        self.street += 1
        self.to_move = 1
        self.acts = 0
        self.raises = 0
        self.last_raise = self.cfg.big_blind
        self.history += "/"

    # -- payoffs / observations -------------------------------------------
    def utility(self, player: int) -> float:
        opp = 1 - player
        if self.folded >= 0:
            return float(self.bets[opp]) if self.folded == opp else -float(self.bets[player])
        scores = [evaluate(self.deal.hole[p] + self.deal.board) for p in (0, 1)]
        if scores[player] == scores[opp]:
            return 0.0
        return float(self.bets[opp]) if scores[player] > scores[opp] else -float(self.bets[player])

    def infoset(self, player: int) -> str:
        return f"{self.deal.bucket(player, self.street)}:{self.history}"


def initial_state(rng: random.Random, cfg: NLHEConfig = DEFAULT_CONFIG) -> NLHEState:
    return NLHEState(Deal.random(rng, cfg.card_abstraction), cfg)
