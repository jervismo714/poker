"""More rule opponents beside the BlackRain TAG regular: a loose-aggressive player, a nit and a calling station.

They are training and scoring opponents for ``exploit.py --pool-share``, not advice. Each one is
``blackrain.BlackRainTag`` with its numbers changed, so all four read hands the same way. The numbers aim at what a
tracker shows for each type at 9 players (VPIP / PFR, 3-bet, c-bet, fold to a c-bet, went to showdown); at 3 players
the same tables widen with position the way those players' ranges do (see docs/opponent-pool.md):

- ``LooseAggressive`` (about 29 / 24 at 9 players, 3-bet 10%): opens about 16% early, 36% in the cutoff and 58% on
  the button, 3-bets light, defends wide, c-bets most flops (wet ones too), floats, raises draws and barrels often.
- ``Nit`` (about 11 / 8, 3-bet 2-3%): opens about 8% early and 24% on the button, re-raises mostly big pairs and big
  aces, c-bets its good hands and some dry boards, rarely bluffs, and gives up weaker pairs to turn and river bets.
- ``CallingStation`` (about 38 / 4): limps about a third of its hands (more in the blinds and on the button at a short
  table), calls raises wide, bets only good hands, raises only monsters, and calls down with any pair or draw
  (folding air, ace high to a big bet, and a weak pair to a big river bet).
- ``AggroStation`` (a test opponent, not one of the four ``Population`` types): plays preflop like the LAG, then
  bets big (pot, or all in on the river) mostly as a bluff and half pot mostly for value, and almost never folds to a
  bet unless it holds nothing. It checks whether a bot folds too much to big bets and reads small bets as strength.
- ``Shover`` (a test opponent too): opens with the biggest raise, re-raises big and moves all in whenever the game
  allows it (all stacks are 100 big blinds, so there is no first-in shove), and calls all-ins wide. It checks how
  the bot plays against all-ins: folding too much or calling too wide.
- ``RealPool`` (a test opponent too): the player's own recorded tables in pooled tracker numbers (about 50 / 21 at
  6 players, 3-bet 8%, c-bet about 50%, folds about half the time to a half-pot bet, limps a lot, calls raises wide,
  bets the pot instead of half of it 40% of the time). ``hand_spots`` trains against it.

``Population`` seats a style at random in each seat of each deal (seeded from the deal and the seat, so a
duplicate replay keeps every other seat's player), the way real tables mix player types.

Every random choice is seeded from the spot, so equal spots give equal answers and duplicate scoring stays exact.
The styles change with ``blackrain.VERSION`` (saved in run settings as ``tag_version``).
"""

from __future__ import annotations

import hashlib
import random
import zlib

from .blackrain import (
    BIG_STREET, DRAW, PAIRS, STRONG, TAG_DEFEND, TAG_THREEBET, BlackRainTag, _bet, _can_raise, _expand, _fold,
    _raise_to, behind, hand_label, street_raisers, strength, top,
)
from .game import ALL_IN, CALL, FOLD, State


def _scaled(table: dict, factor: float, cap: float = 0.75) -> dict:
    if isinstance(next(iter(table.values())), dict):
        return {k: _scaled(v, factor, cap) for k, v in table.items()}
    return {k: min(v * factor, cap) for k, v in table.items()}


class LooseAggressive(BlackRainTag):
    name = "lag"
    open_share = {1: 0.58, 2: 0.62, 3: 0.36, 4: 0.27, 5: 0.22, 6: 0.19, 7: 0.17, 8: 0.16}
    full_ring_open: dict = {}  # the TAG's tighter full-ring cutoff is the TAG's alone
    threebet_share = _scaled(TAG_THREEBET, 1.6)
    defend_share = _scaled(TAG_DEFEND, 1.45)
    iso_factor = 0.8
    squeeze_factor = 0.8
    continue_share = 0.5
    four_bet_share = 0.15
    flat_stack_share = 0.12
    cbet_air = (0.6, 0.35)
    cbet_high = (0.9, 0.65)
    cbet_middle = 0.9
    cbet_weak = 0.7
    multiway_bluff = 0.2
    float_high = 0.55
    float_gutshot = 0.85
    call_weak_flop = 0.9
    raise_draw = 0.45
    raise_air = 0.1
    barrel_air = 0.45
    probe = 0.4
    stab = 0.7
    river_bluff = 0.4
    bluff_catch = 0.7

    def __init__(self, seed: int = 0) -> None:
        super().__init__(seed, scare_barrel=0.3)


class Nit(BlackRainTag):
    name = "nit"
    open_share = {1: 0.26, 2: 0.27, 3: 0.15, 4: 0.12, 5: 0.10, 6: 0.09, 7: 0.08, 8: 0.08}
    full_ring_open: dict = {}  # the TAG's tighter full-ring cutoff is the TAG's alone
    # tight everywhere, but the blinds still defend a steal like a careful player rather than give it away
    threebet_share = {**_scaled(TAG_THREEBET, 0.5), "sb": {**_scaled(TAG_THREEBET["sb"], 0.5), "btn": 0.08},
                      "bb": {**_scaled(TAG_THREEBET["bb"], 0.5), "btn": 0.08, "sb": 0.09}}
    defend_share = {**_scaled(TAG_DEFEND, 0.6), "sb": {**_scaled(TAG_DEFEND["sb"], 0.6), "btn": 0.12},
                    "bb": {**_scaled(TAG_DEFEND["bb"], 0.6), "btn": 0.42, "sb": 0.48}}
    iso_factor = 0.6
    squeeze_factor = 0.6
    continue_share = 0.34
    four_bet_share = 0.06
    flat_stack_share = 0.06
    cbet_air = (0.12, 0.0)
    cbet_high = (0.4, 0.1)
    cbet_middle = 0.5
    cbet_weak = 0.2
    multiway_bluff = 0.0
    float_high = 0.3
    float_gutshot = 0.5
    call_weak_flop = 0.65
    raise_draw = 0.1
    raise_air = 0.02
    barrel_air = 0.08
    probe = 0.12
    stab = 0.3
    river_bluff = 0.05
    bluff_catch = 0.15

    def __init__(self, seed: int = 0) -> None:
        super().__init__(seed, scare_barrel=0.0)

    def _facing(self, state: State, player: int, hand: str, to_call: int) -> str:
        needed = to_call / (state.pot + to_call)
        if state.street >= 2 and hand in ("middle", "weak", "gutshot", "high", "air"):
            return _fold(state)  # a weaker pair is beaten by a turn or river bet often enough for a nit
        if state.street == 3 and hand == "top" and needed > 0.26:
            return _fold(state)
        return super()._facing(state, player, hand, to_call)


STATION_RAISE = _expand("AA KK QQ JJ TT AKs AKo AQs")
STATION_THREEBET = _expand("AA KK")
STATION_LIMP = {1: 0.65, 2: 0.5}  # limp share by players behind; a third of hands elsewhere


class CallingStation(BlackRainTag):
    name = "station"
    full_ring_open: dict = {}
    flat_stack_share = 0.15
    cbet_air = (0.0, 0.0)

    def __init__(self, seed: int = 0) -> None:
        super().__init__(seed, scare_barrel=0.0)

    def _preflop(self, state: State, player: int) -> str:
        cfg = state.cfg
        label = hand_label(state.deal.hole[player])
        to_call = state.top - state.bets[player]
        remaining = cfg.stack - state.invested[player]
        limp = top(STATION_LIMP.get(behind(cfg.players, player), 0.33)) | PAIRS
        if state.raises == 0:
            if label in STATION_RAISE:
                return _raise_to(state, 3 * cfg.big_blind)
            return CALL if label in limp or to_call == 0 else _fold(state)  # limps
        if state.raises == 1:
            if label in STATION_THREEBET:
                return _raise_to(state, 3 * state.top)
            calls = top(0.55) | PAIRS if player == 2 else limp  # the big blind gets a price: it calls most hands
            return CALL if label in calls and to_call <= self.flat_stack_share * cfg.stack else _fold(state)
        if label in STATION_THREEBET:
            return ALL_IN if ALL_IN in state.legal_actions() else CALL
        if label in STATION_RAISE | _expand("99 88 AJs KQs") and to_call <= 0.3 * remaining:
            return CALL
        return _fold(state)

    def _postflop(self, state: State, player: int) -> str:
        to_call = state.top - state.bets[player]
        hand = strength(state.deal.hole[player], state.deal.board[: BIG_STREET[state.street]])
        if to_call > 0:
            return self._facing(state, player, hand, to_call)
        if hand in STRONG:
            return _bet(state, 0.5)
        if hand == "top" and state.live_opponents(player) == 1 and state.street < 3:
            return _bet(state, 0.5)
        return CALL  # bets only good hands, small; never bluffs

    def _facing(self, state: State, player: int, hand: str, to_call: int) -> str:
        remaining = state.cfg.stack - state.invested[player]
        needed = to_call / (state.pot + to_call)
        can_raise = any(a not in (FOLD, CALL) for a in state.legal_actions())
        if hand == "monster":
            if to_call >= remaining:
                return CALL
            return _raise_to(state, 3 * state.top) if can_raise and state.raises < 2 else CALL
        if to_call >= remaining:
            return CALL if hand in ("tptk", "top") else _fold(state)
        if hand in ("tptk", "top", "middle") or hand in DRAW and state.street < 3:
            return CALL
        if hand == "weak":
            return CALL if state.street == 1 or needed <= 0.26 else _fold(state)
        if hand == "gutshot" and (state.street == 1 or (state.street == 2 and needed <= 0.26)):
            return CALL
        if hand == "high" and state.street == 1 and needed <= 0.3:
            return CALL
        return _fold(state)


class CounterTag(BlackRainTag):
    """A test opponent, not a style of the pool: the TAG regular, except that an opener re-raised by a blind
    (and by nobody else) does not give up its opening range the way the TAG does (it folds about 58% of it).

    Against a small re-raise (up to three times its open) it continues with ``small_continue`` of its opening range,
    against a bigger one with ``large_continue``, and re-raises ``counter_four_bet`` of it for value. It answers the
    question "is a wide blind 3-bet still a winner when the opener fights back?". Everything else, opening ranges
    included, is the TAG's, so its score sits beside the TAG score on the same deals."""

    name = "counter"
    small_continue = 0.80
    large_continue = 0.57
    counter_four_bet = 0.20

    def _preflop(self, state: State, player: int) -> str:
        if state.raises == 2:
            raisers = street_raisers(state)[0]
            if len(raisers) == 2 and raisers[0] == player and raisers[1] in (1, 2) and player != raisers[1]:
                return self._answer_blind_threebet(state, player)
        return super()._preflop(state, player)

    def _answer_blind_threebet(self, state: State, player: int) -> str:
        cfg = state.cfg
        label = hand_label(state.deal.hole[player])
        first = next(i for i, a in enumerate(state.history) if a not in (FOLD, CALL))
        share = self.open_share[3] * self.iso_factor if player == 2 else self.opening_share(cfg.players, player)
        share *= 0.7 if state.history.count(CALL) > state.history[:first].count(CALL) else 1.0  # a caller in too
        small = state.top <= 3 * state.bets[player]
        if label in top(max(share * self.counter_four_bet, 0.025)):
            return _raise_to(state, 2.3 * state.top)
        to_call = state.top - state.bets[player]
        if label in top(share * (self.small_continue if small else self.large_continue)) \
                and to_call <= 0.25 * (cfg.stack - state.invested[player]):
            return CALL
        return _fold(state)


class AggroStation(LooseAggressive):
    """A test opponent, not a style of the pool: the "aggro station" that some exploit bots play online, as a
    rough guide only. Before the flop it plays the LAG's ranges and defends wider. After the flop its bet size
    tells a story the other way round from a sensible player's: it bets big (the pot, all-in on the river when
    the stack allows) mostly with nothing, and bets small (half the pot) mostly with good hands. Facing a bet of
    any size it keeps going about as often as the pot odds ask for (minimum defence: ``1 - bet / pot``), so a
    bot that folds too much to bets loses to it and a bot that bets big hoping for a fold loses too.

    It answers "do we fold too much to bets?" (our 9-max version folds 69% to half-pot bets): against it, every
    fold of a hand that could win at showdown costs chips."""

    name = "aggro"
    defend_share = _scaled(TAG_DEFEND, 1.8)
    big_bluff = {1: 0.55, 2: 0.6, 3: 0.65}  # chance to bet big with nothing when it can bet, by street
    big_value = 0.15  # chance to bet big with a strong hand instead of small
    multiway_factor = 0.4  # bluffs less into two or more players

    def _big(self, state: State) -> str:
        if state.street == 3 and ALL_IN in state.legal_actions():
            remaining = state.cfg.stack - state.invested[state.to_move]
            if remaining <= 3 * state.pot:  # an overbet shove of up to three pots
                return ALL_IN
        return _bet(state, 1.0)

    def _postflop(self, state: State, player: int) -> str:
        to_call = state.top - state.bets[player]
        hand = strength(state.deal.hole[player], state.deal.board[: BIG_STREET[state.street]])
        if to_call > 0:
            return self._facing(state, player, hand, to_call)
        roll = self._rng(state, player).random()
        factor = 1.0 if state.live_opponents(player) == 1 else self.multiway_factor
        if hand in STRONG or hand == "top":
            return self._big(state) if hand in STRONG and roll < self.big_value else _bet(state, 0.5)
        if hand in DRAW:
            return self._big(state) if roll < 0.7 * factor else CALL
        if hand == "middle":
            return _bet(state, 0.5) if roll < 0.35 else CALL
        return self._big(state) if roll < self.big_bluff[state.street] * factor else CALL

    def _facing(self, state: State, player: int, hand: str, to_call: int) -> str:
        remaining = state.cfg.stack - state.invested[player]
        defend = max(0.0, 1.0 - to_call / max(state.pot, 1))  # the share of a range that stops a bet showing a profit
        heads_up = state.live_opponents(player) == 1
        roll = self._rng(state, player).random()
        can_raise = _can_raise(state) and state.raises < 2 and to_call < remaining
        if hand == "monster":
            return _raise_to(state, 3 * state.top) if can_raise and roll < 0.5 else CALL
        if hand in ("tptk", "top", "middle", "weak") or (hand in DRAW and state.street < 3):
            return CALL
        factor = 1.0 if heads_up else 0.6
        if hand in ("gutshot", "high") and roll < min(1.0, defend + 0.1) * factor:
            return CALL
        if hand == "air":
            if can_raise and heads_up and roll > 0.9:
                return _raise_to(state, 3 * state.top)  # a bluff raise now and then
            if roll < defend * 0.6 * factor:
                return CALL
        return _fold(state)


class Shover(LooseAggressive):
    """A test opponent, not a style of the pool: the player who opens and re-raises big and moves all in whenever
    the game lets it. Real tables have such players with 20 to 70 big blinds who shove first in; here every stack
    is 100 big blinds and the game has no first-in all-in, so it plays the closest lines the game has: it opens
    with the biggest raise, re-raises big with a wide range, moves all in as soon as all-in is a choice (facing a
    re-raise, or on a later street when the stack is small against the pot), and calls all-ins wide.

    It answers "does the bot fold too much to big raises and all-ins, and does it call them with the right
    hands?": a bot that folds too much loses blinds and opens to it, and a bot that calls too wide loses stacks."""

    name = "shover"
    open_factor = 1.3  # opens this many times the LAG's range, always with the biggest raise
    open_cap = 0.75
    reraise_share = 0.2  # re-raises big over a single raise with this share of hands
    flat_share = 0.1  # and calls with the next share
    shove_share = 0.22  # moves all in facing a re-raise (or more) with this share of hands
    call_shove = {1: 0.12, 2: 0.08}  # calls an all-in with this share, heads-up and with more players in
    postflop_jam = 0.55  # with nothing, still bets the biggest size this often heads-up

    def _biggest(self, state: State) -> str:
        actions = state.legal_actions()
        if ALL_IN in actions:
            return ALL_IN
        raises = [(label, to) for label, to in state.raise_targets() if label != ALL_IN]
        return max(raises, key=lambda t: t[1])[0] if raises else CALL

    def _all_in_facing(self, state: State, player: int) -> bool:
        return state.top >= state.cfg.stack and state.bets[player] < state.top

    def _preflop(self, state: State, player: int) -> str:
        cfg = state.cfg
        label = hand_label(state.deal.hole[player])
        if self._all_in_facing(state, player):
            share = self.call_shove[1 if state.live_opponents(player) == 1 else 2]
            return CALL if label in top(share) else _fold(state)
        if state.raises == 0:
            share = min(self.open_cap, self.open_factor * self.opening_share(cfg.players, player)) if player != 2 \
                else self.open_cap * 0.5  # the big blind raises limpers with the top half of its cap
            return self._biggest(state) if label in top(share) \
                else self.unopened_other(state, label, state.top - state.bets[player])
        if state.raises == 1:
            if label in top(self.reraise_share):
                return self._biggest(state)
            to_call = state.top - state.bets[player]
            return CALL if label in top(self.reraise_share + self.flat_share) \
                and to_call <= 0.1 * (cfg.stack - state.invested[player]) else _fold(state)
        if label in top(self.shove_share):
            return self._biggest(state)
        return _fold(state)

    def _postflop(self, state: State, player: int) -> str:
        to_call = state.top - state.bets[player]
        hand = strength(state.deal.hole[player], state.deal.board[: BIG_STREET[state.street]])
        heads_up = state.live_opponents(player) == 1
        roll = self._rng(state, player).random()
        if to_call > 0:
            if hand in STRONG or hand in DRAW or (hand == "top" and heads_up):
                return self._biggest(state) if _can_raise(state) else CALL
            if hand in ("top", "middle") or (hand == "weak" and to_call <= 0.5 * state.pot):
                return CALL
            return _fold(state)
        if hand in STRONG or hand in DRAW or hand == "top":
            return self._biggest(state)
        if roll < self.postflop_jam * (1.0 if heads_up else 0.4):
            return self._biggest(state)
        return CALL


REAL_LIMP = {1: 0.7, 2: 0.6}  # limp share by players behind (small blind, button); the rest of the table below


class RealPool(LooseAggressive):
    """A test opponent built from the player's own recorded tables (297 hands, December 2026, 4 to 7 players):
    only the pooled tracker numbers, no hand of theirs. Those tables were loose and aggressive, but not stations:

    - before the flop VPIP 59% and PFR 26% over 619 seat-hands, 3-bet 8% (24 of 290 chances); about half the pots
      were limped, 81 raises went in over limpers and 140 calls of a single raise were seen; first-in opens were
      mostly 2 to 3 big blinds and an all-in first in was rare (3 of 178 first raises);
    - after the flop c-bet 49% (32 of 66), aggression factor about 3; bets were about 0.65 of the pot on every
      street (middle half 0.47 to 1.0); facing a bet, opponents folded 57%, called 31% and raised 12% of the time.

    So it plays the LAG's raising ranges, limps much of the rest, calls single raises very wide and c-bets about
    half the flops; after the flop it bets the pot instead of half of it ``pot_share`` of the time, so its sizes mix
    the way the recorded ones did. At a 6-player table of them it measures VPIP 50 / PFR 21, 3-bet 8%, c-bet 53% and
    folds 54% to a half-pot bet. It answers "does the bot beat the tables the player really sits at?"."""

    name = "real"
    limp_share = 0.55  # limps this share of hands it does not raise first in, away from the button and cutoff
    defend_share = _scaled(TAG_DEFEND, 3.2, cap=0.8)
    threebet_share = _scaled(TAG_THREEBET, 1.15)
    iso_factor = 1.0
    flat_stack_share = 0.15
    cbet_air = (0.1, 0.03)
    cbet_high = (0.25, 0.1)
    cbet_middle = 0.45
    cbet_weak = 0.2
    float_high = 0.45
    float_gutshot = 0.6
    call_weak_flop = 0.75
    raise_draw = 0.35
    raise_air = 0.08
    barrel_air = 0.35
    river_bluff = 0.35
    bluff_catch = 0.55
    pot_share = 0.4
    call_share = (0.5, 0.7)  # share of hands that call one raise: elsewhere, in the big blind

    def __init__(self, seed: int = 0, legacy_sizes: bool = False) -> None:
        """``legacy_sizes`` keeps the pre-15-Dec sizing, which drew the pot-or-half roll from the same random number
        that had just decided to bet: bluffs (bet on a low roll) were almost always pot sized and big hands half the
        time, a tell a trained bot can read. The VM's 6人-R3/R4 runs were trained and scored against that version."""
        super().__init__(seed)
        self.legacy_sizes = legacy_sizes

    def _size_rng(self, state: State, player: int) -> random.Random:
        if self.legacy_sizes:
            return self._rng(state, player)
        board = state.deal.board[: BIG_STREET[state.street]]
        key = f"{self.seed}|size|{player}|{state.deal.hole[player]}|{board}|{state.history}"
        return random.Random(zlib.crc32(key.encode()))

    def unopened_other(self, state: State, label: str, to_call: int) -> str:
        if to_call == 0:
            return CALL
        share = REAL_LIMP.get(behind(state.cfg.players, state.to_move), self.limp_share)
        return CALL if label in top(share) | PAIRS else _fold(state)

    def defence(self, state: State, player: int, opener: int, callers: int) -> tuple[frozenset[str], frozenset[str]]:
        three, _ = super().defence(state, player, opener, callers)
        size = max(state.top / state.cfg.big_blind, 1.0)
        share = self.call_share[player == 2] * min(max(3.0 / size, 0.35), 1.0)  # calls a single raise very wide
        return three, top(share) - three

    def _postflop(self, state: State, player: int) -> str:
        action = super()._postflop(state, player)
        if action == "h" and "p" in state.legal_actions() and self._size_rng(state, player).random() < self.pot_share:
            return "p"
        return action


STYLES: dict[str, type[BlackRainTag]] = {"tag": BlackRainTag, "lag": LooseAggressive, "nit": Nit,
                                         "station": CallingStation}


# 15 Dec review, fix 7 (on = the old pick, as the VM trains): CRC32 is linear, so the seats of one deal, whose keys
# differ only in the seat digit, got picks tied to each other: 28 of 4,096 six-seat style lineups in 10,000 deals
# (League with two members: 12 of 64). With this off, picks come from BLAKE2b and every lineup turns up.
LEGACY_LINEUPS = True


def pick(key: bytes, n: int, legacy: bool | None = None) -> int:
    """An index below ``n`` drawn from ``key``: CRC32 with ``legacy`` (default ``LEGACY_LINEUPS``), else BLAKE2b."""
    if LEGACY_LINEUPS if legacy is None else legacy:
        return zlib.crc32(key) % n
    return int.from_bytes(hashlib.blake2b(key, digest_size=8).digest(), "big") % n


class Population:
    """A table of mixed rule players: each seat of each deal gets one of ``styles`` at random."""

    def __init__(self, seed: int = 0, styles: tuple[str, ...] = ("tag", "lag", "nit", "station"),
                 legacy: bool | None = None) -> None:
        self.seed, self.legacy = seed, legacy
        self.players = [STYLES[name](seed=seed + i) for i, name in enumerate(styles)]

    def style_of(self, state: State, player: int) -> BlackRainTag:
        key = f"{self.seed}|{player}|{state.deal.hole}|{state.deal.board}".encode()
        return self.players[pick(key, len(self.players), self.legacy)]

    def choose(self, state: State, player: int) -> str:
        return self.style_of(state, player).choose(state, player)

    __call__ = choose
