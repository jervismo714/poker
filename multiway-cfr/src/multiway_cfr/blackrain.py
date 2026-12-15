"""A tight-aggressive regular built from the BlackRain79 low-stakes cheat sheet, as ``policy(state, player) -> action``.

It is a training and scoring opponent, not advice: the exploit trainer can play a share of its hands against a table
of these (``--tag-share``) and score the bot at such a table, so the bot also learns to beat a solid regular and
not only the advisor's rules + EV model. ``styles.py`` builds a loose-aggressive player, a nit and a calling station
on the same class by changing the numbers below.

Version 3 (see docs/blackrain-tag.md) aims at the numbers a sound regular shows in a tracker, at 9 players and at 3:

- Preflop every range is a share of all hands, best first (``ORDER``), by how many players are left to act behind:
  at 9 players about 11% under the gun, 19% in the hijack, 26% in the cutoff, 43% on the button and 40% in the small
  blind (folded to them); at 3 players the button and the small blind are the only openers. Against one raise it
  re-raises and defends by the opener's seat and its own (the big blind defends about 45% of hands against the
  button), less against a bigger raise or with callers in. An opener facing a re-raise continues with about 40% of
  the hands it opened, re-raising the top tenth of them.
- After the flop it c-bets about two thirds of flops heads-up, fewer multiway; folds about 45% to a c-bet (air and
  most weak hands, floating some overcards and gutshots); barrels the turn with value, draws and some air; bets when
  checked to after the flop checks through; bluffs some rivers; and folds weak pairs to big turn and river bets but
  catches some bluffs heads-up. That puts its went-to-showdown share near 30% instead of the 40-50% of version 2.

Every random choice is seeded from the spot, so equal spots give equal answers and duplicate scoring stays exact.
"""

from __future__ import annotations

import math
import random
import zlib
from functools import lru_cache

from .cards import RANKS, evaluate
from .game import ALL_IN, CALL, FOLD, State

BIG_STREET = (0, 3, 4, 5)
VERSION = 3  # 3: tracker-realistic ranges and postflop folds for every rule style (styles.py too); scores differ from 2


def _expand(spec: str) -> frozenset[str]:
    return frozenset(spec.split())


PAIRS = _expand("AA KK QQ JJ TT 99 88 77 66 55 44 33 22")
# The cheat sheet's 9-player chart (top 15%): every pair, suited broadways, three suited connectors, six offsuit broadways.
NINE_MAX = PAIRS | _expand("AKs AQs AJs ATs KQs KJs KTs QJs QTs JTs T9s 98s 87s AKo AQo AJo KQo KJo QJo")
# Its 6-player chart (top 20%): adds the suited aces, K9s, K8s, Q9s, J9s and ATo.
SIX_MAX = NINE_MAX | _expand("A9s A8s A7s A6s A5s A4s A3s A2s K9s K8s Q9s J9s ATo")
# Version 1's position tiers, kept for reference and the calling station's limping range.
EARLY = _expand("AA KK QQ JJ TT 99 88 77 66 AKs AQs AJs ATs KQs KJs QJs JTs AKo AQo AJo KQo")  # about 10%
MIDDLE = NINE_MAX  # about 15%
CUTOFF = SIX_MAX  # about 20%
BUTTON = SIX_MAX | _expand("K7s K6s K5s K4s K3s K2s Q8s J8s T8s 97s 76s 65s 54s KTo QTo JTo A9o A8o")  # about 28%
PREMIUM = _expand("AA KK QQ JJ TT AKs AKo AQs AQo")
CALL_THREEBET = _expand("QQ JJ AKs AKo AQs")  # a caller facing a re-raise behind it
FOUR_BET = _expand("AA KK")

# Every starting hand, best first: heads-up equity against a random hand (30,000 boards each), with suited hands
# and connectors moved up a little because they play better after the flop. ``top(share)`` cuts it.
ORDER = tuple((
    "AA KK QQ JJ TT 99 AKs AQs 88 AJs KQs AKo ATs KJs 77 AQo A9s KTs A8s QJs A7s QTs AJo 66 KQo ATo K9s A6s A5s KJo "
    "A4s JTs A3s K8s A9o K7s Q9s 55 A2s KTo QJo K6s A8o J9s A7o K5s Q8s QTo K9o A5o A6o T9s K4s J8s Q7s T8s 44 JTo "
    "A4o K3s Q6s K8o A3o K2s Q9o K7o Q5s 98s A2o K6o Q4s J9o J7s Q8o 33 Q3s K5o J6s T7s Q2s 97s T9o K4o J5s 87s Q6o "
    "K3o Q7o J4s T6s J8o 22 J3s T8o K2o Q5o 96s J7o 86s Q4o T5s J2s 98o T4s 76s 95s Q3o T3s T7o J6o T2s J5o 97o 65s "
    "85s Q2o 87o 94s 75s J4o 93s T6o 54s J3o 84s 92s T5o 86o 96o 74s J2o 64s 76o T4o 83s T3o 95o 82s 63s 73s 43s 53s "
    "T2o 85o 65o 75o 72s 52s 94o 62s 84o 93o 42s 32s 54o 92o 64o 74o 83o 82o 73o 43o 53o 63o 72o 52o 62o 32o 42o"
).split())


def _combos(label: str) -> int:
    return 6 if len(label) == 2 else 4 if label.endswith("s") else 12


def top(share: float) -> frozenset[str]:
    """The best ``share`` of all 1,326 starting hands by ``ORDER``."""
    return _top(round(share, 4))


@lru_cache(maxsize=None)
def _top(share: float) -> frozenset[str]:
    out, count = [], 0
    for label in ORDER:
        if count >= share * 1326:
            break
        out.append(label)
        count += _combos(label)
    return frozenset(out)


# -- preflop shares --------------------------------------------------------------------------------------------
# Players left to act behind a seat that is folded to: 1 small blind, 2 button, 3 cutoff, 4 hijack, 5 lojack,
# 6-8 the early seats at 9 players. Opener groups for the defence tables follow the same count.
def behind(players: int, seat: int) -> int:
    return players - seat + 2 if seat >= 3 else (2, 1, 0)[seat]


def opener_group(players: int, seat: int) -> str:
    b = behind(players, seat)
    return {1: "sb", 2: "btn", 3: "co"}.get(b, "mid" if b <= 5 else "early")


# Open-raise share by players behind (folded to): sound low-stakes 9-max and short-handed charts.
TAG_OPEN = {1: 0.44, 2: 0.46, 3: 0.26, 4: 0.19, 5: 0.15, 6: 0.13, 7: 0.12, 8: 0.11}
# At 8 or 9 seats the cutoff opens tighter: 23% stops at QTo, so K9o and A5o fold there (v1 and v2 folded K9o;
# 26% opened it). Short-handed cutoffs and the big blind's raise over limpers keep TAG_OPEN.
FULL_RING = 8
TAG_FULL_RING_OPEN = {3: 0.23}
# Re-raise share and total defence (call or re-raise) against one raise of about 2.5bb with nobody in between,
# by the opener's group, for a player in position ("ip"), in the small blind and in the big blind.
TAG_THREEBET = {"ip": {"early": 0.035, "mid": 0.055, "co": 0.085},
                "sb": {"early": 0.04, "mid": 0.06, "co": 0.10, "btn": 0.13},
                "bb": {"early": 0.04, "mid": 0.06, "co": 0.10, "btn": 0.13, "sb": 0.15}}
TAG_DEFEND = {"ip": {"early": 0.075, "mid": 0.095, "co": 0.13},
              "sb": {"early": 0.045, "mid": 0.06, "co": 0.10, "btn": 0.17},
              "bb": {"early": 0.21, "mid": 0.26, "co": 0.38, "btn": 0.54, "sb": 0.62}}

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
    """The regular's raise-first-in range at ``seat`` (0 button, 1 small blind, 3.. early to cutoff)."""
    return BlackRainTag().open_range(players, seat)


# -- replaying the history ----------------------------------------------------------------------------------
_RAISERS: dict[tuple, tuple] = {}
_STRENGTH: dict[tuple, str] = {}
_MEMO_LIMIT = 300_000


def street_raisers(state: State) -> list[list[int]]:
    """For each street so far, the seats that bet or raised on it, in order (remembered per history: the betting
    never depends on the cards)."""
    key = (state.cfg, state.history)
    found = _RAISERS.get(key)
    if found is None:
        if len(_RAISERS) >= _MEMO_LIMIT:
            _RAISERS.clear()
        found = _RAISERS[key] = tuple(tuple(street) for street in _street_raisers(state))
    return [list(street) for street in found]


def _street_raisers(state: State) -> list[list[int]]:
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


# 15 Dec review, fix 8 (off: the TAG base, RealPool and the bots that use them play as trained): on a five-card board
# that already holds a straight or better, the category test below never calls a hand a monster even when the hole
# cards make a better hand of that category (AsKd on 2s4s5s8s9s, the nut flush, reads "high"). With this on, such a
# hand is a monster when the hole cards beat the board's own five cards.
MONSTER_ON_BOARD = False


def strength(hole: tuple[int, int], board: tuple[int, ...]) -> str:
    """``_strength``, remembered per hand and board."""
    key = (hole, board, MONSTER_ON_BOARD)
    found = _STRENGTH.get(key)
    if found is None:
        if len(_STRENGTH) >= _MEMO_LIMIT:
            _STRENGTH.clear()
        found = _STRENGTH[key] = _strength(hole, board)
    return found


def _strength(hole: tuple[int, int], board: tuple[int, ...]) -> str:
    """``monster`` (two pair or better that uses the hole cards), ``tptk``, ``top``, ``middle``, ``weak``,
    ``flush`` / ``oesd`` / ``gutshot`` (draws), ``high`` (ace, king or queen high) or ``air``."""
    made = evaluate(hole + board) >> 20
    board_made = _board_category(board)
    if made > board_made and made >= 2 and not (made == 2 and board_made == 1):
        return "monster"
    if (MONSTER_ON_BOARD and len(board) == 5 and made == board_made and made in (4, 5, 6, 8)
            and evaluate(hole + board) > evaluate(board)):
        return "monster"  # a better straight, flush, full house or straight flush than the board's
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


def _can_raise(state: State) -> bool:
    return any(a not in (FOLD, CALL) for a in state.legal_actions())


VALUE = ("monster", "tptk", "top")
DRAW = ("flush", "oesd")
NOTHING = ("gutshot", "high", "air")


class BlackRainTag:
    """The cheat sheet's tight-aggressive regular. ``choose(state, player)`` is the policy.

    The class attributes are its style; ``styles.py`` changes them for the other players."""

    name = "tag"
    open_share = TAG_OPEN
    full_ring_open = TAG_FULL_RING_OPEN  # overrides open_share at FULL_RING seats or more
    threebet_share = TAG_THREEBET
    defend_share = TAG_DEFEND
    iso_factor = 0.7  # raise over limpers with this share of the opening range
    squeeze_factor = 0.6  # re-raise share with callers already in
    caller_factor = 0.75  # defence share with callers already in (the big blind keeps its price)
    continue_share = 0.42  # an opener facing a re-raise continues with this share of its opening range
    four_bet_share = 0.10  # and re-raises this share of it (at least the top 2.5% of hands)
    flat_stack_share = 0.1  # the most of the starting stack it calls a single raise with
    # after the flop: chances to bet or call with a weak hand, so the tracker numbers come out like the style's
    cbet_air = (0.35, 0.12)  # c-bet heads-up with nothing: dry board, wet board
    cbet_high = (0.75, 0.4)  # with ace, king or queen high: dry board, wet board
    cbet_middle = 0.75  # second pair
    cbet_weak = 0.45  # bottom pair or a small pocket pair
    multiway_bluff = 0.08
    float_high = 0.5  # call a flop bet heads-up with overcards (at most a pot-sized bet)
    float_gutshot = 0.75
    call_weak_flop = 0.9  # bottom pair against a flop bet heads-up
    raise_draw = 0.3  # raise a flush or straight draw against a flop bet
    raise_air = 0.08  # bluff-raise a flop bet heads-up
    barrel_air = 0.25  # bet the turn again with nothing after a called c-bet (more on a scare card)
    probe = 0.25  # bet with nothing when checked to after a street checked through
    stab = 0.55  # bet with nothing when the player who bet the last street checks to us
    river_bluff = 0.25  # bet the river with nothing after betting the turn
    bluff_catch = 0.6  # call a turn or river bet heads-up with middle pair (weak pair: half as often on the river)

    def __init__(self, seed: int = 0, bluff_dry: float | None = None, scare_barrel: float = 0.3) -> None:
        self.seed, self.scare_barrel = seed, scare_barrel
        if bluff_dry is not None:
            self.cbet_air = (bluff_dry, min(self.cbet_air[1], bluff_dry))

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

    # -- ranges -------------------------------------------------------------------------------------------------
    def opening_share(self, players: int, seat: int) -> float:
        """Share of hands ``seat`` opens when folded to (before the limper adjustment)."""
        b = min(behind(players, seat), 8)
        return self.full_ring_open.get(b, self.open_share[b]) if players >= FULL_RING else self.open_share[b]

    def open_range(self, players: int, seat: int) -> frozenset[str]:
        """Raise first in, folded to ``seat``."""
        return top(self.opening_share(players, seat)) if seat != 2 else frozenset()

    def unopened_other(self, state: State, label: str, to_call: int) -> str:
        """A hand outside the raising range when nobody has raised: check the big blind, fold the rest."""
        return CALL if to_call == 0 else _fold(state)

    def defence(self, state: State, player: int, opener: int, callers: int) -> tuple[frozenset[str], frozenset[str]]:
        """``(re-raise, call)`` ranges against one raise from ``opener``."""
        cfg = state.cfg
        group = opener_group(cfg.players, opener)
        where = "bb" if player == 2 else "sb" if player == 1 else "ip"
        three = self.threebet_share[where].get(group, 0.0)
        defend = self.defend_share[where].get(group, 0.0)
        size = max(state.top / cfg.big_blind, 1.0)
        defend *= min(max(2.5 / size, 0.4), 1.15)
        if size > 5:
            three *= 0.6
        if callers:
            three *= self.squeeze_factor
            defend *= 1.0 if player == 2 else self.caller_factor
        three_range = top(three)
        return three_range, top(max(defend, three)) - three_range

    # -- preflop --------------------------------------------------------------------------------------------
    def _preflop(self, state: State, player: int) -> str:
        cfg = state.cfg
        bb = cfg.big_blind
        label = hand_label(state.deal.hole[player])
        to_call = state.top - state.bets[player]
        remaining = cfg.stack - state.invested[player]
        if state.raises == 0:
            limpers = state.history.count(CALL)
            if player == 2:  # the big blind with only limpers in front: raise them with about the cutoff's range
                chart = top(self.open_share[3] * self.iso_factor)
            else:
                share = self.opening_share(cfg.players, player)
                chart = top(share * (self.iso_factor if limpers else 1.0))
            if label in chart:
                return _raise_to(state, 3 * bb + limpers * bb)
            return self.unopened_other(state, label, to_call)
        raisers = street_raisers(state)[0]
        first = next(i for i, a in enumerate(state.history) if a not in (FOLD, CALL))
        if state.raises == 1:
            callers = state.history[first + 1:].count(CALL)
            three, call = self.defence(state, player, raisers[0], callers)
            if label in three:
                return _raise_to(state, 3 * state.top + callers * state.top)
            if label in call and to_call <= self.flat_stack_share * cfg.stack:
                return CALL
            return _fold(state)
        if state.raises == 2 and raisers[0] == player and len(raisers) == 2:
            # the big blind's first raise was over limpers, with the cutoff's range (it has no seat behind it to look up)
            share = self.open_share[3] * self.iso_factor if player == 2 else self.opening_share(cfg.players, player)
            share *= 0.7 if state.history.count(CALL) > state.history[:first].count(CALL) else 1.0  # a caller in too
            if label in top(max(share * self.four_bet_share, 0.025)):
                return _raise_to(state, 2.3 * state.top)
            if label in top(share * self.continue_share) and to_call <= 0.25 * remaining:
                return CALL
            return _fold(state)
        if label in FOUR_BET:
            return ALL_IN if ALL_IN in state.legal_actions() and state.raises >= 3 else _raise_to(state, 2.3 * state.top)
        if state.raises == 2 and label in CALL_THREEBET and to_call <= 0.15 * remaining:
            return CALL
        if state.raises >= 3 and label in ("QQ", "AKs", "AKo") and to_call <= 0.3 * remaining:
            return CALL
        return _fold(state)

    # -- postflop -------------------------------------------------------------------------------------------
    def _postflop(self, state: State, player: int) -> str:
        to_call = state.top - state.bets[player]
        hand = strength(state.deal.hole[player], state.deal.board[: BIG_STREET[state.street]])
        if to_call > 0:
            return self._facing(state, player, hand, to_call)
        board = state.deal.board[: BIG_STREET[state.street]]
        heads_up = state.live_opponents(player) == 1
        raisers = street_raisers(state)
        roll = self._rng(state, player).random()
        bet = lambda frac=0.5: _bet(state, frac)  # noqa: E731
        strong = hand in ("monster", "tptk")
        last = raisers[state.street - 1]
        led_last = bool(last) and last[-1] == player  # bet or raised the last street and was called
        checked_to = CALL in state.history.rsplit("/", 1)[-1]  # someone checked to us on this street
        if state.street == 1:
            if raisers[0] and raisers[0][-1] == player:  # the preflop raiser: c-bet
                if not heads_up:
                    if hand in VALUE or hand in DRAW:
                        return bet()
                    return bet() if roll < (0.35 if hand == "middle" else self.multiway_bluff) else CALL
                if hand in VALUE or hand in DRAW:
                    return bet(0.66 if strong and wet(board) else 0.5)
                w = wet(board)
                chance = {"middle": self.cbet_middle, "weak": self.cbet_weak, "high": self.cbet_high[w],
                          "gutshot": min(1.0, self.cbet_air[w] + 0.2)}.get(hand, self.cbet_air[w])
                return bet() if roll < chance else CALL
            if heads_up and checked_to:  # the preflop raiser checked: the pot is there to take
                if hand in VALUE or hand in DRAW or hand == "middle":
                    return bet()
                return bet() if roll < (0.5 if hand == "weak" else self.probe) else CALL
            return bet() if hand in VALUE and (hand != "top" or heads_up) else CALL  # leads only with value
        if state.street == 2:
            if led_last:
                if strong:
                    return bet(1.0)
                if not heads_up:
                    return bet() if hand == "top" or hand in DRAW else CALL
                if hand == "top" or hand in DRAW:
                    return bet()
                turn = board[3] >> 2
                scare = turn >= 11 and turn > max(c >> 2 for c in board[:3])
                chance = {"middle": 0.5, "weak": 0.2}.get(hand, self.barrel_air + (self.scare_barrel if scare else 0))
                return bet() if roll < chance else CALL
            if heads_up and (checked_to or not last):  # the bettor gave up, or the flop checked through
                if hand in VALUE or hand in DRAW or hand == "middle":
                    return bet()
                bluff = self.stab if last and checked_to else self.probe
                return bet() if roll < (max(bluff, 0.3) if hand == "weak" else bluff) else CALL
            return bet() if hand in VALUE and not heads_up else bet(0.66) if strong else CALL
        # river
        if strong:
            return bet(1.0)
        if hand == "top":
            return bet(0.5) if heads_up or not led_last else CALL
        if not heads_up:
            return CALL
        if hand == "middle":
            return bet(0.5) if (checked_to or not last) and roll < 0.5 else CALL  # thin value after a check
        bluff = (self.river_bluff if led_last else self.stab if last and checked_to
                 else self.probe if checked_to or not last else 0.0)
        if hand == "weak":
            bluff *= 0.3  # a weak pair has some showdown value
        return bet(0.75) if roll < bluff else CALL

    @staticmethod
    def _barreled(state: State) -> bool:
        """The player betting now also bet every earlier street after the flop, alone: a line that bluffs a lot."""
        raisers = street_raisers(state)
        bettors = [raisers[s] for s in range(1, state.street + 1)]
        return all(len(b) == 1 for b in bettors) and len({b[0] for b in bettors}) == 1

    def _facing(self, state: State, player: int, hand: str, to_call: int) -> str:
        remaining = state.cfg.stack - state.invested[player]
        needed = to_call / (state.pot + to_call)  # 0.25 against half the pot, 0.33 against the pot
        heads_up = state.live_opponents(player) == 1
        roll = self._rng(state, player).random()
        raise_ = lambda: _raise_to(state, 3 * state.top) if _can_raise(state) else CALL  # noqa: E731
        if to_call >= remaining or state.raises >= 2:  # all-in, or our bet was raised
            if hand == "monster":
                return ALL_IN if ALL_IN in state.legal_actions() else CALL
            if hand == "tptk" and needed <= 0.35:
                return CALL
            if hand in DRAW and state.street == 1 and needed <= 0.3:
                return CALL
            return _fold(state)
        if hand == "monster":
            return raise_() if roll < 0.7 else CALL
        if state.street == 1:
            if not heads_up:
                if hand in VALUE or hand in DRAW or (hand == "middle" and needed <= 0.2):
                    return CALL
                return _fold(state)
            if hand == "tptk":
                return raise_() if roll < 0.2 else CALL
            if hand == "top" or (hand == "middle" and (needed <= 0.3 or roll < 0.5)):
                return CALL
            if hand in DRAW:
                return raise_() if roll < self.raise_draw else CALL
            small = needed <= 0.34
            chance = {"weak": self.call_weak_flop, "gutshot": self.float_gutshot, "high": self.float_high}.get(hand, 0.0)
            if small and roll < chance:
                return CALL
            if hand == "air" and roll > 1 - self.raise_air:
                return raise_()
            return _fold(state)
        if state.street == 2:
            if hand in ("tptk", "top"):
                return CALL if heads_up or needed <= 0.3 else _fold(state)
            if hand == "middle" and heads_up and (needed <= 0.3 or roll < self.bluff_catch / 2):
                return CALL
            if hand in DRAW and needed <= (0.3 if heads_up else 0.25):
                return CALL
            if hand == "weak" and heads_up and needed <= 0.26 and (roll < self.bluff_catch or self._barreled(state)):
                return CALL
            return _fold(state)
        if hand == "tptk" or (hand == "top" and needed <= (0.34 if heads_up else 0.26)):
            return CALL
        if heads_up and needed <= 0.34:
            catch = min(1.0, self.bluff_catch * (1.6 if self._barreled(state) else 1.0))  # three bets alone bluff often
            chance = {"top": 0.6, "middle": catch, "weak": catch * 0.5}.get(hand, 0.0)
            if roll < chance:
                return CALL
        return _fold(state)


def blackrain_tag(seed: int = 0) -> BlackRainTag:
    return BlackRainTag(seed)
