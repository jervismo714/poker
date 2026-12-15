"""After play only: the hands a player recorded, replayed through the trained 6-max bot, with three totals.

Reads the hands that ``poker-advisor/tools/session-review/export-hands.js`` writes from the mirror advisor's session
logs, and prints, over the same hands:

- actual: what the player won or lost (the review's result);
- advisor: the result had the player always done what the advisor said;
- bot: the result had the trained bot made every decision the player made, on every street.

Each hand is replayed on the 6-max game the bot was trained on: the real table is mapped to 6 seats by how many act
after each player (extra early seats at 7 or more fold first; missing early seats at 5 or fewer fold), and every bet,
call and fold the recorder saw is put on the nearest legal action. At each of the player's turns the bot's own
probabilities are read (its learned row, or its base where training has none). Where the bot (or the advisor) takes
the same kind of action as the player (fold, check/call, bet/raise), the hand goes on as it really went, so that part
is exact. Where it takes another kind, the rest is an estimate: a fold loses what was put in (exact); a call is
settled by equity against a range that fits the bet faced, on the real board where it was seen; a bet or raise wins
the pot a share of the time and is otherwise called and settled by equity. The same estimate serves the advisor and
the bot, so the two lines compare fairly; neither is a promise, and few hands mean a wide spread.

Nothing here runs while anyone plays and nothing is sent anywhere.

    node poker-advisor/tools/session-review/export-hands.js ~/poker-sessions --out /tmp/hands.json
    cd multiway-cfr && PYTHONPATH=src python3 -m multiway_cfr.session_bot /tmp/hands.json \\
        --strategy ~/poker-bot/strategy.pkl --champion ~/poker-bot/champion.pkl

``bench`` turns the same replay into a fixed benchmark: the exploit trainer (``--replay-hands``) runs it on every
scored version over one unchanging hand file and keeps only the totals (``summary``), never a hand.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
from collections import deque
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import coarse
from . import abstraction, safe_pickle
from .agent import lookup
from .blackrain import BlackRainTag, hand_label, strength, top
from .cards import evaluate, parse_card
from .game import ALL_IN, CALL, FOLD, Config, Deal, State
from .hybrid import Hybrid, load
from .review_chart import order

SEATS = 6
ENGINE = order(SEATS)  # engine seats in preflop acting order: UTG, HJ, CO, BTN, SB, BB
STREETS = ("preflop", "flop", "turn", "river")
BASE_SAMPLES = 24
EQUITY_SAMPLES = 300
LEGACY_TIES = False  # True: a tie at showdown pays 0.5 however many tie (before the 15 Dec review, fix 9)
ALL_COMBOS = [(a, b) for a in range(52) for b in range(a)]
CONTINUE = {"monster", "tptk", "top", "middle", "weak", "flush", "oesd", "gutshot"}  # hands that call a small bet
STRONG = {"monster", "tptk", "top", "middle", "flush", "oesd"}  # hands that call a big one


def kind(action: str | None) -> str | None:
    """``fold``, ``passive`` (check or call) or ``aggressive`` (bet, raise, all-in), from an engine action or a
    recorder label such as ``BET, CALL`` (its last part counts)."""
    if action is None:
        return None
    if action in (FOLD, CALL, ALL_IN) or len(action) == 1:
        return {FOLD: "fold", CALL: "passive"}.get(action, "aggressive")
    last = action.upper().split(",")[-1].strip()
    return {"FOLD": "fold", "CHECK": "passive", "CALL": "passive", "BET": "aggressive", "RAISE": "aggressive",
            "ALL-IN": "aggressive"}.get(last)


# -- the bot ------------------------------------------------------------------------------------------------------

class Bot:
    """The trained 6-max bot's action probabilities: its learned row, else its base (the 3-player champion on
    three-handed spots, the BlackRain TAG elsewhere) sampled ``BASE_SAMPLES`` times, as the exploit trainer plays it."""

    def __init__(self, learned: dict, champion: dict, cfg3: Config, cfg: Config, tag_preflop: bool = False) -> None:
        self.learned, self.cfg, self.tag_preflop = learned, cfg, tag_preflop
        self.tag = BlackRainTag(seed=13).choose
        self.base = Hybrid(champion, cfg3, self.tag, seed=5).choose
        self.from_rows = self.from_base = 0

    def probs(self, state: State, seat: int) -> dict[str, float]:
        actions = state.legal_actions()
        if self.tag_preflop and state.street == 0:  # the TAG's preflop, the trained bot after the flop
            self.from_base += 1
            return {a: float(a == self.tag(state, seat)) for a in actions}
        row = coarse.row_for(self.learned, state, seat, len(actions))
        if row is not None:
            self.from_rows += 1
            total = sum(row) or 1.0
            return {a: p / total for a, p in zip(actions, row)}
        self.from_base += 1
        counts = dict.fromkeys(actions, 0.0)
        for _ in range(BASE_SAMPLES):
            counts[self.base(state, seat)] += 1.0 / BASE_SAMPLES
        return counts


def load_bot(strategy: Path, champion: Path, tag_preflop: bool = False) -> Bot:
    rows, cfg3 = load(champion)
    state = safe_pickle.loads(strategy.read_bytes())
    if state.get("abstraction") != abstraction.signature():
        raise SystemExit(f"{strategy} was trained under another card abstraction")
    cfg = replace(cfg3, **{k: v for k, v in state["cfg"].items() if k in ("players", "open_bb")})
    if cfg.players != SEATS:
        raise SystemExit(f"{strategy} is a {cfg.players}-player bot; this replay is for the 6-player one")
    return Bot(state["strategy"], rows, cfg3, cfg, tag_preflop)


# -- replaying a recorded hand ----------------------------------------------------------------------------------

@dataclass
class Turn:
    """One decision of the player's on the replayed hand."""
    street: int
    state: State
    did: str  # the engine action the player's real move maps to
    invested: float  # big blinds the player had in the pot before deciding
    to_call: float
    pot: float
    opponents: int  # still in the hand, at most 3 counted for the equity
    faced: float  # the street's highest bet, big blinds
    stack: float  # the player's chips behind, big blinds
    targets: dict[str, float] = field(default_factory=dict)  # each raise label's street bet, big blinds


class Unplayable(Exception):
    """The hand cannot be put on the 6-seat game (seats not placed, a seat the map drops entered the pot, ...)."""


def idle(hand: dict, seat: dict) -> bool:
    """A seat the recorder saw do nothing all hand (sitting out, or an empty seat read as one)."""
    return (not seat["hero"] and not seat.get("gone") and not seat.get("allin")
            and not any(ev.get("k") == seat["k"] for street in hand["events"] for ev in street))


def folded_preflop(hand: dict, seat: dict) -> bool:
    """The seat folded before the flop without putting in chips of its own (beyond a blind), or sat out."""
    if idle(hand, seat):
        return True
    if seat["hero"] or seat.get("allin") or not seat.get("gone") or seat["gone"][0] != 0:
        return False
    return not any(ev.get("k") == seat["k"] and not ev.get("fold") and ev["to"] > max(seat["post"], 1.0)
                   for ev in hand["events"][0])


def engine_seats(hand: dict) -> dict[int, int]:
    """Recorder seat index -> engine seat. At more than six players, seats that only folded before the flop leave
    the table first (the earliest, blinds last), so everyone who played the hand keeps a seat and their order."""
    seats = hand.get("seats")
    if not seats:
        raise Unplayable("no seat data (older log)")
    n = len(seats)
    if not 2 <= n <= 9:
        raise Unplayable(f"{n} seats read")
    if any(s["order"] is None for s in seats):
        raise Unplayable("seats not placed")
    kept = sorted(range(n), key=lambda i: seats[i]["order"])
    if n > SEATS:
        folders = [i for i in kept if folded_preflop(hand, seats[i])]
        folders.sort(key=lambda i: (seats[i]["order"] >= n - 2, seats[i]["order"]))
        if len(folders) < n - SEATS:
            raise Unplayable("more than six players played the hand")
        dropped = set(folders[:n - SEATS])
        kept = [i for i in kept if i not in dropped]
    return {i: ENGINE[rank + SEATS - len(kept)] for rank, i in enumerate(kept)}


def make_deal(hand: dict, hero: int, rng: random.Random) -> Deal:
    hole = tuple(parse_card(hand["hole"][i:i + 2]) for i in (0, 2))
    board = [parse_card(c) if c else None for c in (hand.get("board") or [])]
    used = set(hole) | {c for c in board if c is not None}
    rest = [c for c in range(52) if c not in used]
    rng.shuffle(rest)
    cards = iter(rest)
    board = [c if c is not None else next(cards) for c in board] + [next(cards) for _ in range(5 - len(board))]
    holes = tuple(hole if p == hero else (next(cards), next(cards)) for p in range(SEATS))
    return Deal(holes, tuple(board))


def alive_after(hand: dict, seat: dict, street: int) -> bool:
    """The recorder saw this seat stay in past ``street`` (or go all-in)."""
    if seat["hero"]:
        if hand.get("allIn") is not None:
            return True
        return hand["folded"] > street if hand.get("folded") is not None else hand["street"] > street
    if seat.get("allin"):
        return True
    if idle(hand, seat):
        return False
    gone = seat.get("gone")
    return gone is None or gone[0] > street


def raise_action(state: State, to_bb: float) -> str:
    """The legal raise nearest to a bet to ``to_bb`` big blinds (all-in when it is most of the stack)."""
    targets = state.raise_targets()
    if not targets:
        return CALL
    bb = state.cfg.big_blind
    want = to_bb * bb
    cap = max(t for _, t in targets)
    if want >= 0.85 * cap and any(label == ALL_IN for label, _ in targets):
        return ALL_IN
    return min(targets, key=lambda t: abs(t[1] - want))[0]


ALL_IN_BB = 1e6  # a bet "to" this many big blinds stands for all-in


def street_events(hand: dict, street: int) -> list[dict]:
    """The bets and folds the recorder saw on ``street``, with the gaps it is known to leave filled from the
    player's own record: their bet, raise or all-in when no chips of theirs were seen; a bet they faced that no
    opponent's chips showed (put on the first opponent still in); an opponent's all-in seen only as all-in."""
    events = list(hand["events"][street]) if street < len(hand["events"]) else []
    seats = hand["seats"]
    hero = next(s for s in seats if s["hero"])
    rec = hand["streets"][street] if street < len(hand["streets"]) else None
    shown = lambda k: max((e["to"] for e in events if e.get("k") == k and not e.get("fold")), default=0.0)  # noqa: E731
    for seat in seats:
        if not seat["hero"] and seat.get("allin") and seat["allin"][0] == street and shown(seat["k"]) <= 0:
            events.append({"k": seat["k"], "to": ALL_IN_BB})
    if rec is not None:
        faced = rec.get("faced") or 0.0
        opp_top = max((shown(s["k"]) for s in seats if not s["hero"]), default=0.0)
        if faced > max(opp_top, 1.0 if street == 0 else 0.0) + 1e-9:
            live = [s for s in seats if not s["hero"] and not idle(hand, s) and
                    (s.get("allin") or not s.get("gone") or s["gone"][0] >= street)]
            if live:
                events.insert(0, {"k": min(live, key=lambda s: s["order"])["k"], "to": faced})
        did = kind(rec.get("did"))
        if did == "aggressive" and shown("hero") <= max(faced, 1.0 if street == 0 else 0.0):
            if "ALL" in (rec.get("did") or "").upper():
                to = ALL_IN_BB
            else:
                to = max(rec.get("bet") or 0.0, 2.5 * faced if faced else 0.0, 3.0 if street == 0 else 1.0)
            events.append({"k": hero["k"], "to": to})
    return events


def replay(hand: dict, cfg: Config, rng: random.Random, log: list | None = None) -> list[Turn]:
    """The player's turns on the hand replayed in the 6-seat game, with the action each really took. ``log``, when
    given, gets every other seat's decision as ``(state, seat, action, seen)``; ``seen`` is False where the recorder
    saw no chips move and the action was filled in."""
    to_engine = engine_seats(hand)
    seats = hand["seats"]
    by_engine = {e: seats[i] for i, e in to_engine.items()}
    hero_i = next(i for i, s in enumerate(seats) if s["hero"])
    hero = to_engine[hero_i]
    key_to_engine = {seats[i]["k"]: e for i, e in to_engine.items()}
    start = hand.get("startStack") or 100.0
    cfg = replace(cfg, stack=int(round(min(max(start, 5.0), 250.0) * cfg.big_blind)))  # the player's own stack
    state = State(make_deal(hand, hero, rng), cfg)
    bb = cfg.big_blind
    turns: list[Turn] = []
    queues: dict[int, deque] = {}
    real_top = 0.0
    street = -1
    for _ in range(80):
        if state.is_terminal() or state.street > hand["street"]:
            break
        if state.street != street:
            street = state.street
            real_top = 1.0 if street == 0 else 0.0
            queues = {e: deque() for e in range(SEATS)}
            for ev in street_events(hand, street):
                e = key_to_engine.get(ev.get("k"))
                if e is not None:
                    queues[e].append(ev)
        seat = state.to_move
        actions = state.legal_actions()
        facing = state.bets[seat] < state.top
        ev = queues[seat].popleft() if queues.get(seat) else None
        # skip a blind's own posting, which the recorder shows as a first "bet" when it could not place the seats
        posted = {1: 0.5, 2: 1.0}.get(seat, 0.0) if street == 0 else 0.0
        while ev is not None and not ev.get("fold") and ev["to"] <= posted:
            ev = queues[seat].popleft() if queues[seat] else None
        if ev is None:
            did = kind(hand["streets"][street].get("did")) if seat == hero and street < len(hand["streets"]) else None
            stays = seat in by_engine and alive_after(hand, by_engine[seat], street)
            action = FOLD if facing and (did == "fold" or (did is None and not stays)) else CALL
        elif ev.get("fold"):
            action = FOLD if FOLD in actions else CALL
        elif ev["to"] > real_top + 1e-9:
            real_top = ev["to"]
            action = raise_action(state, ev["to"])
        else:
            action = CALL
        if action not in actions:
            action = CALL
        if seat == hero and len(actions) > 1:
            invested = state.invested[seat] / bb
            turns.append(Turn(
                street=street, state=state, did=action, invested=invested,
                to_call=(state.top - state.bets[seat]) / bb, pot=state.pot / bb,
                opponents=max(1, min(3, len(state.active()) - 1)), faced=state.top / bb,
                stack=max(0.0, start - invested), targets={label: t / bb for label, t in state.raise_targets()}))
        elif log is not None and len(actions) > 1:
            log.append((state, seat, action, ev is not None))
        state = state.apply(action)
    return turns


# -- estimating a line the player did not take ------------------------------------------------------------------

def _range(share: float, dead: set[int], board: tuple[int, ...], keep: set[str] | None) -> list[tuple[int, int]]:
    labels = top(share)
    pool = [c for c in ALL_COMBOS if c[0] not in dead and c[1] not in dead and hand_label(c) in labels]
    if keep and board:
        kept = [c for c in pool if strength(c, board) in keep]
        pool = kept or pool
    return pool


def share_of_pot(mine: int, theirs: list[int], legacy: bool = False) -> float:
    """The player's share of a pot: 1 when best, 1/k when k hands tie for best (``legacy``: 0.5 for any tie)."""
    best = max(theirs)
    if mine != best:
        return 1.0 if mine > best else 0.0
    return 0.5 if legacy else 1.0 / (1 + sum(1 for t in theirs if t == best))


class Estimator:
    """Results of the lines the player did not take, cached per hand, turn and action."""

    def __init__(self, hand: dict, rng: random.Random) -> None:
        self.hand, self.rng = hand, rng
        self.hole = tuple(parse_card(hand["hole"][i:i + 2]) for i in (0, 2))
        cards = [parse_card(c) if c else None for c in (hand.get("board") or [])]
        self.board = cards
        self.cache: dict = {}

    def known_board(self, street: int, all_known: bool) -> list[int]:
        """The real board up to ``street`` (or all five when they were seen, as the hand's runout)."""
        if all_known and len(self.board) == 5 and all(c is not None for c in self.board) and self.hand["boardSeen"] == 5:
            return list(self.board)
        upto = (0, 3, 4, 5)[street]
        return [c for c in self.board[:upto] if c is not None]

    def range_for(self, turn: Turn, tighter: bool) -> tuple[float, set[str] | None]:
        if turn.street == 0:
            f = turn.faced
            share = 0.6 if f <= 1 else 0.25 if f <= 4 else 0.15 if f <= 10 else 0.10
            return (share * 0.6 if tighter else share), None
        if turn.to_call <= 0:
            return (0.18 if tighter else 0.3), (STRONG if tighter else None)
        big = turn.to_call >= 0.6 * max(turn.pot - turn.to_call, 1.0)
        return 0.3, STRONG if (big or tighter) else CONTINUE

    def eq(self, turn: Turn, tighter: bool) -> float:
        key = (id(turn), tighter)
        if key not in self.cache:
            share, keep = self.range_for(turn, tighter)
            known = self.known_board(turn.street, all_known=False)
            runout = self.known_board(turn.street, all_known=True)
            # the opponents' range is read on the board seen when deciding; the cards still to come are the real ones
            # where they were seen, so the luck of the real runout stays in
            pool_board = tuple(known)
            dead = set(self.hole) | set(runout)
            pool = _range(share, dead, pool_board, keep)
            self.cache[key] = self._equity_with(pool, runout, turn.opponents)
        return self.cache[key]

    def _equity_with(self, pool: list[tuple[int, int]], board: list[int], opponents: int) -> float:
        rng, won, done = self.rng, 0.0, 0
        dead = set(self.hole) | set(board)
        for _ in range(EQUITY_SAMPLES):
            used, opps = set(dead), []
            for _ in range(opponents):
                for _ in range(20):
                    c = rng.choice(pool)
                    if c[0] not in used and c[1] not in used:
                        break
                else:
                    break
                used |= set(c)
                opps.append(c)
            if len(opps) < opponents:
                continue
            full = list(board)
            rest = [c for c in range(52) if c not in used and c not in full]
            while len(full) < 5:
                full.append(rest.pop(rng.randrange(len(rest))))
            mine = evaluate(self.hole + tuple(full))
            won += share_of_pot(mine, [evaluate(o + tuple(full)) for o in opps], LEGACY_TIES)
            done += 1
        return won / done if done else 0.5

    def value(self, turn: Turn, how: str, raise_to: float | None = None) -> float:
        """The player's result, big blinds, had they taken ``how`` (fold / passive / aggressive) at ``turn``."""
        if how == "fold":
            return -turn.invested
        call = min(turn.to_call, turn.stack)
        if how == "passive":
            return self.eq(turn, tighter=False) * (turn.pot + call) - (turn.invested + call)
        street_bet = turn.faced - turn.to_call  # the player's own chips on this street already
        if raise_to is None:
            raise_to = max(2.5 * max(turn.faced, 1.0), turn.faced + max(turn.pot, 1.0) * 0.66)
        added = max(0.0, min(raise_to - street_bet, turn.stack))
        fold_share = 0.35 if turn.opponents == 1 else 0.2
        called_pot = turn.pot + added + max(0.0, street_bet + added - turn.faced)
        won_now = turn.pot - turn.invested
        showdown = self.eq(turn, tighter=True) * called_pot - (turn.invested + added)
        return fold_share * won_now + (1 - fold_share) * showdown


# -- the three lines ----------------------------------------------------------------------------------------------

def bot_line(turns: list[Turn], actual: float, bot: Bot, est: Estimator, hero: int) -> tuple[float, float, dict]:
    """The bot's expected result over the hand; the same with the player's own luck taken out (where the bot plays
    otherwise, its estimate minus the estimate of what the player did, so both sides are averages); and notes."""
    notes: dict = {}

    def value(i: int) -> tuple[float, float]:
        if i == len(turns):
            return actual, actual
        turn = turns[i]
        probs = bot.probs(turn.state, hero)
        if i == 0:
            notes["first"] = {}
            for a, p in probs.items():
                notes["first"][kind(a)] = notes["first"].get(kind(a), 0.0) + p
        same = kind(turn.did)
        notes["turns"] = notes.get("turns", 0) + 1
        notes["agree"] = notes.get("agree", 0.0) + sum(p for a, p in probs.items() if kind(a) == same)
        total = fair = rest = 0.0
        mine = None
        for a, p in probs.items():
            if p <= 0:
                continue
            if kind(a) == same:
                rest += p
                continue
            if mine is None:
                mine = est.value(turn, same, turn.targets.get(turn.did))
            other = est.value(turn, kind(a), turn.targets.get(a))
            total += p * other
            fair += p * (actual + other - mine)
        if rest > 0:
            on, on_fair = value(i + 1)
            total += rest * on
            fair += rest * on_fair
        return total, fair

    total, fair = value(0)
    return total, fair, notes


def advisor_target(text: str | None) -> float | None:
    m = re.search(r"([\d.]+)", text or "")
    return float(m.group(1)) if m else None


def advisor_line(hand: dict, turns: list[Turn], actual: float, est: Estimator) -> tuple[float, float, str | None]:
    """The result had the player done what the advisor said, and the same with the player's luck taken out: the
    hand as played up to the first street where the player did something else, estimated from the player's last
    turn on that street."""
    for s, st in enumerate(hand["streets"]):
        advised, did = kind(st.get("advised")), kind(st.get("did"))
        if st.get("stale") or advised is None or did is None or advised == did:
            continue
        on_street = [t for t in turns if t.street == s]
        if not on_street:
            return actual, actual, None
        turn = on_street[-1]
        other = est.value(turn, advised, advisor_target(st.get("best")) if advised == "aggressive" else None)
        mine = est.value(turn, kind(turn.did), turn.targets.get(turn.did))
        return other, actual + other - mine, STREETS[s]
    return actual, actual, None


def run(hands: list[dict], bot: Bot, seed: int = 7) -> dict:
    rows, skipped = [], []
    for hand in hands:
        if hand.get("net") is None:
            skipped.append((hand, "result unknown"))
            continue
        rng = random.Random(f"{seed}|{hand.get('uid') or hand['file']}|{hand['n']}")
        try:
            turns = replay(hand, bot.cfg, rng)
        except Unplayable as why:
            skipped.append((hand, str(why)))
            continue
        actual = float(hand["net"])
        est = Estimator(hand, rng)
        if not turns:
            rows.append({"hand": hand, "actual": actual, "advisor": actual, "bot": actual, "advisor_fair": actual,
                         "bot_fair": actual, "dev": None, "first": None})
            continue
        hero = turns[0].state.to_move
        b, b_fair, notes = bot_line(turns, actual, bot, est, hero)
        a, a_fair, dev = advisor_line(hand, turns, actual, est)
        rows.append({"hand": hand, "actual": actual, "advisor": a, "bot": b, "advisor_fair": a_fair, "bot_fair": b_fair,
                     "dev": dev, "first": notes.get("first"),
                     "turns": notes.get("turns", 0), "agree": notes.get("agree", 0.0),
                     "did_first": kind(turns[0].did), "preflop": turns[0].street == 0})
    return {"rows": rows, "skipped": skipped}


def summary(result: dict, bot: Bot) -> dict:
    """The replay's totals only, as ``replay_*`` score fields: the bot's result minus the player's over the same hands
    with luck taken out (``replay_mean`` ± ``replay_se``, bb/100; above 0 the bot did better), the advisor's the same
    way, how often each did not fold at the first preflop decision, and how often the bot took the player's kind of
    action. No card, board, file or hand number goes in, so it can be published."""
    rows = result["rows"]
    n = len(rows)
    if not n:
        return {}
    diffs = [r["bot_fair"] - r["actual"] for r in rows]
    mean = sum(diffs) / n
    se = math.sqrt(sum((d - mean) ** 2 for d in diffs) / (n - 1) / n) if n > 1 else 0.0
    out = {"replay_mean": round(100 * mean, 2), "replay_se": round(100 * se, 2), "replay_hands": n,
           "replay_skipped": len(result["skipped"]),
           "replay_advisor_mean": round(100 * sum(r["advisor_fair"] - r["actual"] for r in rows) / n, 2)}
    first = [r for r in rows if r.get("first") and r.get("preflop")]
    if first:
        out["replay_notfold"] = round(100 * sum(1 - r["first"].get("fold", 0.0) for r in first) / len(first), 1)
        out["replay_you_notfold"] = round(100 * sum(r["did_first"] != "fold" for r in first) / len(first), 1)
    turns = sum(r.get("turns", 0) for r in rows)
    if turns:
        out["replay_agree"] = round(100 * sum(r.get("agree", 0.0) for r in rows) / turns, 1)
    if bot.from_rows + bot.from_base:
        out["replay_covered"] = round(100 * bot.from_rows / (bot.from_rows + bot.from_base), 1)
    return out


def bench(hands_file: Path, learned: dict, champion: dict, cfg3: Config, cfg: Config, seed: int = 7) -> dict:
    """``summary`` of the bot made of ``learned`` rows over ``champion`` on the hands in ``hands_file`` (the JSON
    from export-hands.js), with ``replay_set``, a short digest of the file, so a changed hand set shows."""
    if cfg.players != SEATS:
        raise ValueError(f"the replay is for the {SEATS}-player bot, not {cfg.players} players")
    raw = hands_file.read_bytes()
    bot = Bot(learned, champion, cfg3, cfg)
    out = summary(run(json.loads(raw)["hands"], bot, seed), bot)
    return {**out, "replay_set": hashlib.sha256(raw).hexdigest()[:12]} if out else {}


def report(result: dict, bot: Bot, top_n: int = 8) -> str:
    rows, skipped = result["rows"], result["skipped"]
    n = len(rows)
    if not n:
        return "No hand could be replayed."
    tot = {k: sum(r[k] for r in rows) for k in ("actual", "advisor", "bot", "advisor_fair", "bot_fair")}
    per100 = {k: 100 * v / n for k, v in tot.items()}
    lines = [f"{n} hands replayed on the 6-max bot ({len(skipped)} left out)", ""]
    for k, name in (("actual", "actual"), ("advisor", "follow advisor"), ("bot", "bot plays")):
        lines.append(f"  {name:<15} {tot[k]:+8.1f} bb   {per100[k]:+7.1f} bb/100")
    lines += ["", "  with your luck taken out where they play differently (your line estimated the same way):"]
    for k, name in (("advisor_fair", "follow advisor"), ("bot_fair", "bot plays")):
        lines.append(f"  {name:<15} {tot[k]:+8.1f} bb   {per100[k]:+7.1f} bb/100   ({tot[k] - tot['actual']:+.1f} vs you)")
    totals = summary(result, bot)
    lines.append(f"  bot minus you, per 100 hands: {totals['replay_mean']:+.1f} ± {totals['replay_se']:.1f} bb")
    first = [r for r in rows if r.get("first") and r.get("preflop")]
    if first:
        vpip_bot = sum(1 - r["first"].get("fold", 0.0) for r in first) / len(first)
        vpip_me = sum(r["did_first"] != "fold" for r in first) / len(first)
        lines += ["", f"  first preflop decision, {len(first)} hands: the bot does not fold {100 * vpip_bot:.0f}%, you did not fold {100 * vpip_me:.0f}%"]
    turns = sum(r.get("turns", 0) for r in rows)
    agree = sum(r.get("agree", 0.0) for r in rows)
    if turns:
        lines.append(f"  the bot took your kind of action (fold / check-call / bet-raise) at {100 * agree / turns:.0f}% of "
                     f"your {turns} decisions; training covered {100 * bot.from_rows / max(1, bot.from_rows + bot.from_base):.0f}% of them")
    lines += ["", "Biggest differences (bot minus actual):"]
    for r in sorted(rows, key=lambda r: -abs(r["bot"] - r["actual"]))[:top_n]:
        h = r["hand"]
        lines.append(f"  {h['file']} #{h['n']:<4} {h['hole']} {h.get('position') or '?':<6} actual {r['actual']:+7.1f}  "
                     f"advisor {r['advisor']:+7.1f}  bot {r['bot']:+7.1f}")
    reasons: dict[str, int] = {}
    for _, why in skipped:
        reasons[why] = reasons.get(why, 0) + 1
    if reasons:
        lines += ["", "Left out: " + ", ".join(f"{v} {k}" for k, v in sorted(reasons.items(), key=lambda x: -x[1]))]
    lines += ["", "The bot and advisor lines are exact while they play as you did and estimates from where they leave",
              "the way the hand went (equity on the real board): they swap your luck in those hands for an average."]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("hands", type=Path, help="JSON from export-hands.js")
    parser.add_argument("--strategy", type=Path, required=True, help="strategy.pkl of the 6-max run")
    parser.add_argument("--champion", type=Path, required=True, help="the 3-player champion the run started from")
    parser.add_argument("--out", type=Path, default=None, help="also write each hand's three results as JSON")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--tag-preflop", action="store_true",
                        help="play the BlackRain TAG's ranges before the flop and the trained bot after it")
    args = parser.parse_args()
    hands = json.loads(args.hands.read_text())["hands"]
    bot = load_bot(args.strategy, args.champion, args.tag_preflop)
    result = run(hands, bot, args.seed)
    print(report(result, bot))
    if args.out:
        args.out.write_text(json.dumps([{"file": r["hand"]["file"], "n": r["hand"]["n"], "hole": r["hand"]["hole"],
                                         "position": r["hand"].get("position"), "actual": r["actual"],
                                         "advisor": round(r["advisor"], 2), "bot": round(r["bot"], 2),
                                         "advisor_fair": round(r["advisor_fair"], 2), "bot_fair": round(r["bot_fair"], 2),
                                         "advisor_left_at": r["dev"]} for r in result["rows"]], indent=1))


if __name__ == "__main__":
    main()
