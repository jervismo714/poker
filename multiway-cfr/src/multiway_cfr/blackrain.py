"""A tight-aggressive regular built from the BlackRain79 low-stakes cheat sheet, as ``policy(state, player) -> action``.

It is a training and scoring opponent, not advice: the exploit trainer can play a share of its hands against a table
of these (``--tag-share``) and score the bot at such a table, so the bot also learns to beat a solid regular and
not only the advisor's rules + EV model.

Preflop it opens by position: about 10% of hands in the early seats, the cheat sheet's 9-max top 15% in the middle
and the blinds, its 6-max top 20% in the cutoff and about 28% on the button, always raises first in to about 3bb, re-raises premiums to about 3x (only the
very best against an early-position raise, a few more against a steal), flat-calls pairs, broadway hands and suited
connectors, and gives up the rest. Postflop it c-bets about half the pot heads-up with any pair, draw or ace/king/
queen high (and some air on dry boards), checks and gives up wet boards with nothing, c-bets multiway only with
strong hands, raises top pair top kicker or better, calls with top or middle pair and draws, folds bottom pair,
gutshots and air to a bet, double-barrels a solid pair or good draw, triple-barrels only top pair top kicker or
better, and value-bets the river after the betting paused.

Every random choice is seeded from the spot, so equal spots give equal answers and duplicate scoring stays exact.
"""

from __future__ import annotations

import math
import random
import zlib

from .cards import RANKS, evaluate
from .game import ALL_IN, CALL, FOLD, State

BIG_STREET = (0, 3, 4, 5)


def _expand(spec: str) -> frozenset[str]:
    return frozenset(spec.split())


PAIRS = _expand("AA KK QQ JJ TT 99 88 77 66 55 44 33 22")
# The cheat sheet's 9-player chart (top 15%): every pair, suited broadways, three suited connectors, six offsuit broadways.
NINE_MAX = PAIRS | _expand("AKs AQs AJs ATs KQs KJs KTs QJs QTs JTs T9s 98s 87s AKo AQo AJo KQo KJo QJo")
# Its 6-player chart (top 20%): adds the suited aces, K9s, K8s, Q9s, J9s and ATo.
SIX_MAX = NINE_MAX | _expand("A9s A8s A7s A6s A5s A4s A3s A2s K9s K8s Q9s J9s ATo")
# Position tiers (cheat sheet and blackrain79.com: fewer hands early and in the blinds, more in the cutoff and on the
# button; pokernews.com low-stakes chart: UTG 77+ AJs+ AQo+, button any pair, suited ace or king, suited connectors and
# all broadways). These are guides, the trainer learns its own play against them.
EARLY = _expand("AA KK QQ JJ TT 99 88 77 66 AKs AQs AJs ATs KQs KJs QJs JTs AKo AQo AJo KQo")  # about 10%
MIDDLE = NINE_MAX  # about 15%
CUTOFF = SIX_MAX  # about 20%
BUTTON = SIX_MAX | _expand("K7s K6s K5s K4s K3s K2s Q8s J8s T8s 97s 76s 65s 54s KTo QTo JTo A9o A8o")  # about 28%
PREMIUM = _expand("AA KK QQ JJ TT AKs AKo AQs AQo")  # re-raised when someone has raised
VS_EARLY_THREEBET = _expand("AA KK AKs AKo")  # an early-position raise is strong: flat even most premiums
LIGHT_THREEBET = _expand("99 88 77 AJs ATs A9s KQs JTs")  # added against a cutoff, button or small-blind raise
FLAT = _expand("TT 99 88 77 66 55 44 33 22 AJs AJo ATs ATo KQs KQo KJs KJo QJs QJo JTs T9s 98s 87s") | _expand("JJ QQ AQs AQo")
BIG_RAISE_FLAT = _expand("QQ JJ TT 99 88 77 AQs AQo AJs KQs")  # flats left against a raise above BIG_RAISE_BB
BIG_RAISE_BB = 4.5
CALL_THREEBET = _expand("QQ JJ AKs AKo AQs")
FOUR_BET = _expand("AA KK")

STRONG = ("monster", "tptk")
PAIRED = ("monster", "tptk", "top", "middle", "weak")


def hand_label(hole: tuple[int, int]) -> str:
    """Chart label of two hole cards: ``"AA"``, ``"AKs"``, ``"T9o"``."""
    a, b = sorted(hole, reverse=True)
    hi, lo = a >> 2, b >> 2
    if hi == lo:
        return RANKS[hi] * 2
    return RANKS[hi] + RANKS[lo] + ("s" if (a & 3) == (b & 3) else "o")


def open_range(players: int, seat: int) -> frozenset[str]:
    """The chart for a raise first in at ``seat`` (0 button, 1 small blind, 2 big blind, 3.. early to cutoff)."""
    if seat == 0:
        return BUTTON
    if players >= 4 and seat == players - 1:
        return CUTOFF
    if seat in (1, 2):
        return MIDDLE  # the blinds play out of position: tighter than the late seats
    early_seats = max(players - 5, 1) if players >= 6 else 0  # 9-max: UTG to UTG+2, 6-max: UTG
    return EARLY if seat - 3 < early_seats else MIDDLE


def seat_kind(players: int, seat: int) -> str:
    """``"late"`` (cutoff, button, small blind), ``"early"`` (the first seats at 6 or more) or ``"middle"``."""
    if seat in (0, 1) or (players >= 4 and seat == players - 1):
        return "late"
    if seat == 2:
        return "middle"
    return "early" if players >= 6 and seat <= players - 3 else "middle"


# -- replaying the history ----------------------------------------------------------------------------------
def street_raisers(state: State) -> list[list[int]]:
    """For each street so far, the seats that bet or raised on it, in order."""
    replay = State(state.deal, state.cfg)
    out: list[list[int]] = [[]]
    for action in state.history:
        if action == "/":
            out.append([])
            continue
        if action not in (FOLD, CALL):
            out[-1].append(replay.to_move)
        replay = replay.apply(action)
    return out


# -- hand reading ---------------------------------------------------------------------------------------------
def _board_category(board: tuple[int, ...]) -> int:
    if len(board) >= 5:
        return evaluate(board) >> 20
    counts = sorted((sum(1 for c in board if c >> 2 == r) for r in range(13)), reverse=True)
    return 3 if counts[0] >= 3 else 2 if counts[0] == 2 and counts[1] == 2 else 1 if counts[0] == 2 else 0


def _pair_strength(hole: tuple[int, int], board: tuple[int, ...]) -> str | None:
    """Strength of the best pair that uses a hole card, or ``None``."""
    board_ranks = sorted({c >> 2 for c in board}, reverse=True)
    h1, h2 = sorted((c >> 2 for c in hole), reverse=True)
    if h1 == h2:
        if h1 > board_ranks[0]:
            return "tptk"  # an overpair plays like top pair top kicker
        return "middle" if len(board_ranks) > 1 and h1 > board_ranks[1] else "weak"
    for mine, kicker in ((h1, h2), (h2, h1)):
        if mine in board_ranks:
            place = board_ranks.index(mine)
            if place == 0:
                return "tptk" if kicker >= 10 else "top"  # queen or better kicker
            return "middle" if place == 1 else "weak"
    return None


def _draw(hole: tuple[int, int], board: tuple[int, ...]) -> str | None:
    """``"flush"``, ``"oesd"`` or ``"gutshot"`` for a draw that needs a hole card, before the river."""
    if len(board) >= 5:
        return None
    cards = hole + board
    for suit in range(4):
        if sum(1 for c in cards if c & 3 == suit) >= 4 and any(c & 3 == suit for c in hole):
            return "flush"
    def windows(cs: tuple[int, ...]) -> tuple[bool, bool]:
        present = [any(c >> 2 == r for c in cs) for r in range(13)]
        line = [present[12]] + present  # index 0 is the ace playing low
        oesd = any(all(line[i:i + 4]) for i in range(1, 10))  # four in a row with a card free on both ends
        gut = any(sum(line[i:i + 5]) >= 4 for i in range(10))
        return oesd, gut
    both_oesd, both_gut = windows(cards)
    board_oesd, board_gut = windows(board)
    if both_oesd and not board_oesd:
        return "oesd"
    if both_gut and not board_gut:
        return "gutshot"
    return None


def strength(hole: tuple[int, int], board: tuple[int, ...]) -> str:
    """``monster`` (two pair or better that uses the hole cards), ``tptk``, ``top``, ``middle``, ``weak``,
    ``flush`` / ``oesd`` / ``gutshot`` (draws), ``high`` (ace, king or queen high) or ``air``."""
    made = evaluate(hole + board) >> 20
    board_made = _board_category(board)
    if made > board_made and made >= 2 and not (made == 2 and board_made == 1):
        return "monster"
    pair = _pair_strength(hole, board)
    if pair is not None:
        return pair
    draw = _draw(hole, board)
    if draw is not None:
        return draw
    return "high" if max(c >> 2 for c in hole) >= 10 else "air"


def wet(board: tuple[int, ...]) -> bool:
    """Coordinated: three of a suit, three ranks inside five, or a two-tone board with two close ranks."""
    flop = board[:3]
    suits = max(sum(1 for c in flop if c & 3 == s) for s in range(4))
    ranks = sorted({c >> 2 for c in flop})
    low = ranks + [-1] if 12 in ranks else ranks  # the ace also plays low
    if suits >= 3:
        return True
    if any(sum(1 for r in low if lo <= r <= lo + 4) >= 3 for lo in range(-1, 9)):
        return True
    return suits == 2 and any(0 < b - a <= 2 for a in ranks for b in ranks)


# -- sizing -----------------------------------------------------------------------------------------------------
def _raise_to(state: State, wanted: float) -> str:
    """The abstract raise closest by ratio to a street total of ``wanted`` chips (all-in when it is the only one)."""
    targets = [(label, to) for label, to in state.raise_targets() if label != ALL_IN]
    if targets:
        return min(targets, key=lambda t: abs(math.log(max(t[1], 1) / max(wanted, 1))))[0]
    return ALL_IN if ALL_IN in state.legal_actions() else CALL


def _bet(state: State, frac: float) -> str:
    to_call = state.top - state.bets[state.to_move]
    return _raise_to(state, state.top + frac * (state.pot + to_call))


def _fold(state: State) -> str:
    return FOLD if FOLD in state.legal_actions() else CALL


class BlackRainTag:
    """The cheat sheet's tight-aggressive regular. ``choose(state, player)`` is the policy."""

    name = "tag"
    flat_stack_share = 0.1  # the most of the starting stack it flat-calls a single raise with

    def __init__(self, seed: int = 0, bluff_dry: float = 0.33, scare_barrel: float = 0.3) -> None:
        self.seed, self.bluff_dry, self.scare_barrel = seed, bluff_dry, scare_barrel

    # -- ranges (the other styles in ``styles.py`` override these) ---------------------------------------
    def open_range(self, players: int, seat: int) -> frozenset[str]:
        return open_range(players, seat)

    def unopened_other(self, state: State, label: str, to_call: int) -> str:
        """A hand outside the opening range when nobody has raised: check the big blind, fold the rest."""
        return CALL if to_call == 0 else _fold(state)

    def threebet_range(self, opener_kind: str) -> frozenset[str]:
        if opener_kind == "early":
            return VS_EARLY_THREEBET
        return PREMIUM | LIGHT_THREEBET if opener_kind == "late" else PREMIUM

    def flat_range(self, big_raise: bool) -> frozenset[str]:
        return BIG_RAISE_FLAT if big_raise else FLAT

    def _rng(self, state: State, player: int) -> random.Random:
        board = state.deal.board[: BIG_STREET[state.street]]
        return random.Random(zlib.crc32(f"{self.seed}|{player}|{state.deal.hole[player]}|{board}|{state.history}".encode()))

    def choose(self, state: State, player: int) -> str:
        actions = state.legal_actions()
        if len(actions) == 1:
            return actions[0]
        if state.street == 0:
            return self._preflop(state, player)
        return self._postflop(state, player)

    __call__ = choose

    # -- preflop --------------------------------------------------------------------------------------------
    def _preflop(self, state: State, player: int) -> str:
        cfg = state.cfg
        bb = cfg.big_blind
        label = hand_label(state.deal.hole[player])
        to_call = state.top - state.bets[player]
        if state.raises == 0:
            limpers = state.history.count(CALL)
            if label in self.open_range(cfg.players, player):
                return _raise_to(state, 3 * bb + limpers * bb)
            return self.unopened_other(state, label, to_call)
        raisers = street_raisers(state)[0]
        if state.raises == 1:
            opener = raisers[0]
            first = next(i for i, a in enumerate(state.history) if a not in (FOLD, CALL))
            callers = state.history[first + 1:].count(CALL)
            if label in self.threebet_range(seat_kind(cfg.players, opener)):
                return _raise_to(state, 3 * state.top + callers * state.top)
            if label in self.flat_range(state.top > BIG_RAISE_BB * bb) and to_call <= self.flat_stack_share * cfg.stack:
                return CALL
            return _fold(state)
        remaining = cfg.stack - state.invested[player]
        if label in FOUR_BET:
            return ALL_IN if ALL_IN in state.legal_actions() and state.raises >= 3 else _raise_to(state, 2.3 * state.top)
        if state.raises == 2 and label in CALL_THREEBET and to_call <= 0.15 * remaining:
            return CALL
        if state.raises >= 3 and label in ("QQ", "AKs", "AKo") and to_call <= 0.3 * remaining:
            return CALL
        return _fold(state)

    # -- postflop -------------------------------------------------------------------------------------------
    def _postflop(self, state: State, player: int) -> str:
        hole = state.deal.hole[player]
        board = state.deal.board[: BIG_STREET[state.street]]
        hand = strength(hole, board)
        to_call = state.top - state.bets[player]
        opponents = state.live_opponents(player)
        raisers = street_raisers(state)
        rng = self._rng(state, player)
        if to_call > 0:
            return self._facing(state, player, hand, to_call)
        preflop_lead = bool(raisers[0]) and raisers[0][-1] == player
        last_street = raisers[state.street - 1]
        led_last = bool(last_street) and last_street[-1] == player  # bet or raised the last street and was called
        paused = any(not raisers[s] for s in range(1, state.street))  # a street checked through after the flop
        draw = hand in ("flush", "oesd")
        if state.street == 1:
            if preflop_lead:
                if opponents == 1:
                    if hand in PAIRED or hand in ("flush", "oesd", "gutshot"):
                        return _bet(state, 0.5)
                    if hand == "high" and not wet(board):
                        return _bet(state, 0.5)
                    if hand in ("high", "air") and not wet(board) and rng.random() < self.bluff_dry:
                        return _bet(state, 0.5)
                    return CALL
                return _bet(state, 0.5) if hand in ("monster", "tptk", "top") or draw else CALL
            return _bet(state, 0.5) if hand in ("monster", "tptk", "top") else CALL
        if state.street == 2:
            if led_last:
                if hand in STRONG:
                    return _bet(state, 1.0)  # big hand, big bet
                if hand in ("top", "middle") or draw:
                    return _bet(state, 0.5)
                turn = board[3] >> 2
                scare = turn >= 11 and turn > max(c >> 2 for c in board[:3]) and not wet(board[:3])
                if scare and opponents == 1 and rng.random() < self.scare_barrel:
                    return _bet(state, 0.5)
                return CALL
            return _bet(state, 0.5) if hand in ("monster", "tptk", "top") else CALL
        # river
        if led_last and not paused:
            return _bet(state, 1.0) if hand in STRONG else CALL  # a triple barrel only with top pair top kicker or better
        if hand in ("monster", "tptk", "top"):
            return _bet(state, 1.0 if hand in STRONG else 0.75)
        if hand == "middle" and (paused or not led_last):
            return _bet(state, 0.5)  # the hand is under-represented after a check-through: get paid
        return CALL

    def _facing(self, state: State, player: int, hand: str, to_call: int) -> str:
        remaining = state.cfg.stack - state.invested[player]
        frac = to_call / max(state.pot, 1)
        needed = to_call / (state.pot + to_call)
        reraised = state.raises >= 2
        can_raise = any(a not in (FOLD, CALL) for a in state.legal_actions())
        if to_call >= remaining or reraised:
            if hand == "monster":
                return ALL_IN if ALL_IN in state.legal_actions() else CALL
            if hand == "tptk" and needed <= 0.35:
                return CALL
            return _fold(state)
        if state.street == 1:
            if hand in STRONG:
                return _raise_to(state, 3 * state.top) if can_raise else CALL  # fast-play: build the pot now
            if hand in ("top", "middle", "flush", "oesd"):
                return CALL
            return _fold(state)
        if state.street == 2:
            if hand == "monster":
                return _raise_to(state, 3 * state.top) if can_raise else CALL
            if hand in ("tptk", "top"):
                return CALL
            if hand == "middle" and frac <= 0.6:
                return CALL
            if hand in ("flush", "oesd") and needed <= 0.25:
                return CALL
            return _fold(state)
        if hand == "monster":
            return _raise_to(state, 3 * state.top) if can_raise else CALL
        if hand == "tptk" or (hand == "top" and frac <= 0.75) or (hand == "middle" and frac <= 0.5):
            return CALL
        return _fold(state)


def blackrain_tag(seed: int = 0) -> BlackRainTag:
    return BlackRainTag(seed)
