"""More rule opponents beside the BlackRain TAG regular: a loose-aggressive player, a nit and a calling station.

They are training and scoring opponents for ``exploit.py --pool-share``, not advice. Each one is
``blackrain.BlackRainTag`` with its ranges and postflop habits changed, so all four read hands the same way:

- ``LooseAggressive`` opens about 20% early, 28% in the middle and about 40% in the cutoff and on the button, 3-bets light against anyone,
  c-bets most flops (wet ones too), barrels scare cards often and raises its flop draws.
- ``Nit`` opens about 10% everywhere but the button, 3-bets only aces and kings, set-mines small pairs, never
  bluffs, and folds anything weaker than top pair top kicker to a turn or river bet.
- ``CallingStation`` limps about a third of its hands, calls raises wide, bets only strong hands, raises only
  monsters, and calls down with any pair or draw (folding only air, or ace high to a big bet late).

``Population`` seats a style at random in each seat of each deal (seeded from the deal and the seat, so a
duplicate replay keeps every other seat's player), the way real tables mix player types.

Every random choice is seeded from the spot, so equal spots give equal answers and duplicate scoring stays exact.
"""

from __future__ import annotations

import zlib

from .blackrain import (
    BIG_STREET, BUTTON, CUTOFF, EARLY, FLAT, MIDDLE, PAIRS, PREMIUM, SIX_MAX, STRONG, BlackRainTag, _bet, _expand,
    _fold, _raise_to, hand_label, street_raisers, strength, wet,
)
from .game import ALL_IN, CALL, FOLD, State

# -- ranges -------------------------------------------------------------------------------------------------
LAG_WIDE = BUTTON | _expand("Q7s Q6s Q5s J7s T7s 96s 86s 75s 64s 53s 43s K9o Q9o J9o T9o A7o A6o A5o A4o A3o A2o 98o")
LAG_LIGHT_THREEBET = _expand("99 88 77 AJs ATs A9s A5s A4s A3s KQs KJs QJs JTs T9s 98s 87s 76s AJo KQo")
LAG_FLAT = FLAT | _expand("A9s A8s A7s A6s K9s Q9s J9s T8s 97s 76s 65s 54s KTo QTo JTo")
NIT_THREEBET = _expand("AA KK")
NIT_FLAT = PAIRS | _expand("AKs AKo AQs")  # set-mines the pairs, flats the big aces
STATION_LIMP = (SIX_MAX | PAIRS | _expand("K7s K6s K5s K4s K3s K2s Q8s Q7s J8s T8s 97s 86s 76s 65s 54s KTo QTo JTo "
                                          "T9o 98o A9o A8o A7o A6o A5o A4o A3o A2o K9o Q9o"))  # about a third of hands
STATION_CALL = STATION_LIMP  # it calls a raise with what it would limp
STATION_RAISE = _expand("AA KK QQ AKs AKo")
STATION_THREEBET = _expand("AA KK")


class LooseAggressive(BlackRainTag):
    name = "lag"
    steals = False  # its own style, not the regular's steal and blind-defence lines
    flat_stack_share = 0.12

    def __init__(self, seed: int = 0) -> None:
        super().__init__(seed, bluff_dry=0.8, scare_barrel=0.65)

    def open_range(self, players: int, seat: int) -> frozenset[str]:
        if seat == 0 or (players >= 4 and seat == players - 1):
            return LAG_WIDE  # cutoff and button: about 40%
        if seat in (1, 2):
            return BUTTON  # the blinds steal wide too
        return CUTOFF if seat - 3 < max(players - 5, 1) else BUTTON  # about 20% even early, 28% in the middle

    def threebet_range(self, opener_kind: str) -> frozenset[str]:
        return PREMIUM | LAG_LIGHT_THREEBET

    def flat_range(self, big_raise: bool) -> frozenset[str]:
        return LAG_FLAT

    def _postflop(self, state: State, player: int) -> str:
        to_call = state.top - state.bets[player]
        board = state.deal.board[: BIG_STREET[state.street]]
        rng = self._rng(state, player)
        if to_call == 0 and state.street == 1 and state.live_opponents(player) == 1:
            raisers = street_raisers(state)
            if raisers[0] and raisers[0][-1] == player and wet(board) and rng.random() < 0.5:
                return _bet(state, 0.66)  # c-bets wet boards with air too
        return super()._postflop(state, player)

    def _facing(self, state: State, player: int, hand: str, to_call: int) -> str:
        can_raise = any(a not in (FOLD, CALL) for a in state.legal_actions())
        remaining = state.cfg.stack - state.invested[player]
        if state.street == 1 and state.raises < 2 and to_call < remaining and can_raise and hand in ("flush", "oesd"):
            return _raise_to(state, 3 * state.top)  # semi-bluff raise
        if state.street == 1 and state.raises < 2 and hand in ("weak", "gutshot", "high") and to_call <= 0.5 * state.pot:
            return CALL  # floats a small bet
        return super()._facing(state, player, hand, to_call)


class Nit(BlackRainTag):
    name = "nit"
    steals = False  # its own style, not the regular's steal and blind-defence lines
    flat_stack_share = 0.06

    def __init__(self, seed: int = 0) -> None:
        super().__init__(seed, bluff_dry=0.0, scare_barrel=0.0)

    def open_range(self, players: int, seat: int) -> frozenset[str]:
        return MIDDLE if seat == 0 else EARLY

    def threebet_range(self, opener_kind: str) -> frozenset[str]:
        return NIT_THREEBET

    def flat_range(self, big_raise: bool) -> frozenset[str]:
        return NIT_FLAT

    def _postflop(self, state: State, player: int) -> str:
        to_call = state.top - state.bets[player]
        if to_call > 0:
            return super()._postflop(state, player)
        hole, board = state.deal.hole[player], state.deal.board[: BIG_STREET[state.street]]
        hand = strength(hole, board)
        if hand in STRONG:
            return _bet(state, 0.66 if state.street == 1 else 0.75)
        if hand == "top" and state.street == 1:
            return _bet(state, 0.5)
        return CALL  # checks everything else, never bluffs

    def _facing(self, state: State, player: int, hand: str, to_call: int) -> str:
        if hand == "monster":
            return super()._facing(state, player, hand, to_call)
        needed = to_call / (state.pot + to_call)
        if state.street == 1:
            if hand in STRONG or (hand == "top" and needed <= 0.3) or (hand == "flush" and needed <= 0.25):
                return CALL
            return _fold(state)
        if hand == "tptk" and state.raises < 2:
            return CALL
        return _fold(state)


class CallingStation(BlackRainTag):
    name = "station"
    steals = False  # its own style, not the regular's steal and blind-defence lines
    flat_stack_share = 0.15

    def __init__(self, seed: int = 0) -> None:
        super().__init__(seed, bluff_dry=0.0, scare_barrel=0.0)

    def _preflop(self, state: State, player: int) -> str:
        cfg = state.cfg
        bb = cfg.big_blind
        label = hand_label(state.deal.hole[player])
        to_call = state.top - state.bets[player]
        remaining = cfg.stack - state.invested[player]
        if state.raises == 0:
            if label in STATION_RAISE:
                return _raise_to(state, 3 * bb)
            return CALL if label in STATION_LIMP or to_call == 0 else _fold(state)  # limps
        if state.raises == 1:
            if label in STATION_THREEBET:
                return _raise_to(state, 3 * state.top)
            return CALL if label in STATION_CALL and to_call <= self.flat_stack_share * cfg.stack else _fold(state)
        if label in STATION_THREEBET:
            return ALL_IN if ALL_IN in state.legal_actions() else CALL
        if label in PREMIUM | _expand("99 88 AJs KQs") and to_call <= 0.3 * remaining:
            return CALL
        return _fold(state)

    def _postflop(self, state: State, player: int) -> str:
        to_call = state.top - state.bets[player]
        if to_call > 0:
            return super()._postflop(state, player)
        hand = strength(state.deal.hole[player], state.deal.board[: BIG_STREET[state.street]])
        return _bet(state, 0.5) if hand in STRONG else CALL  # bets only strong hands, small

    def _facing(self, state: State, player: int, hand: str, to_call: int) -> str:
        remaining = state.cfg.stack - state.invested[player]
        frac = to_call / max(state.pot, 1)
        can_raise = any(a not in (FOLD, CALL) for a in state.legal_actions())
        if hand == "monster":
            if to_call >= remaining:
                return CALL
            return _raise_to(state, 3 * state.top) if can_raise and state.raises < 2 else CALL
        if to_call >= remaining:
            return CALL if hand in ("tptk", "top") else _fold(state)
        if hand in ("tptk", "top", "middle", "weak", "flush", "oesd"):
            return CALL
        if hand == "gutshot" and state.street < 3:
            return CALL
        if hand == "high" and (state.street == 1 or frac <= 0.5):
            return CALL
        return _fold(state)


STYLES: dict[str, type[BlackRainTag]] = {"tag": BlackRainTag, "lag": LooseAggressive, "nit": Nit,
                                         "station": CallingStation}


class Population:
    """A table of mixed rule players: each seat of each deal gets one of ``styles`` at random."""

    def __init__(self, seed: int = 0, styles: tuple[str, ...] = ("tag", "lag", "nit", "station")) -> None:
        self.seed = seed
        self.players = [STYLES[name](seed=seed + i) for i, name in enumerate(styles)]

    def style_of(self, state: State, player: int) -> BlackRainTag:
        key = f"{self.seed}|{player}|{state.deal.hole}|{state.deal.board}".encode()
        return self.players[zlib.crc32(key) % len(self.players)]

    def choose(self, state: State, player: int) -> str:
        return self.style_of(state, player).choose(state, player)

    __call__ = choose
