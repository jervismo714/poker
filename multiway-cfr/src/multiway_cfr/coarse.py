"""Coarse spot keys for the exploit trainer (``exploit --coarse-spots``): similar postflop spots share one row.

The exact infoset is ``"<seat>:<bucket>:<whole history>"``, so a turn spot counts as the same only when every
earlier action matched. In a 12-minute 6-max run 115k traversals met 315k exact spots, the median once, and 58% of
the visits went to spots that never reached the 30 visits a row needs before it is played.

A coarse key keeps everything about the street being played and summarises the streets before it:

* before the flop the key is the exact history (preflop spots are few and the order of actions matters there);
* after the flop the history is ``<earlier streets>.<table>.<actions>/<this street exactly>``:
  per earlier street the number of bets and raises (capped at 3) and who made the last one (``h`` the seat itself,
  ``o`` someone else, ``n`` nobody); the table part is the players still in, the seat's place among those still to
  act in turn order, and the pot before this street in big-blind classes; then the legal action labels, so a row
  never mixes spots whose actions mean different things.

The same 12 minutes then fill about 64k spots, about 5 times more visits each. Coarse keys never contain ``#`` or
``:`` and keep the last ``/`` before the street's own actions, so ``NodeTable.resolve`` and the call preference work
on them unchanged. Readers find a coarse row through ``row_for``, which tries the exact key first.
"""

from __future__ import annotations

from .agent import lookup
from .game import CALL, FOLD, Config, Deal, State

KIND = "coarse1"  # recorded in checkpoints and strategy files; bump when the key changes
POT_CLASSES = (6, 12, 25, 50, 100)  # big blinds in the pot before the street: 0 (<=6) .. 5 (>100)
_CACHE: dict[tuple, str] = {}
_CACHE_LIMIT = 400_000


def _dummy(cfg: Config) -> State:
    """A state with any cards: betting never looks at them."""
    hole = tuple((2 * i, 2 * i + 1) for i in range(cfg.players))
    return State(Deal(hole, tuple(range(2 * cfg.players, 2 * cfg.players + 5))), cfg)


def _summary(cfg: Config, history: str, seat: int) -> str:
    state = _dummy(cfg)
    streets: list[tuple[int, int]] = []  # (bets and raises, last raiser) per finished street
    raises, last = 0, -1
    for action in history:
        if action == "/":
            continue
        street = state.street
        if action not in (FOLD, CALL):
            raises, last = raises + 1, state.to_move
        state = state.apply(action)
        if state.street != street and not state.done:
            streets.append((raises, last))
            raises, last = 0, -1
    prior = "".join(f"{min(r, 3)}{'n' if who < 0 else 'h' if who == seat else 'o'}" for r, who in streets)
    n = cfg.players
    live = [p for p in [*range(1, n), 0] if not (state.folded | state.allin) >> p & 1]
    place = live.index(seat) if seat in live else 9
    pot = (state.pot - sum(state.bets)) / cfg.big_blind
    pot_class = next((i for i, edge in enumerate(POT_CLASSES) if pot <= edge), len(POT_CLASSES))
    labels = "".join(state.legal_actions()) if not state.done and state.to_move == seat else ""
    current = history.rsplit("/", 1)[1]
    return f"{prior}.{len(state.active())}{place}{len(live)}{pot_class}.{labels}/{current}"


def coarse_history(cfg: Config, history: str, seat: int) -> str:
    """The coarse form of ``history`` for ``seat`` (the history itself before the flop)."""
    if "/" not in history:
        return history
    key = (cfg, history, seat)
    out = _CACHE.get(key)
    if out is None:
        if len(_CACHE) >= _CACHE_LIMIT:
            _CACHE.clear()
        out = _CACHE[key] = _summary(cfg, history, seat)
    return out


def _prior(cfg: Config, finished: str, seat: int) -> str:
    """The summary of the finished streets (``finished`` = the history up to the last ``/``), cached: many spots
    share the same earlier streets."""
    key = (cfg, finished, seat, 0)
    out = _CACHE.get(key)
    if out is None:
        if len(_CACHE) >= _CACHE_LIMIT:
            _CACHE.clear()
        out = _CACHE[key] = _summary(cfg, finished, seat).split(".", 1)[0]
    return out


def _live_history(state: State, seat: int) -> str:
    """``coarse_history(state.cfg, state.history, seat)`` read from the live state: only the finished streets are
    replayed (and cached); the table part comes from ``state`` itself. Same string (tests check it)."""
    history = state.history
    if "/" not in history:
        return history
    finished, current = history.rsplit("/", 1)
    cfg = state.cfg
    n = cfg.players
    gone = state.folded | state.allin
    live = [p for p in [*range(1, n), 0] if not gone >> p & 1]
    place = live.index(seat) if seat in live else 9
    pot = (state.pot - sum(state.bets)) / cfg.big_blind
    pot_class = next((i for i, edge in enumerate(POT_CLASSES) if pot <= edge), len(POT_CLASSES))
    labels = "".join(state.legal_actions()) if not state.done and state.to_move == seat else ""
    return (f"{_prior(cfg, finished + '/', seat)}.{len(state.active())}{place}{len(live)}{pot_class}.{labels}"
            f"/{current}")


def infoset(state: State, player: int) -> str:
    """``State.infoset`` with the coarse history."""
    return f"{player}:{state.deal.bucket(player, state.street)}:{_live_history(state, player)}"


def infoset_parts(state: State, player: int) -> tuple[str, int]:
    """``State.infoset_parts`` with the coarse history."""
    return f"{player}:{_live_history(state, player)}", state.deal.bucket(player, state.street)


def row_for(rows: dict, state: State, player: int, n: int) -> list[float] | None:
    """The learned row for this spot: under the exact key, else (after the flop) under the coarse key."""
    row = lookup(rows, state.infoset(player), n)
    if row is None and state.street > 0:
        row = lookup(rows, infoset(state, player), n)
    return row
