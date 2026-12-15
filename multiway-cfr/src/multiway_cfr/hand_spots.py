"""After play only: extra training of the 6-max bot on the spots of the player's own recorded hands.

Reads the hands that ``poker-advisor/tools/session-review/export-hands.js`` writes (the same file ``session_bot``
replays) and gives the bot more CFR traversals on exactly those spots: each traversal takes one recorded hand, seats
the bot where the player sat at that table (missing early seats fold, as in ``session_bot``), deals the player's
own two cards and the board cards that were seen (the rest at random), and lets the bot try every action at each of
its turns against opponents that play like the player's real tables (``styles.RealPool`` by default). Stacks are
the bot's usual 100 big blinds, so what it learns fits the rest of its table.

It continues from the bot it is given, it does not start over: a spot's row starts from the bot's old choice
(``--prior`` big blinds of regret for it), so a row changes only when the new traversals show another action doing
better by at least ``--margin`` big blinds per visit, and only rows visited at least ``--min-visits`` times are
written. Out of every five hands one is kept out of
training (``--holdout``, picked by the hand's id, so the split is the same each run); the report compares the old
and the new bot on the kept-out hands, which shows whether the change carries over to hands it was not trained on
rather than just fitting the trained ones. It also compares both bots at duplicate tables of the scripted opponents
(the real-table opponent, the TAG regular, the aggro station), so a gain on the player's tables that costs too much
elsewhere is visible.

    PYTHONPATH=src python3 -m multiway_cfr.hand_spots /tmp/hands.json \\
        --strategy ~/poker-bot/strategy.pkl --champion ~/poker-bot/champion.pkl --out ~/poker-bot/strategy-hands.pkl

First result (December 2026, 297 hands, an older 6-max bot, 120,000 traversals): no gain. On the kept-out hands the
new bot scored the same as the old one; at the duplicate tables it lost a little at the real-table opponent and the
aggro station whatever the opponents and margins tried. A few hundred spots give each row too few visits to beat the
noise of random opponent cards, so the run is kept as a check to repeat when more hands are recorded, not as a fix.

Nothing here runs while anyone plays and nothing is sent anywhere.
"""

from __future__ import annotations

import argparse
import json
import pickle
import random
import time
import zlib
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

from . import coarse
from . import abstraction, playstats, safe_pickle
from .agent import lookup
from .blackrain import BlackRainTag
from .evaluate import summarise
from .exploit import Exploiter, Overlay
from .game import CALL, FOLD, Config, State
from .hybrid import Hybrid, gains_adjusted, load
from .session_bot import SEATS, Bot, Unplayable, engine_seats, make_deal, report, run
from .styles import AggroStation, RealPool

VILLAINS = {"real": RealPool, "tag": BlackRainTag, "aggro": AggroStation}
SCORE_SEED = 2024


@dataclass(frozen=True)
class Spot:
    hand: dict
    hero: int  # the player's engine seat
    present: frozenset[int]  # engine seats someone sat in


def spot_of(hand: dict) -> Spot:
    to_engine = engine_seats(hand)
    hero_i = next(i for i, s in enumerate(hand["seats"]) if s["hero"])
    if not hand.get("hole") or len(hand["hole"]) != 4:
        raise Unplayable("cards not read")
    return Spot(hand, to_engine[hero_i], frozenset(to_engine.values()))


def held_out(hand: dict, share: float) -> bool:
    """Whether a hand is kept out of training: the same answer every run, from the hand's id."""
    key = f"{hand.get('uid') or hand.get('file')}|{hand.get('n')}".encode()
    return zlib.crc32(key) % 1000 < share * 1000


def split(hands: list[dict], share: float) -> tuple[list[Spot], list[dict], dict[str, int]]:
    """``(training spots, kept-out hands, reasons hands were left out)``."""
    train, kept, left = [], [], Counter()
    for hand in hands:
        if held_out(hand, share):
            kept.append(hand)
            continue
        try:
            train.append(spot_of(hand))
        except Unplayable as why:
            left[str(why)] += 1
    return train, kept, dict(left)


def seated(villain, present: frozenset[int]):
    """``villain`` in the seats someone sat in; an empty seat folds (or checks when it cannot fold)."""
    def choose(state: State, player: int) -> str:
        if player in present:
            return villain(state, player)
        return FOLD if FOLD in state.legal_actions() else CALL
    return choose


def parse_villains(text: str) -> list[tuple[float, str]]:
    out = []
    for part in text.split(","):
        name, _, weight = part.strip().partition("=")
        if name not in VILLAINS:
            raise SystemExit(f"unknown opponent {name!r}; choose from {', '.join(VILLAINS)}")
        out.append((float(weight or 1.0), name))
    total = sum(w for w, _ in out)
    return [(w / total, name) for w, name in out]


class SpotTrainer(Exploiter):
    """``Exploiter`` whose traversals start from the recorded spots instead of random deals, for whichever seat the
    player sat in, against ``villains`` (weighted), with each new row seeded from the old strategy's choice."""

    def __init__(self, cfg: Config, spots: list[Spot], villains: list[tuple[float, str]], old: dict,
                 prior_bb: float = 20.0, seed: int = 0, prune_prob: float = 0.0) -> None:
        super().__init__(cfg, None, None, 0, 1.0, seed=seed, prune_prob=prune_prob)
        self.spots, self.old, self.prior = spots, old, prior_bb * cfg.big_blind
        self.villains = [(w, VILLAINS[name](seed=seed + 7 + i)) for i, (w, name) in enumerate(villains)]

    def _villain(self):
        draw = self.rng.random()
        for weight, policy in self.villains:
            if draw < weight:
                return policy
            draw -= weight
        return self.villains[-1][1]

    def train(self, iterations: int) -> None:
        for _ in range(iterations):
            self.iteration += 1
            spot = self.spots[self.rng.randrange(len(self.spots))]
            self.target = seated(self._villain().choose, spot.present)
            state = State(make_deal(spot.hand, spot.hero, self.rng), self.cfg)
            self._traverse(state, spot.hero, 1.0)

    def _traverse(self, state: State, seat: int, reach: float) -> float:
        if self.prior and not state.is_terminal() and state.to_move == seat:
            key = self.row_key(state, seat)
            if self.visits[key] == 0:
                self._seed(state, seat)
        return super()._traverse(state, seat, reach)

    def _seed(self, state: State, seat: int) -> None:
        n = len(state.legal_actions())
        row = coarse.row_for(self.old, state, seat, n)
        if row is None:
            return
        group, bucket = state.infoset_parts(seat)
        _, off = self.nodes.locate(group, bucket, n)
        regret = self.nodes.regret
        if any(regret[off + i] for i in range(n)):
            return
        total = sum(row) or 1.0
        for i, p in enumerate(row):
            regret[off + i] = self.prior * p / total

    def confident(self, min_visits: int, margin_bb: float) -> dict[str, list[float]]:
        """Greedy rows for spots visited at least ``min_visits`` times; where the greedy choice differs from the old
        strategy's, it is kept only when its regret leads the old choice's by ``margin_bb`` big blinds per visit
        (traversals against random opponent cards are noisy, and a row flipped by noise costs chips)."""
        out, limit = {}, margin_bb * self.cfg.big_blind
        for name, (regret, _) in self.nodes.pairs():
            visits = self.visits[name]
            n = len(regret)
            if visits < min_visits or n < 2 or max(regret) <= 0.0:
                continue
            best = max(range(n), key=regret.__getitem__)
            before = lookup(self.old, name, n)
            if before is not None:
                was = max(range(n), key=before.__getitem__)
                if was != best and (regret[best] - regret[was]) / visits < limit:
                    best = was
            out[name] = [1.0 if i == best else 0.0 for i in range(n)]
        return out


def merge(old: dict, rows: dict) -> tuple[dict, dict[str, int]]:
    """The old strategy with ``rows`` written over it, and how many rows were new or changed their choice."""
    new, counts = dict(old), Counter()
    for key, row in rows.items():
        before = lookup(old, key, len(row))
        street = key.split(":", 2)[2].count("/")
        where = "preflop" if street == 0 else "postflop"
        if before is None:
            counts[f"{where}_new"] += 1
        elif max(range(len(row)), key=row.__getitem__) != max(range(len(before)), key=before.__getitem__):
            counts[f"{where}_changed"] += 1
        else:
            counts[f"{where}_same"] += 1
        new[key] = row
    return new, dict(counts)


def duplicate(rows: dict, champion: dict, cfg3: Config, cfg: Config, table, deals: int, seed: int) -> tuple[float, float]:
    bot = Overlay(rows, Hybrid(champion, cfg3, BlackRainTag(seed=13).choose).choose)
    raw, _ = gains_adjusted(bot.choose, table, cfg, deals, seed, 32, 0)
    return summarise(raw)


def compare(old: dict, new: dict, champion: dict, cfg3: Config, cfg: Config, kept: list[dict], train: list[Spot],
            deals: int, seed: int) -> str:
    lines = []
    for name, hands in (("kept out of training", kept), ("trained on", [s.hand for s in train])):
        results = {}
        for label, rows in (("old", old), ("new", new)):
            bot = Bot(rows, champion, cfg3, cfg)
            res = run(hands, bot, seed)
            n = len(res["rows"])
            results[label] = (n, sum(r["bot_fair"] for r in res["rows"]), sum(r["actual"] for r in res["rows"]))
            if label == "new" and name.startswith("kept"):
                detail = report(res, bot, top_n=5)
        n, old_fair, actual = results["old"]
        _, new_fair, _ = results["new"]
        if n:
            lines.append(f"{name}: {n} hands, you {actual:+.1f} bb; old bot {old_fair:+.1f} bb "
                         f"({100 * old_fair / n:+.1f} bb/100), new bot {new_fair:+.1f} bb ({100 * new_fair / n:+.1f} bb/100), "
                         f"change {new_fair - old_fair:+.1f} bb (luck-evened estimate)")
    if deals:
        lines.append("")
        lines.append(f"duplicate tables, {deals} deals each (bb/100 over the scripted player in the bot's seat):")
        for name, cls, offset in (("real tables", RealPool, 0), ("TAG regulars", BlackRainTag, 1), ("aggro station", AggroStation, 2)):
            table = cls(seed=7).choose
            o = duplicate(old, champion, cfg3, cfg, table, deals, seed + offset)
            w = duplicate(new, champion, cfg3, cfg, table, deals, seed + offset)
            lines.append(f"  {name:<14} old {o[0]:+7.1f} ± {o[1]:.1f}   new {w[0]:+7.1f} ± {w[1]:.1f}")
        for label, rows in (("old", old), ("new", new)):
            bot = Overlay(rows, Hybrid(champion, cfg3, BlackRainTag(seed=13).choose).choose)
            stats = playstats.observe(bot.choose, RealPool(seed=7).choose, cfg, deals, seed=seed + 9)
            pf = stats["by_position"]
            lines.append(f"  {label} bot at the real tables: {playstats.line(stats)}; VPIP by seat "
                         + ", ".join(f"{k} {v['vpip']:.0f}" for k, v in pf.items()))
    if kept:
        lines += ["", "the new bot on the kept-out hands:", detail]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("hands", type=Path, help="JSON from export-hands.js")
    parser.add_argument("--strategy", type=Path, required=True, help="strategy.pkl of the 6-max run (kept unchanged)")
    parser.add_argument("--champion", type=Path, required=True, help="the 3-player champion the run started from")
    parser.add_argument("--out", type=Path, required=True, help="where to write the new strategy")
    parser.add_argument("--iterations", type=int, default=120000, help="traversals over the recorded spots")
    parser.add_argument("--villains", default="real=0.6,tag=0.2,aggro=0.2", help="opponents and weights, e.g. real=0.7,tag=0.15,aggro=0.15")
    parser.add_argument("--holdout", type=float, default=0.2, help="share of hands kept out of training")
    parser.add_argument("--prior", type=float, default=20.0,
                        help="big blinds of regret a row starts with for the old choice (0: start empty)")
    parser.add_argument("--min-visits", type=int, default=100)
    parser.add_argument("--margin", type=float, default=1.5,
                        help="big blinds per visit a new choice must lead the old one by to replace it")
    parser.add_argument("--score-deals", type=int, default=1500, help="deals per duplicate table (0 skips)")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    hands = json.loads(args.hands.read_text())["hands"]
    state = safe_pickle.loads(args.strategy.read_bytes())
    if state.get("abstraction") != abstraction.signature():
        raise SystemExit(f"{args.strategy} was trained under another card abstraction")
    champion, cfg3 = load(args.champion)
    cfg = replace(cfg3, **{k: v for k, v in state["cfg"].items() if k in ("players", "open_bb")})
    if cfg.players != SEATS:
        raise SystemExit(f"{args.strategy} is a {cfg.players}-player bot; this is for the 6-player one")
    old = state["strategy"]
    train, kept, left = split(hands, args.holdout)
    if not train:
        raise SystemExit("no recorded hand could be put on the 6-seat game")
    print(f"{len(train)} hands to train on, {len(kept)} kept out" + (f", left out: {left}" if left else ""), flush=True)

    trainer = SpotTrainer(cfg, train, parse_villains(args.villains), old, args.prior, args.seed)
    start, step = time.time(), max(1, args.iterations // 10)
    for done in range(0, args.iterations, step):
        trainer.train(min(step, args.iterations - done))
        print(f"  {trainer.iteration} traversals, {time.time() - start:.0f}s", flush=True)
    rows = trainer.confident(args.min_visits, args.margin)
    new, counts = merge(old, rows)
    print(f"rows written: {len(rows)} ({counts})", flush=True)

    out = dict(state)
    out["strategy"] = new
    out["hand_spots"] = {"hands": len(train), "kept_out": len(kept), "iterations": args.iterations,
                         "villains": args.villains, "prior": args.prior, "min_visits": args.min_visits, "margin": args.margin,
                         "rows": counts, "at": time.strftime("%Y-%m-%d %H:%M")}
    tmp = args.out.with_suffix(".tmp")
    tmp.write_bytes(pickle.dumps(out, protocol=pickle.HIGHEST_PROTOCOL))
    tmp.replace(args.out)
    print(f"wrote {args.out}", flush=True)
    print()
    print(compare(old, new, champion, cfg3, cfg, kept, train, args.score_deals, args.seed))


if __name__ == "__main__":
    main()
