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

Steals and the blinds (version 2, since the charts above are for full tables): folded round to it, it raises about
40% on the button and 45% in the small blind; the big blind defends about 55% against a small-blind raise, 42%
against the button and 28% against the cutoff, and re-raises about 12% against a steal; a stealer that is re-raised
calls the top 18-20% of hands (10% from the cutoff) and 4-bets the top 3.5%. Heads-up after the flop it calls a
small bet with bottom pair, a gutshot or overcards, semi-bluff raises a draw now and then, stabs when the player who
bet the last street checks, and calls a half-pot turn and river with weaker pairs. Without these a bot that raises
every hand and bets the flop once beat it by about +100 bb/100 at a 3-player table (see docs/blackrain-tag.md).

Every random choice is seeded from the spot, so equal spots give equal answers and duplicate scoring stays exact.
"""

from __future__ import annotations

import math
import random
import zlib

from .cards import RANKS, evaluate
from .game import ALL_IN, CALL, FOLD, State

BIG_STREET = (0, 3, 4, 5)
VERSION = 2  # 2: steals and defends the blinds like a regular at every table size; scores against 1 and 2 differ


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
    out, count = [], 0
    for label in ORDER:
        if count >= share * 1326:
            break
        out.append(label)
        count += _combos(label)
    return frozenset(out)


# Steals and blind play: the spots a short table is made of. Folded round to the button or the small blind, a sound
# regular raises far more than the 9-player charts above, and the blinds defend a late raise wide instead of
# folding it to anyone who raises every hand.
BUTTON_STEAL = BUTTON | top(0.40)  # folded to the button: about 40%
SB_STEAL = top(0.45)  # folded to the small blind, only the big blind left: about 45%
STEAL_THREEBET = PREMIUM | LIGHT_THREEBET | top(0.12)  # re-raise a button or small-blind raise: about 12%
CUTOFF_THREEBET = PREMIUM | LIGHT_THREEBET
BB_DEFEND = {"sb": top(0.55), "button": top(0.42), "cutoff": top(0.28)}  # the big blind calls or re-raises these
SB_DEFEND = {"button": top(0.18), "cutoff": top(0.12)}  # out of position against two players: re-raise or fold, mostly
FOUR_BET_WIDE = top(0.035)  # against a re-raise of a steal: AA-QQ, AK and the like
STEAL_CONTINUE = {"button": top(0.18), "sb": top(0.20), "cutoff": top(0.10)}  # call a re-raise of a steal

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
    steals = True  # steal and defend the blinds wide, call re-raises of a steal, float small flop bets, stab when checked to
    stab = (0.5, 0.35)  # how often it bets ace high or air when a bettor checks to it on the turn, on the river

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
            chart = self.open_range(cfg.players, player)
            if self.steals and limpers == 0 and player in (0, 1):
                chart = BUTTON_STEAL if player == 0 else SB_STEAL  # folded round to the button or small blind
            if label in chart:
                return _raise_to(state, 3 * bb + limpers * bb)
            return self.unopened_other(state, label, to_call)
        raisers = street_raisers(state)[0]
        first = next(i for i, a in enumerate(state.history) if a not in (FOLD, CALL))
        callers = state.history[first + 1:].count(CALL)
        if self.steals and callers == 0:
            line = self._steal_spot(state, player, label, raisers, to_call)
            if line is not None:
                return line
        if state.raises == 1:
            opener = raisers[0]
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

    def _steal_spot(self, state: State, player: int, label: str, raisers: list[int], to_call: int) -> str | None:
        """A blind facing a steal, or the stealer facing one re-raise: the wide lines. ``None`` elsewhere."""
        cfg = state.cfg
        opener = raisers[0]
        kind = ("button" if opener == 0 else "sb" if opener == 1 else
                "cutoff" if cfg.players >= 4 and opener == cfg.players - 1 else None)
        if kind is None:
            return None
        if state.raises == 1 and player in (1, 2) and state.top <= BIG_RAISE_BB * cfg.big_blind:
            if label in (CUTOFF_THREEBET if kind == "cutoff" else STEAL_THREEBET):
                return _raise_to(state, 3 * state.top)
            defend = (BB_DEFEND if player == 2 else SB_DEFEND).get(kind, frozenset())
            if label in defend and to_call <= self.flat_stack_share * cfg.stack:
                return CALL
            return _fold(state)
        if state.raises == 2 and len(raisers) == 2 and player == opener:
            remaining = cfg.stack - state.invested[player]
            if label in FOUR_BET_WIDE:
                return _raise_to(state, 2.3 * state.top)
            if label in STEAL_CONTINUE[kind] and to_call <= 0.2 * remaining:
                return CALL
            return _fold(state)
        return None

    @staticmethod
    def _barreled(state: State) -> bool:
        """The same player bet the flop, the turn and now the river: a line that bluffs a lot."""
        raisers = street_raisers(state)
        return all(len(raisers[s]) == 1 for s in (1, 2, 3)) and raisers[1][0] == raisers[2][0] == raisers[3][0]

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
        checked_to = CALL in state.history.rsplit("/", 1)[-1]
        if (self.steals and opponents == 1 and state.street >= 2 and last_street and not led_last and checked_to
                and hand not in ("monster", "tptk", "top")):
            # the player who bet the last street checks this one: the pot is there to take
            if hand in ("middle", "weak", "flush", "oesd", "gutshot") or rng.random() < self.stab[state.street - 2]:
                return _bet(state, 0.5)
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
            heads_up = state.live_opponents(player) == 1
            if hand in ("flush", "oesd") and self.steals and heads_up and can_raise \
                    and self._rng(state, player).random() < 0.3:
                return _raise_to(state, 3 * state.top)  # semi-bluff a draw now and then
            if hand in ("top", "middle", "flush", "oesd"):
                return CALL
            if self.steals and heads_up and frac <= 0.75 and hand in ("weak", "gutshot", "high"):
                return CALL  # a small bet heads-up: float bottom pair, gutshots and overcards a street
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
            if self.steals and hand == "weak" and frac <= 0.6 and state.live_opponents(player) == 1:
                return CALL  # heads-up against a half-pot barrel, bottom pair is still often best
            return _fold(state)
        if hand == "monster":
            return _raise_to(state, 3 * state.top) if can_raise else CALL
        if hand == "tptk" or (hand == "top" and frac <= 0.75) or (hand == "middle" and frac <= 0.5):
            return CALL
        if self.steals and frac <= 0.6 and state.live_opponents(player) == 1 and (
                hand == "middle" or (hand == "weak" and self._barreled(state))):
            return CALL  # catch bluffs heads-up: a player who bets every street is bluffing often
        return _fold(state)


def blackrain_tag(seed: int = 0) -> BlackRainTag:
    return BlackRainTag(seed)
