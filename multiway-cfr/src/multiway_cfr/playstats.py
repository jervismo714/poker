"""How a bot plays, in the usual tracker numbers: VPIP and PFR by position, 3-bet, c-bet, went to showdown and
won at showdown, and the share of hands that won chips; and the leak checks: 3-bet from the blinds, folds to a
3-bet, folds to a half-pot bet and how many river bets are bluffs; and the sizing tells: for each bet size the bot
uses after the flop, street by street, how often it uses it, how often a river bet of that size is a bluff, how often
it wins when the hand goes to showdown, and how often it folds after betting (``sizing``). Offline only: the bot plays simulated deals against rule bots, one seat per deal in turn.

The numbers make leaks visible per scored version (a bot that raises preflop and never c-bets, or never 3-bets),
next to the bb/100 scores that only say how much it wins.
"""

from __future__ import annotations

import random
from collections import Counter

from .blackrain import street_raisers
from .bots import Policy
from .cards import evaluate
from .evaluate import final_utilities
from .game import ALL_IN, CALL, FOLD, Config, Deal, State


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


def facing_half_pot(state: State) -> bool:
    """A postflop spot facing one bet of about half the pot (the only bet or raise on this street so far)."""
    if state.street == 0 or state.raises != 1:
        return False
    sizes = dict(state.cfg.postflop_sizes)
    bet = next((a for a in state.history.rsplit("/", 1)[-1] if a not in (FOLD, CALL)), None)
    return bet is not None and bet != ALL_IN and 0.4 <= sizes.get(bet, 0.0) <= 0.6


def is_bluff(state: State, player: int) -> bool:
    """A river bet or raise with a hand whose cards add nothing to the board (no better hand class than the
    board alone, and nothing above two pair): it can only win when the others fold."""
    board = state.deal.board[:5]
    mine = evaluate(list(state.deal.hole[player]) + list(board)) >> 20
    return mine == evaluate(list(board)) >> 20 and mine <= 2


STREETS = ("flop", "turn", "river")


def size_name(state: State, action: str) -> str:
    """A postflop bet or raise as a size word: ``half`` / ``pot`` (the menu's fraction of the pot, as a percentage
    for other menus) or ``allin``, after ``raise-`` when it raises a bet."""
    if action == ALL_IN:
        size = "allin"
    else:
        frac = dict(state.cfg.postflop_sizes).get(action)
        size = {0.5: "half", 1.0: "pot"}.get(frac, f"{round(100 * frac)}%" if frac is not None else action)
    return ("raise-" if state.top > state.bets[state.to_move] else "") + size


def _sizing(tally: dict[str, Counter[str]]) -> dict:
    out: dict[str, dict] = {}
    for street in STREETS:
        rows = {k.split(":", 1)[1]: c for k, c in tally.items() if k.startswith(street + ":")}
        total = sum(c["uses"] for c in rows.values())
        if not total:
            continue
        out[street] = {name: {"uses": c["uses"], "share": _pct(c["uses"], total),
                              **({"bluff": _pct(c["bluffs"], c["uses"])} if street == "river" else {}),
                              "showdowns": c["showdowns"], "wsd": _pct(c["showdown_wins"], c["showdowns"]),
                              "bet_fold": _pct(c["bet_folds"], c["uses"])}
                       for name, c in sorted(rows.items(), key=lambda kv: -kv[1]["uses"])}
    return out


def _pct(made: int, chances: int) -> float | None:
    return round(100 * made / chances, 1) if chances else None


def observe(bot: Policy, others: Policy, cfg: Config, deals: int, seed: int = 4242, equity_samples: int = 0) -> dict:
    """Play ``deals`` deals with ``bot`` in seat ``i % players`` and ``others`` everywhere else, and count."""
    rng = random.Random(seed)
    count: Counter[str] = Counter()
    by_pos: dict[str, Counter[str]] = {}
    sizing: dict[str, Counter[str]] = {}
    for i in range(deals):
        seat = i % cfg.players
        pos = by_pos.setdefault(position(cfg.players, seat), Counter())
        state = State(Deal.random(rng, cfg.players), cfg)
        vpip = pfr = saw_flop = False
        cbet_open = None  # None until the bot's first flop decision as the preflop raiser
        bets: list[tuple[str, int]] = []  # (street:size, street) of each postflop bet or raise the bot made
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
                        if p in (1, 2):  # the blinds against one raise
                            count["blind_threebet_chances"] += 1
                            count["blind_threebets"] += aggressive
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
                if state.street >= 1 and facing_half_pot(state):
                    count["facing_half_pot"] += 1
                    count["fold_to_half_pot"] += action == FOLD
                if state.street == 3 and aggressive:
                    count["river_bets"] += 1
                    count["river_bluffs"] += is_bluff(state, p)
                if state.street >= 1 and aggressive:
                    key = f"{STREETS[state.street - 1]}:{size_name(state, action)}"
                    tally = sizing.setdefault(key, Counter())
                    tally["uses"] += 1
                    tally["bluffs"] += state.street == 3 and is_bluff(state, p)
                    bets.append((key, state.street))
                if action == FOLD:
                    for key, street in bets:
                        if street == state.street:
                            sizing[key]["bet_folds"] += 1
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
                for key, _ in bets:
                    sizing[key]["showdowns"] += 1
                    sizing[key]["showdown_wins"] += won
    return {
        "hands": deals,
        "vpip": _pct(count["vpip"], count["hands"]),
        "pfr": _pct(count["pfr"], count["hands"]),
        "won": _pct(count["won"], count["hands"]),  # hands that won chips, as poker apps count "won"
        "threebet": _pct(count["threebets"], count["threebet_chances"]),
        "fold_to_threebet": _pct(count["fold_to_threebet"], count["facing_threebet"]),
        "blind_threebet": _pct(count["blind_threebets"], count["blind_threebet_chances"]),
        "fold_to_half_pot": _pct(count["fold_to_half_pot"], count["facing_half_pot"]),
        "river_bluff": _pct(count["river_bluffs"], count["river_bets"]),  # share of river bets and raises
        "river_bets": count["river_bets"],
        "cbet": _pct(count["cbets"], count["cbet_chances"]),
        "cbet_hu": _pct(count["cbets_hu"], count["cbet_chances_hu"]),
        "cbet_multi": _pct(count["cbets_multi"], count["cbet_chances_multi"]),
        "cbet_chances": count["cbet_chances"],
        "wtsd": _pct(count["showdowns"], count["saw_flop"]),
        "wsd": _pct(count["showdown_wins"], count["showdowns"]),
        "sizing": _sizing(sizing),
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
