"""Check the duplicate scores and take them apart: where does the bot's win against a table come from?

The checks, on the same deals and seeds the scorer uses:

- **zero sum**: every replay of every deal nets exactly zero over the seats, raw and with the board-luck correction;
- **same cards**: each comparison plays the bot's replay and the table's own replay of one deal, and the audit's
  total equals the scorer's own number (``hybrid.gains_adjusted``) on those deals;
- **baseline identity**: a table compared with itself scores exactly zero (``identity``).

Uncalled chips and all-in settling are covered by unit tests (``tests/test_audit.py``).

The split shows the bot's gain over the table's own player in the same seat (bb/100, per deal averaged over the
seats, like the score) by seat, by who made the bot's decisions in that replay (learned rows, the champion's rows,
rules + EV at a bigger table, or the no-row equity fallback), by hands where the bot re-raised from a blind, and how
much of the total the biggest pots carry.

    python -m multiway_cfr.audit --champion champion.pkl.xz --strategy frozen.pkl --table tag --deals 1500
    python -m multiway_cfr.audit --champion champion.pkl.xz --strategy frozen9.pkl --players 9 --base tag --table tag

Reading only: it writes nothing but the report it prints (and ``--out`` JSON when asked).
"""

from __future__ import annotations

import argparse
import json
import math
import random
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

from . import coarse
from .agent import StrategyAgent
from .blackrain import BlackRainTag
from .bots import Policy
from .evaluate import play_adjusted
from .game import CALL, FOLD, Config, Deal, State
from .hybrid import Hybrid, gains_adjusted, load
from .styles import CounterTag, LooseAggressive, Population

SCORE_SEED = 1000  # exploit.SCORE_SEED; the offsets match the scorer's for each table
SCORE_EQUITY = 32
TABLE_SEEDS = {"rules": 0, "tag": 1, "pool": 2, "lag": 4, "counter": 1}  # counter shares the TAG's deals
POSITIONS_3 = ("BTN", "SB", "BB")


def position(players: int, seat: int) -> str:
    """Seat 0 is the button, 1 and 2 the blinds, then UTG onwards (UTG, UTG+1, ..., HJ, CO at the end)."""
    if players == 3 or seat < 3:
        return POSITIONS_3[seat]
    names = ["UTG"] + [f"UTG+{i}" for i in range(1, players - 5)] + ["HJ", "CO"]
    return names[seat - 3]


class Owned:
    """The scored bot (learned rows over the champion, or over the 9-max hybrid), remembering who made each decision
    it takes: ``learned`` (a row the exploit trainer learned), ``champion`` (the champion's own row), ``fallback`` (the
    bigger table's base, rules + EV or the TAG, where a hand is not 3-handed) or ``no_row`` (the equity fallback for a spot with no row)."""

    def __init__(self, learned: dict, champion: dict, cfg3: Config, cfg: Config, rest: Policy | None) -> None:
        self.learned = StrategyAgent(learned, seed=5)
        self.owners: list[str] = []
        if cfg.players == cfg3.players:
            self.base = StrategyAgent(champion, seed=5)
            self.hybrid = None
        else:
            if rest is None:
                raise ValueError("a bigger table needs the fallback policy (rules + EV or the TAG)")
            self.hybrid = Hybrid(champion, cfg3, self._rest(rest), seed=5)
            self.base = self.hybrid.agent
        self._handed = False

    def _rest(self, rest: Policy) -> Policy:
        def handed(state: State, player: int) -> str:
            self._handed = True
            return rest(state, player)
        return handed

    def choose(self, state: State, player: int) -> str:
        actions = state.legal_actions()
        if len(actions) == 1:
            return actions[0]
        row = coarse.row_for(self.learned.strategy, state, player, len(actions))
        if row is not None:  # Overlay: learned rows first (exact or coarse key)
            self.owners.append("learned")
            return self.learned.rng.choices(actions, weights=row)[0]
        before, self._handed = self.base.fallbacks, False
        action = self.hybrid.choose(state, player) if self.hybrid else self.base.choose(state, player)
        self.owners.append("fallback" if self._handed else "no_row" if self.base.fallbacks > before else "champion")
        return action

    __call__ = choose


def table_policy(name: str, rules: Policy | None = None) -> Policy:
    """The rule table the scorer uses for ``name`` (the same seeds as ``exploit._*_duplicate``)."""
    if name == "tag":
        return BlackRainTag(seed=7).choose
    if name == "lag":
        return LooseAggressive(seed=7).choose
    if name == "pool":
        return Population(seed=11).choose
    if name == "counter":
        return CounterTag(seed=7).choose
    if name == "rules":
        if rules is None:
            raise ValueError("the rules table needs the rules + EV bot")
        return rules
    raise ValueError(f"unknown table {name}")


def _play(deal: Deal, policies: list[Policy], cfg: Config, settle: int, equity: int, luck: int, luck_seed: int
          ) -> tuple[list[float], list[float], State, dict[int, list[int]]]:
    """``play_adjusted`` that also returns the final state and, per seat, its preflop raise positions."""
    raises: dict[int, list[int]] = defaultdict(list)
    count = [0]

    def watched(p: int) -> Policy:
        def choose(state: State, player: int) -> str:
            action = policies[p](state, player)
            if state.street == 0 and action not in (FOLD, CALL):
                count[0] += 1
                raises[player].append(count[0])
            return action
        return choose

    final: list[State] = []

    def last(p: int) -> Policy:
        inner = watched(p)

        def choose(state: State, player: int) -> str:
            action = inner(state, player)
            final[:] = [state.apply(action)]
            return action
        return choose

    raw, adjusted = play_adjusted(deal, [last(p) for p in range(cfg.players)], cfg, random.Random(settle), equity,
                                  luck, luck_seed)
    return raw, adjusted, final[0] if final else State(deal, cfg), raises


def replays(bot: Owned, table: Policy, cfg: Config, deals: int, seed: int, equity: int = SCORE_EQUITY,
            luck: int = 0) -> list[dict]:
    """One record per deal and seat: the bot's gain over the table's own player in that seat (raw and luck-adjusted,
    in big blinds), the final pot, who made the bot's decisions and whether it re-raised from a blind. Same deals,
    seeds and settling as ``hybrid.gains_adjusted``, so the records add up to the scorer's own number."""
    rng = random.Random(seed)
    out = []
    for i in range(deals):
        deal = Deal.random(rng, cfg.players)
        settle = seed * 1_000_003 + i
        base_raw, base_adj, base_state, _ = _play(deal, [table] * cfg.players, cfg, settle, equity, luck, settle)
        _check_zero(base_raw, base_adj, i, "table")
        for seat in range(cfg.players):
            bot.owners = []
            policies = [bot.choose if p == seat else table for p in range(cfg.players)]
            raw, adj, state, raises = _play(deal, policies, cfg, settle, equity, luck, settle)
            _check_zero(raw, adj, i, f"bot in seat {seat}")
            owners = sorted(set(bot.owners))
            out.append({"deal": i, "seat": seat, "gain": (raw[seat] - base_raw[seat]) / cfg.big_blind,
                        "gain_adj": (adj[seat] - base_adj[seat]) / cfg.big_blind,
                        "pot": max(state.pot, base_state.pot) / cfg.big_blind, "owners": owners,
                        "blind_3bet": seat in (1, 2) and 2 in raises.get(seat, []),
                        "same_play": state.history == base_state.history})
    return out


def _check_zero(raw: list[float], adjusted: list[float], deal: int, who: str) -> None:
    if abs(sum(raw)) > 1e-6 or abs(sum(adjusted)) > 1e-6:
        raise AssertionError(f"deal {deal} ({who}) does not net to zero: raw {sum(raw)}, adjusted {sum(adjusted)}")


def _mean_se(values: list[float]) -> tuple[float, float]:
    if not values:
        return 0.0, 0.0
    mean = sum(values) / len(values)
    var = sum((v - mean) ** 2 for v in values) / max(len(values) - 1, 1)
    return mean * 100, math.sqrt(var / len(values)) * 100


def report(records: list[dict], players: int, key: str = "gain_adj") -> dict:
    """The score and its parts, all in bb/100 on the score's scale (a part's ``share`` is its piece of the total)."""
    deals = max(r["deal"] for r in records) + 1
    per_deal = defaultdict(float)
    for r in records:
        per_deal[r["deal"]] += r[key] / players
    mean, se = _mean_se(list(per_deal.values()))
    total = sum(r[key] for r in records) / players / deals * 100  # equals mean

    def part(rows: list[dict]) -> dict:
        piece = sum(r[key] for r in rows) / players / deals * 100
        return {"bb100": round(piece, 2), "share": round(piece / total, 3) if total else None, "replays": len(rows)}

    by_seat = {position(players, s): part([r for r in records if r["seat"] == s]) for s in range(players)}
    # who made the bot's decisions in that replay (a replay where the bot only folded preflop counts its owner too)
    owner_rows: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        owners = r["owners"]
        name = ("no decision" if not owners else "fallback in it" if "fallback" in owners
                else "no-row fallback in it" if "no_row" in owners else "learned rows in it" if "learned" in owners
                else "champion rows only")
        owner_rows[name].append(r)
    by_owner = {k: part(v) for k, v in sorted(owner_rows.items())}
    pots = sorted((r for r in records if not r["same_play"]), key=lambda r: abs(r[key]), reverse=True)
    biggest = {}
    for frac in (0.01, 0.05, 0.10):
        n = max(1, round(len(records) * frac))
        biggest[f"top {frac:.0%} of replays by size of win or loss"] = part(pots[:n])
    big_pots = sorted(records, key=lambda r: r["pot"], reverse=True)
    for frac in (0.01, 0.05):
        n = max(1, round(len(records) * frac))
        biggest[f"top {frac:.0%} of replays by pot size"] = part(big_pots[:n])
    return {"deals": deals, "mean": round(mean, 2), "se": round(se, 2), "check_total": round(total, 2),
            "changed_replays": sum(not r["same_play"] for r in records), "replays": len(records),
            "by_seat": by_seat, "by_owner": by_owner, "blind_3bet": part([r for r in records if r["blind_3bet"]]),
            "biggest": biggest}


def identity(table: Policy, cfg: Config, deals: int, seed: int, equity: int = SCORE_EQUITY, luck: int = 0) -> float:
    """The table's gain over itself (``hybrid.gains_adjusted(table, table)``): exactly zero for a table whose players
    decide from the spot alone, as every rule player and rules + EV does."""
    raw, adjusted = gains_adjusted(table, table, cfg, deals, seed, equity, luck)
    return max(abs(sum(raw)), abs(sum(adjusted)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--champion", type=Path, required=True, help="the 3-player champion (as the trainer runs it)")
    parser.add_argument("--strategy", type=Path, default=None,
                        help="the scored bot: a workdir's strategy.pkl (default: the champion alone)")
    parser.add_argument("--players", type=int, default=3)
    parser.add_argument("--table", choices=sorted(TABLE_SEEDS), default="tag")
    parser.add_argument("--deals", type=int, default=1000)
    parser.add_argument("--luck-samples", type=int, default=200, help="as the trainers' --luck-samples (0: off)")
    parser.add_argument("--rules-iterations", type=int, default=1500)
    parser.add_argument("--base", choices=("rules", "tag"), default="rules",
                        help="at a bigger table, what plays the spots that are not 3-handed, as the trainer's --base")
    parser.add_argument("--trust-unsigned", action="store_true")
    parser.add_argument("--out", type=Path, default=None, help="also write the report as JSON")
    args = parser.parse_args()

    champion, cfg3 = load(args.champion, args.trust_unsigned)
    cfg = replace(cfg3, players=args.players)
    learned: dict = {}
    if args.strategy is not None:
        rows, _ = load(args.strategy)
        learned = {k: v for k, v in rows.items() if champion.get(k) != v} if cfg.players == cfg3.players else rows
    rules = None
    if args.table == "rules" or (cfg.players != cfg3.players and args.base == "rules"):
        from .rules_bot import RulesBot
        rules = RulesBot(args.rules_iterations)
    try:
        from .exploit import fallback
        rest = fallback(rules.choose if rules else None, args.base) if cfg.players != cfg3.players else None
        bot = Owned(learned, champion, cfg3, cfg, rest)
        table = table_policy(args.table, rules.choose if rules else None)
        seed = SCORE_SEED + TABLE_SEEDS[args.table]
        records = replays(bot, table, cfg, args.deals, seed, SCORE_EQUITY, args.luck_samples)
        result = {"table": args.table, "players": cfg.players, "learned_rows": len(learned),
                  **report(records, cfg.players, "gain_adj" if args.luck_samples else "gain")}
        if args.luck_samples:
            result["raw"] = {k: report(records, cfg.players, "gain")[k] for k in ("mean", "se")}
    finally:
        if rules is not None:
            rules.close()
    text = json.dumps(result, indent=2, ensure_ascii=False)
    print(text)
    if args.out:
        args.out.write_text(text)


if __name__ == "__main__":
    main()
