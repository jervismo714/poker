"""Multiway no-limit Hold'em with action and card abstraction.

Seats are positions: 0 = button, 1 = small blind, 2 = big blind, 3.. = early
positions. Preflop action starts at seat ``3 % players`` (the button with three
players); postflop it starts at the small blind. All stacks are equal and reset
every hand, so no side pots arise: chips only differ between players who fold.

Actions: ``f`` fold, ``c`` check/call, ``a`` all-in and one-letter sized raises,
``raise_to = top_bet + fraction * (pot + amount_to_call)``. Raises are capped per
street, large raises collapse into all-in, and all-in is offered whenever the
remaining stack is at most ``allin_spr`` pots.

The whole deal is sampled up front (no chance nodes) and revealed street by street.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from . import abstraction
from .cards import evaluate

FOLD, CALL, ALL_IN = "f", "c", "a"


@dataclass(frozen=True)
class Config:
    players: int = 3
    stack: int = 10_000
    small_blind: int = 50
    big_blind: int = 100
    preflop_sizes: tuple[tuple[str, float], ...] = (("s", 0.5), ("l", 1.5))
    # The first preflop size, when nobody has raised yet, opens to this many big blinds plus one per limper, as
    # people open at the table (0: a share of the pot like every other size, which made the open 2.25bb).
    open_bb: float = 3.0
    postflop_sizes: tuple[tuple[str, float], ...] = (("h", 0.5), ("p", 1.0))
    max_raises: tuple[int, int] = (3, 2)  # per street: (preflop, postflop)
    shove_threshold: float = 0.6  # sized raises above this share of the stack collapse to all-in
    allin_spr: float = 2.0

    def __post_init__(self) -> None:
        if not 3 <= self.players <= 9:
            raise ValueError("players must be between 3 and 9")


DEFAULT_CONFIG = Config()

# Bet-size menus for training (``train.py --bet-sizes``). Labels are one letter and must not clash with f, c, a.
# "wide" bets about a third, two thirds, the pot or one and a half pots after the flop instead of half or the pot;
# a strategy records its sizes in its cfg, so the bots and the advisor read them back from the file.
BET_SIZES = {
    "default": (DEFAULT_CONFIG.preflop_sizes, DEFAULT_CONFIG.postflop_sizes),
    "wide": (DEFAULT_CONFIG.preflop_sizes, (("t", 1 / 3), ("w", 2 / 3), ("p", 1.0), ("o", 1.5))),
}


def sized_config(players: int, bet_sizes: str = "default") -> Config:
    """A ``Config`` for ``players`` seats with one of the ``BET_SIZES`` menus."""
    preflop, postflop = BET_SIZES[bet_sizes]
    return Config(players=players, preflop_sizes=preflop, postflop_sizes=postflop)


def size_menu(cfg) -> tuple:
    """The parts of a config (a ``Config`` or its dict) that shape the betting tree, comparable across JSON."""
    get = cfg.get if isinstance(cfg, dict) else lambda k: getattr(cfg, k)
    plain = lambda v: tuple(plain(x) for x in v) if isinstance(v, (list, tuple)) else v  # noqa: E731
    menu = tuple(plain(get(k)) for k in ("preflop_sizes", "postflop_sizes", "max_raises", "shove_threshold", "allin_spr"))
    return menu + (float(get("open_bb") or 0),)  # a file from before open_bb has none: its open was a pot share


@dataclass
class Deal:
    hole: tuple[tuple[int, int], ...]
    board: tuple[int, ...]
    _buckets: dict = field(default_factory=dict)

    @classmethod
    def random(cls, rng: random.Random, players: int) -> Deal:
        cards = rng.sample(range(52), 2 * players + 5)
        hole = tuple((cards[2 * i], cards[2 * i + 1]) for i in range(players))
        return cls(hole, tuple(cards[2 * players:]))

    def bucket(self, player: int, street: int) -> int:
        key = (player, street)
        if key not in self._buckets:
            if street == 0:
                self._buckets[key] = abstraction.preflop_bucket(self.hole[player])
            else:
                self._buckets[key] = abstraction.postflop_bucket(
                    self.hole[player], self.board[: 2 + street])
        return self._buckets[key]


class State:
    __slots__ = ("deal", "cfg", "street", "bets", "invested", "folded", "allin", "pending",
                 "to_move", "raises", "last_raise", "done", "history")

    def __init__(self, deal: Deal, cfg: Config = DEFAULT_CONFIG) -> None:
        n = cfg.players
        self.deal, self.cfg = deal, cfg
        self.street = 0
        bets = [0] * n
        bets[1], bets[2] = cfg.small_blind, cfg.big_blind
        self.bets = tuple(bets)
        self.invested = self.bets
        self.folded = self.allin = 0
        self.pending = (1 << n) - 1
        self.to_move = 3 % n
        self.raises = 0
        self.last_raise = cfg.big_blind
        self.done = False
        self.history = ""

    def _copy(self) -> State:
        new = State.__new__(State)
        for name in self.__slots__:
            setattr(new, name, getattr(self, name))
        return new

    # -- queries ------------------------------------------------------------
    def is_terminal(self) -> bool:
        return self.done

    @property
    def pot(self) -> int:
        return sum(self.invested)

    @property
    def top(self) -> int:
        return max(self.bets)

    def active(self) -> list[int]:
        """Seats still contesting the pot."""
        return [p for p in range(self.cfg.players) if not self.folded >> p & 1]

    def live_opponents(self, player: int) -> int:
        return len(self.active()) - 1

    def _can_raise_against(self, me: int) -> bool:
        return any(p != me and not (self.folded | self.allin) >> p & 1
                   for p in range(self.cfg.players))

    def raise_targets(self) -> list[tuple[str, int]]:
        """Abstract raises available now as (label, street bet after raising)."""
        cfg, me, top = self.cfg, self.to_move, self.top
        cap = self.bets[me] + cfg.stack - self.invested[me]
        limit = cfg.max_raises[0 if self.street == 0 else 1]
        if cap <= top or self.raises >= limit or not self._can_raise_against(me):
            return []
        to_call = top - self.bets[me]
        pot = self.pot
        sizes = cfg.preflop_sizes if self.street == 0 else cfg.postflop_sizes
        floor = top + max(self.last_raise, cfg.big_blind)
        targets, seen = [], set()
        opening = self.street == 0 and self.raises == 0 and cfg.open_bb > 0
        limpers = sum(1 for p in range(cfg.players) if p != 2 and self.bets[p] == top) if opening else 0
        for i, (label, frac) in enumerate(sizes):
            if opening and i == 0:
                target = max(int(round((cfg.open_bb + limpers) * cfg.big_blind)), floor)
            else:
                target = max(int(round(top + frac * (pot + to_call))), floor)
            if target > cfg.shove_threshold * cap or target in seen:
                continue
            seen.add(target)
            targets.append((label, target))
        if not targets or cap - top <= cfg.allin_spr * (pot + to_call):
            targets.append((ALL_IN, cap))
        return targets

    def legal_actions(self) -> list[str]:
        actions = [CALL]
        if self.bets[self.to_move] < self.top:
            actions.insert(0, FOLD)
        actions.extend(label for label, _ in self.raise_targets())
        return actions

    # -- transitions ----------------------------------------------------------
    def apply(self, action: str) -> State:
        new = self._copy()
        me = self.to_move
        bit = 1 << me
        new.history = self.history + action
        new.pending = self.pending & ~bit
        bets, invested = list(self.bets), list(self.invested)
        if action == FOLD:
            new.folded = self.folded | bit
            if len(new.active()) == 1:
                new.done = True
                return new
        else:
            if action == CALL:
                target = min(self.top, bets[me] + self.cfg.stack - invested[me])
            else:
                target = dict(self.raise_targets())[action]
                new.last_raise = target - self.top
                new.raises = self.raises + 1
            invested[me] += target - bets[me]
            bets[me] = target
            new.bets, new.invested = tuple(bets), tuple(invested)
            if invested[me] >= self.cfg.stack:
                new.allin = self.allin | bit
            if action != CALL:
                live = ((1 << self.cfg.players) - 1) & ~(new.folded | new.allin) & ~bit
                new.pending = live
        if new.pending:
            new._advance()
        else:
            new._end_street()
        return new

    def _advance(self) -> None:
        n = self.cfg.players
        p = self.to_move
        for _ in range(n):
            p = (p + 1) % n
            if self.pending >> p & 1:
                self.to_move = p
                return

    def _end_street(self) -> None:
        n = self.cfg.players
        live = ((1 << n) - 1) & ~(self.folded | self.allin)
        if self.street == 3 or live.bit_count() <= 1:
            self.done = True
            return
        self.street += 1
        self.bets = (0,) * n
        self.raises = 0
        self.last_raise = self.cfg.big_blind
        self.pending = live
        self.to_move = 0  # advance from the button to the first live seat after it
        self._advance()
        self.history += "/"

    # -- payoffs / observations ---------------------------------------------
    def utility(self, player: int) -> float:
        """Net chips won by ``player`` (zero-sum across seats)."""
        contenders = self.active()
        if player not in contenders:
            return -float(self.invested[player])
        if len(contenders) == 1:
            return float(self.pot - self.invested[player])
        scores = {p: evaluate(self.deal.hole[p] + self.deal.board) for p in contenders}
        best = max(scores.values())
        winners = [p for p, s in scores.items() if s == best]
        share = self.pot / len(winners) if player in winners else 0.0
        return share - self.invested[player]

    def infoset(self, player: int) -> str:
        return f"{player}:{self.deal.bucket(player, self.street)}:{self.history}"

    def infoset_parts(self, player: int) -> tuple[str, int]:
        """``infoset`` split into ``("<seat>:<history>", bucket)`` for the compact table."""
        return f"{player}:{self.history}", self.deal.bucket(player, self.street)


def initial_state(rng: random.Random, cfg: Config = DEFAULT_CONFIG) -> State:
    return State(Deal.random(rng, cfg.players), cfg)
