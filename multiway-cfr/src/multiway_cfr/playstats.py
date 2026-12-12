"""How a bot plays, in the usual tracker numbers: VPIP and PFR by position, 3-bet, c-bet, went to showdown and
won at showdown, and the share of hands that won chips. Offline only: the bot plays simulated deals against rule bots, one seat per deal in turn.

The numbers make leaks visible per scored version (a bot that raises preflop and never c-bets, or never 3-bets),
next to the bb/100 scores that only say how much it wins.
"""

from __future__ import annotations

import random
from collections import Counter

from .blackrain import street_raisers
from .bots import Policy
from .evaluate import final_utilities
from .game import CALL, FOLD, Config, Deal, State


def position(players: int, seat: int) -> str:
    """Seat name counted from the button: BTN, SB, BB, then UTG, UTG+1, ... , LJ, HJ, CO."""
    if seat == 0:
        return "BTN"
    if seat in (1, 2):
        return ("SB", "BB")[seat - 1]
    late = ["CO", "HJ", "LJ"][: max(players - 4, 0)]
    from_end = players - seat  # 1 is the cutoff
    if from_end <= len(late) and players >= 4:
        return late[from_end - 1]
    early = seat - 3
    return "UTG" if early == 0 else f"UTG+{early}"


def _pct(made: int, chances: int) -> float | None:
    return round(100 * made / chances, 1) if chances else None


def observe(bot: Policy, others: Policy, cfg: Config, deals: int, seed: int = 4242, equity_samples: int = 0) -> dict:
    """Play ``deals`` deals with ``bot`` in seat ``i % players`` and ``others`` everywhere else, and count."""
    rng = random.Random(seed)
    count: Counter[str] = Counter()
    by_pos: dict[str, Counter[str]] = {}
    for i in range(deals):
        seat = i % cfg.players
        pos = by_pos.setdefault(position(cfg.players, seat), Counter())
        state = State(Deal.random(rng, cfg.players), cfg)
        vpip = pfr = saw_flop = False
        cbet_open = None  # None until the bot's first flop decision as the preflop raiser
        while not state.is_terminal():
            p = state.to_move
            action = (bot if p == seat else others)(state, p)
            if p == seat and len(state.legal_actions()) > 1:
                to_call = state.top - state.bets[p]
                aggressive = action not in (FOLD, CALL)
                if state.street == 0:
                    vpip |= aggressive or (action == CALL and to_call > 0)
                    pfr |= aggressive
                    if state.raises == 1:
                        count["threebet_chances"] += 1
                        count["threebets"] += aggressive
                    if state.raises == 2 and pfr:
                        count["facing_threebet"] += 1
                        count["fold_to_threebet"] += action == FOLD
                elif state.street == 1 and cbet_open is None:
                    raisers = street_raisers(state)
                    if raisers[0] and raisers[0][-1] == seat and not raisers[1] and to_call == 0:
                        cbet_open = aggressive
                        count["cbet_chances"] += 1
                        count["cbets"] += aggressive
                        count["cbet_chances_hu" if state.live_opponents(seat) == 1 else "cbet_chances_multi"] += 1
                        count["cbets_hu" if state.live_opponents(seat) == 1 else "cbets_multi"] += aggressive
                    else:
                        cbet_open = False
            state = state.apply(action)
            if state.street >= 1 and not (state.folded >> seat & 1):
                saw_flop = True
        pos["hands"] += 1
        pos["vpip"] += vpip
        pos["pfr"] += pfr
        count["hands"] += 1
        count["vpip"] += vpip
        count["pfr"] += pfr
        won = final_utilities(state, random.Random(i), equity_samples)[seat] > 0
        count["won"] += won
        if saw_flop:
            count["saw_flop"] += 1
            live = [q for q in range(cfg.players) if not state.folded >> q & 1]
            if seat in live and len(live) > 1:
                count["showdowns"] += 1
                count["showdown_wins"] += won
    return {
        "hands": deals,
        "vpip": _pct(count["vpip"], count["hands"]),
        "pfr": _pct(count["pfr"], count["hands"]),
        "won": _pct(count["won"], count["hands"]),  # hands that won chips, as poker apps count "won"
        "threebet": _pct(count["threebets"], count["threebet_chances"]),
        "fold_to_threebet": _pct(count["fold_to_threebet"], count["facing_threebet"]),
        "cbet": _pct(count["cbets"], count["cbet_chances"]),
        "cbet_hu": _pct(count["cbets_hu"], count["cbet_chances_hu"]),
        "cbet_multi": _pct(count["cbets_multi"], count["cbet_chances_multi"]),
        "cbet_chances": count["cbet_chances"],
        "wtsd": _pct(count["showdowns"], count["saw_flop"]),
        "wsd": _pct(count["showdown_wins"], count["showdowns"]),
        "by_position": {name: {"hands": c["hands"], "vpip": _pct(c["vpip"], c["hands"]), "pfr": _pct(c["pfr"], c["hands"])}
                        for name, c in by_pos.items()},
    }


def line(stats: dict) -> str:
    """One readable line: ``VPIP 24 / PFR 18 · 3-bet 6% · c-bet 55% (HU 62%) · WTSD 28% · W$SD 52%``."""
    def f(key: str) -> str:
        v = stats.get(key)
        return "-" if v is None else f"{v:.0f}"
    return (f"VPIP {f('vpip')} / PFR {f('pfr')} · 3-bet {f('threebet')}% · c-bet {f('cbet')}% (HU {f('cbet_hu')}%) "
            f"· WTSD {f('wtsd')}% · W$SD {f('wsd')}%")
