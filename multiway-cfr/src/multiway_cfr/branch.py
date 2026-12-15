"""What is each answer to a button open worth for the 3-player bot in the blinds? A paired branch replay.

At the bot's first decision in the small blind facing a button open to 3bb (history ``s``), or in the big blind
after the small blind folded to it (``sf``), the hand is played once for **every** legal action: fold, call, small
re-raise (to about 6bb), large re-raise (to about 13bb), all-in when offered. Everybody, the bot included, plays on
normally after the branch. Same cards in every branch (the whole board is dealt up front), and every random choice
is seeded from the spot itself (deal, seat, betting history), never from a shared generator: a branch that takes
more decisions cannot shift the draws of another. All-in hands settle by equity drawn the same way, and board luck
is taken out with the scorer's correction (``evaluate.play_adjusted``), keyed by deal and history too.

The bot's value at the spot is its stored mix: ``V = sum p(a) Q(a)`` with the row's own probabilities, so nothing
is chosen after seeing a runout. ``Q(a) - V`` is what always taking ``a`` there would change, in bb per decision;
times the decisions per hand it is the change in bb/100 over all hands the bot plays (3 seats per deal, the same
unit as the scores). The deals come from their own seed, apart from the scorer's, and are split in two halves: a
choice made on the first half (best action per hand group) is checked on the second.

    python -m multiway_cfr.branch --champion champion.pkl.xz --strategy frozen.pkl.xz --table tag --deals 3000

No policy sees another player's cards: rule players read only their own hand (tests check it by swapping the
others' cards), and the trained bot reads its information set (its own bucket and the history).
"""

from __future__ import annotations

import argparse
import json
import math
import multiprocessing
import random
import time
import zlib
from collections import defaultdict
from pathlib import Path

from . import coarse
from .agent import lookup, pot_odds_action
from .blackrain import BlackRainTag, hand_label
from .bots import Policy
from .evaluate import equity, final_utilities
from .game import CALL, FOLD, Config, Deal, State
from .hybrid import load
from .styles import CounterTag, LooseAggressive, Population

SEED = 20_261_213  # fresh deals, never the scorer's (SCORE_SEED 1000 and its offsets)
EQUITY = 32  # all-in settling, as the scorer
LUCK = 200  # board-luck correction samples, as the trainers' --luck-samples
SPOTS = {1: "s", 2: "sf"}  # the bot's seat -> the history in front of its first decision
NAMES = {FOLD: "fold", CALL: "call", "s": "3bet small", "l": "3bet large", "a": "all-in"}
_RANKS = "23456789TJQKA"


def hand_group(label: str) -> str:
    """A coarse group of the 169 starting hands, for reading the results."""
    hi, lo = _RANKS.index(label[0]), _RANKS.index(label[1])
    if hi == lo:
        return "premium (QQ+)" if hi >= 10 else "pair JJ-77" if hi >= 5 else "pair 66-22"
    suited = label.endswith("s")
    if label in ("AKs", "AKo"):
        return "premium (QQ+)"
    if hi == 12:
        return "suited ace" if suited else "offsuit ace"
    if lo >= 8:
        return "suited broadway" if suited else "offsuit broadway"
    if suited:
        return "suited connector/gapper" if hi - lo <= 2 else "suited other"
    return "offsuit king/queen" if hi >= 10 else "offsuit trash"


def spot_rng(seed: int, deal: int, state: State, player: int, salt: str = "") -> random.Random:
    return random.Random(zlib.crc32(f"{seed}|{deal}|{player}|{state.history}|{salt}".encode()))


class SeededBot:
    """The scored 3-player bot (learned rows over the champion, ``exploit.Overlay`` + ``StrategyAgent``), sampling
    its mixed rows from a generator seeded by the spot instead of one running generator. Same distribution as the
    scorer's bot; ``owner`` says whose row a spot uses."""

    def __init__(self, learned: dict, champion: dict, seed: int) -> None:
        self.learned, self.champion, self.seed = learned, champion, seed
        self.deal = 0

    def row(self, state: State, player: int) -> tuple[list[float] | None, str]:
        n = len(state.legal_actions())
        key = state.infoset(player)
        row = coarse.row_for(self.learned, state, player, n)
        if row is not None:
            return row, "learned"
        probs = lookup(self.champion, key, n)
        return probs, "champion" if probs is not None else "no_row"

    def choose(self, state: State, player: int) -> str:
        actions = state.legal_actions()
        if len(actions) == 1:
            return actions[0]
        probs, _ = self.row(state, player)
        if probs is None:
            return pot_odds_action(state, player)
        return spot_rng(self.seed, self.deal, state, player).choices(actions, weights=probs)[0]

    __call__ = choose


def table_policy(name: str, rules: Policy | None) -> Policy:
    if name == "tag":
        return BlackRainTag(seed=7).choose
    if name == "counter":
        return CounterTag(seed=7).choose
    if name == "lag":
        return LooseAggressive(seed=7).choose
    if name == "pool":
        return Population(seed=11).choose
    if name == "rules":
        if rules is None:
            raise ValueError("the rules table needs rules + EV")
        return rules
    raise ValueError(name)


def play_from(state: State, policies: list[Policy], seed: int, deal: int, equity_samples: int = EQUITY,
              luck_samples: int = LUCK) -> tuple[list[float], list[float], State]:
    """Play ``state`` out; ``(net chips, the same with board luck out, final state)``, every draw keyed by the spot."""
    n = state.cfg.players
    correction = [0.0] * n
    while not state.is_terminal():
        before = state
        state = state.apply(policies[state.to_move](state, state.to_move))
        if luck_samples > 0 and state.street > before.street:
            contenders = state.active()
            if len(contenders) >= 2:
                draw = random.Random(f"{seed}|{deal}|luck|{state.history}")
                was = equity(state.deal, contenders, before.street, draw, luck_samples)
                now = equity(state.deal, contenders, state.street, draw, luck_samples)
                for c in contenders:
                    correction[c] += state.pot * (now[c] - was[c])
    raw = final_utilities(state, random.Random(f"{seed}|{deal}|settle|{state.history}"), equity_samples)
    return raw, [r - c for r, c in zip(raw, correction)], state


def spots(bot: SeededBot, table: Policy, cfg: Config, first: int, count: int, seed: int = SEED,
          luck_samples: int = LUCK) -> list[dict]:
    """Every eligible blind decision in deals ``first .. first+count-1``, with each action's value (bb)."""
    out = []
    for i in range(first, first + count):
        deal = Deal.random(random.Random(seed * 1_000_003 + i), cfg.players)
        bot.deal = i
        for seat, history in SPOTS.items():
            policies = [bot.choose if p == seat else table for p in range(cfg.players)]
            state = State(deal, cfg)
            while not state.is_terminal() and state.to_move != seat:
                state = state.apply(policies[state.to_move](state, state.to_move))
            if state.is_terminal() or state.history != history:
                continue
            probs, owner = bot.row(state, seat)
            actions = state.legal_actions()
            values, adjusted, ends = {}, {}, {}
            for action in actions:
                raw, adj, end = play_from(state.apply(action), policies, seed, i, luck_samples=luck_samples)
                values[action] = raw[seat] / cfg.big_blind
                adjusted[action] = adj[seat] / cfg.big_blind
                ends[action] = end.history
            label = hand_label(deal.hole[seat])
            out.append({"deal": i, "seat": seat, "hand": label, "group": hand_group(label), "owner": owner,
                        "actions": actions, "probs": probs, "q": values, "q_adj": adjusted, "ends": ends,
                        "infoset": state.infoset(seat)})
    return out


def _mean_se(values: list[float]) -> tuple[float, float, int]:
    n = len(values)
    if n == 0:
        return 0.0, 0.0, 0
    mean = sum(values) / n
    var = sum((v - mean) ** 2 for v in values) / max(n - 1, 1)
    return mean, math.sqrt(var / n), n


def _stored(spot: dict) -> list[float]:
    """The bot's mix at the spot; with no row, the equity fallback's single action."""
    if spot["probs"] is not None:
        return spot["probs"]
    return [1.0 if a == spot.get("fallback") else 0.0 for a in spot["actions"]]


def summarise(rows: list[dict], deals: int, key: str = "q_adj") -> dict:
    """Per action: mean Q(a) - V over the spots (bb per decision, with its paired standard error), how often the bot
    takes it, and the same change counted over every hand the bot plays (bb/100, 3 hands per deal)."""
    hands = deals * 3
    out: dict = {"spots": len(rows), "per_100_hands": round(len(rows) / hands * 100, 1)}
    by_action: dict[str, dict] = {}
    for action in (FOLD, CALL, "s", "l", "a"):
        diffs, share = [], []
        for r in rows:
            if action not in r["actions"]:
                continue
            probs = _stored(r)
            value = sum(p * r[key][a] for p, a in zip(probs, r["actions"]))
            diffs.append(r[key][action] - value)
            share.append(probs[r["actions"].index(action)])
        mean, se, n = _mean_se(diffs)
        if n:
            by_action[NAMES[action]] = {"bb_per_decision": round(mean, 3), "se": round(se, 3), "spots": n,
                                        "bot_takes": round(sum(share) / n, 3),
                                        "bb100_if_always": round(mean * n / hands * 100, 2),
                                        "bb100_se": round(se * n / hands * 100, 2)}
    out["actions"] = by_action
    # the re-raise part of the mix against the bot's own non-raising answer (its fold/call mix renormalised)
    gains = []
    for r in rows:
        probs, acts = _stored(r), r["actions"]
        passive = [(p, a) for p, a in zip(probs, acts) if a in (FOLD, CALL)]
        weight = sum(p for p, _ in passive)
        raise_share = 1 - weight
        if raise_share <= 0:
            gains.append(0.0)
            continue
        if weight > 0:
            passive_value = sum(p * r[key][a] for p, a in passive) / weight
        else:  # never folds or calls here: compare with the better of the two on average (fold is exact)
            passive_value = r[key][FOLD]
        raise_value = sum(p * r[key][a] for p, a in zip(probs, acts) if a not in (FOLD, CALL)) / raise_share
        gains.append(raise_share * (raise_value - passive_value))
    mean, se, n = _mean_se(gains)
    out["reraise_vs_not"] = {"bb_per_decision": round(mean, 3), "se": round(se, 3),
                             "bb100": round(mean * n / hands * 100, 2), "bb100_se": round(se * n / hands * 100, 2),
                             "reraise_share": round(sum(1 - sum(p for p, a in zip(_stored(r), r["actions"])
                                                                if a in (FOLD, CALL)) for r in rows) / max(len(rows), 1), 3)}
    return out


def best_by_group(rows: list[dict], key: str = "q_adj") -> dict[tuple[int, str], str]:
    """On a tuning half: the action with the best mean value per (seat, hand group)."""
    sums: dict[tuple[int, str], dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        for a in r["actions"]:
            sums[(r["seat"], r["group"])][a].append(r[key][a])
    return {k: max(v, key=lambda a: sum(v[a]) / len(v[a])) for k, v in sums.items()}


def holdout(tune: list[dict], test: list[dict], deals: int, key: str = "q_adj") -> dict:
    """The per-group best actions chosen on ``tune``, scored on ``test`` against the bot's own mix there."""
    choice = best_by_group(tune, key)
    diffs = []
    for r in test:
        pick = choice.get((r["seat"], r["group"]))
        value = sum(p * r[key][a] for p, a in zip(_stored(r), r["actions"]))
        diffs.append((r[key][pick] if pick in r[key] else value) - value)
    mean, se, n = _mean_se(diffs)
    hands = deals * 3
    return {"choice": {f"{('SB', 'BB')[s - 1]} {g}": NAMES[a] for (s, g), a in sorted(choice.items())},
            "bb_per_decision": round(mean, 3), "se": round(se, 3),
            "bb100": round(mean * n / hands * 100, 2), "bb100_se": round(se * n / hands * 100, 2)}


def report(rows: list[dict], deals: int) -> dict:
    half = deals // 2
    first, second = [r for r in rows if r["deal"] < half], [r for r in rows if r["deal"] >= half]
    out = {"deals": deals, "all": summarise(rows, deals),
           "by_seat": {("SB", "BB")[s - 1]: summarise([r for r in rows if r["seat"] == s], deals) for s in (1, 2)},
           "by_group": {}, "by_owner": {},
           "holdout": {"tuned_on_first_half": holdout(first, second, deals - half),
                       "tuned_on_second_half": holdout(second, first, half)},
           "raw_luck_check": summarise(rows, deals, "q")["reraise_vs_not"]}
    for seat in (1, 2):
        for group in sorted({r["group"] for r in rows}):
            part = [r for r in rows if r["seat"] == seat and r["group"] == group]
            if part:
                out["by_group"][f"{('SB', 'BB')[seat - 1]} {group}"] = summarise(part, deals)
    for owner in sorted({r["owner"] for r in rows}):
        out["by_owner"][owner] = summarise([r for r in rows if r["owner"] == owner], deals)
    return out


def trace(rows: list[dict], hands: tuple[str, ...] = ("72o", "Q4o", "T2o", "AJo"), limit: int = 2) -> list[dict]:
    """A few spots end to end: seat, history, information set, actions, stored probabilities, whose row, and the
    value of each branch with how it ended."""
    out, seen = [], defaultdict(int)
    for r in rows:
        if r["hand"] in hands and seen[r["hand"]] < limit:
            seen[r["hand"]] += 1
            out.append({"hand": r["hand"], "seat": ("SB", "BB")[r["seat"] - 1], "infoset": r["infoset"],
                        "owner": r["owner"], "actions": [NAMES[a] for a in r["actions"]],
                        "probs": [round(p, 3) for p in _stored(r)],
                        "q_bb": {NAMES[a]: round(v, 2) for a, v in r["q_adj"].items()},
                        "ends": {NAMES[a]: e for a, e in r["ends"].items()}})
    return out


_JOB: tuple | None = None  # (learned, champion, cfg, table name, rules iterations, luck) set before forking


def _chunk(span: tuple[int, int]) -> list[dict]:
    learned, champion, cfg, name, iterations, luck = _JOB
    rules = None
    if name == "rules":
        from .rules_bot import RulesBot
        rules = RulesBot(iterations)
    try:
        bot = SeededBot(learned, champion, SEED)
        rows = spots(bot, table_policy(name, rules.choose if rules else None), cfg, span[0], span[1], SEED, luck)
    finally:
        if rules is not None:
            rules.close()
    for r in rows:
        if r["probs"] is None:
            r["fallback"] = None  # filled below in the parent (pot odds needs the state)
    return rows


def run(learned: dict, champion: dict, cfg: Config, table: str, deals: int, workers: int, iterations: int = 1500,
        luck: int = LUCK) -> list[dict]:
    global _JOB
    _JOB = (learned, champion, cfg, table, iterations, luck)
    size = max(1, deals // (workers * 4))
    spans = [(start, min(size, deals - start)) for start in range(0, deals, size)]
    if workers <= 1:
        rows = [r for s in spans for r in _chunk(s)]
    else:
        with multiprocessing.get_context("fork").Pool(workers) as pool:
            rows = [r for part in pool.map(_chunk, spans) for r in part]
    for r in rows:
        if r["probs"] is None:  # the no-row equity fallback: rebuild the spot to see its single action
            deal = Deal.random(random.Random(SEED * 1_000_003 + r["deal"]), cfg.players)
            state = State(deal, cfg)
            for a in r["infoset"].split(":", 2)[2]:
                state = state.apply(a)
            r["fallback"] = pot_odds_action(state, r["seat"])
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--champion", type=Path, required=True, help="the 3-player champion the run started from")
    parser.add_argument("--strategy", type=Path, default=None,
                        help="a frozen scored bot (a workdir's strategy.pkl, .xz or not); default: the champion alone")
    parser.add_argument("--table", choices=("tag", "counter", "rules", "lag", "pool"), default="tag")
    parser.add_argument("--deals", type=int, default=3000)
    parser.add_argument("--workers", type=int, default=max(1, (multiprocessing.cpu_count() or 2) - 0))
    parser.add_argument("--luck-samples", type=int, default=LUCK)
    parser.add_argument("--rules-iterations", type=int, default=1500)
    parser.add_argument("--out", type=Path, default=None, help="write the report (and the traces) as JSON")
    parser.add_argument("--rows", type=Path, default=None, help="also write every spot as JSON lines")
    args = parser.parse_args()

    champion, cfg = load(args.champion)
    if cfg.players != 3:
        raise SystemExit("the blind-spot replay is for the 3-player bot")
    learned: dict = {}
    if args.strategy is not None:
        merged, _ = load(args.strategy)
        learned = {k: v for k, v in merged.items() if champion.get(k) != v}
    started = time.time()
    rows = run(learned, champion, cfg, args.table, args.deals, args.workers, args.rules_iterations, args.luck_samples)
    result = {"table": args.table, "learned_rows": len(learned), "minutes": round((time.time() - started) / 60, 1),
              **report(rows, args.deals), "traces": trace(rows)}
    text = json.dumps(result, indent=1, ensure_ascii=False)
    if args.out:
        args.out.write_text(text)
    if args.rows:
        args.rows.write_text("\n".join(json.dumps(r) for r in rows))
    print(text)


if __name__ == "__main__":
    main()
