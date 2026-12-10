"""Trained bot against the advisor's rules + EV model, on the same tests.

* ``rules_rows`` scores the rules bot like ``cotrain.champion.measure`` scores a trained strategy: the rule-based
  field, bots that bet off-tree sizes and a best attacker trained against it, so ``champion.composite_ev`` applies
  to both unchanged.
* ``head_to_head_chunk`` plays them against each other (one subject, two fillers, both ways round). At every
  decision of the subject it also asks the other bot what it would do, which gives the disagreement figures.
* Timings: seconds per decision of each bot as played.
"""

from __future__ import annotations

import math
import random
import time
from collections import Counter
from dataclasses import dataclass, field

from .adversaries import Attacker, match_offtree_policy
from .agent import StrategyAgent, pot_odds_action
from .bots import Policy, standard_bots
from .evaluate import match
from .game import ALL_IN, CALL, FOLD, Config, State
from .rules_bot import RulesBot, resolve

STREETS = ("preflop", "flop", "turn", "river")
CATEGORIES = ("fold", "call", "raise", "all-in")


def category(action: str) -> str:
    return {FOLD: "fold", CALL: "call", ALL_IN: "all-in"}.get(action, "raise")


def pooled(parts: list[tuple[float, float, int]]) -> tuple[float, float]:
    """Mean and standard error of independent runs ``(mean, se, deals)``, weighted by deals."""
    total = sum(n for _, _, n in parts)
    mean = sum(m * n for m, _, n in parts) / total
    return mean, math.sqrt(sum((se * n) ** 2 for _, se, n in parts)) / total


# -- the rules bot on the champion's tests ---------------------------------------------------------------------
def rules_base_rows(rules: RulesBot, cfg: Config, hands: int, equity_samples: int, field_tables: tuple[str, ...]) -> list[dict]:
    """Field and off-tree rows (fast), shaped like ``champion.measure``'s for the stateless rules bot."""
    from .evaluate import TABLES

    bots = standard_bots(random.Random(7))
    rows = []
    for table in field_tables:
        mean, se = match(rules.choose, [bots[k] for k in TABLES[table]], hands, cfg, seed=1, equity_samples=equity_samples)
        rows.append({"table": table, "role": "field", "mean": round(mean, 2), "se": round(se, 2), "hands": hands})
    mean, se = match_offtree_policy(rules.choose, cfg, hands, seed=1, equity_samples=equity_samples)
    rows.append({"table": "2 off-tree sizers", "role": "offtree", "mean": round(mean, 2), "se": round(se, 2), "hands": hands})
    return rows


def rules_attacker_row(rules: RulesBot, cfg: Config, hands: int, attack_iterations: int, equity_samples: int) -> dict:
    """The rules bot's own result against an attacker trained against it (slow: every attacker traversal asks the advisor)."""
    attacker = Attacker(cfg, rules.choose, seed=4)
    attacker.train(attack_iterations)
    agent = StrategyAgent(attacker.strategy(), seed=3)
    others = cfg.players - 1
    gain, se = match(agent.choose, [rules.choose] * others, hands, cfg, seed=2, equity_samples=equity_samples)
    return {"table": "vs best attacker", "role": "attacker", "mean": round(-gain / others, 2), "se": round(se / others, 2),
            "hands": hands, "attacker_gain": round(gain, 2), "attack_iterations": attack_iterations,
            "attacker_fallback": round(agent.fallback_rate, 3)}


def rules_rows(rules: RulesBot, cfg: Config, hands: int, attack_iterations: int, equity_samples: int,
               field_tables: tuple[str, ...]) -> list[dict]:
    """All rows for the rules bot, as ``champion.measure`` gives them (so ``champion.composite_ev`` applies to both)."""
    rows = rules_base_rows(rules, cfg, hands, equity_samples, field_tables)
    if attack_iterations > 0:
        rows.insert(len(field_tables), rules_attacker_row(rules, cfg, hands, attack_iterations, equity_samples))
    return rows


# -- timing and disagreement ---------------------------------------------------------------------------------------
@dataclass
class Clock:
    """Wall time and count of the decisions of one bot (single-action spots are not decisions)."""
    seconds: float = 0.0
    decisions: int = 0

    def wrap(self, policy: Policy) -> Policy:
        def timed(state: State, player: int) -> str:
            if len(state.legal_actions()) == 1:
                return policy(state, player)
            t0 = time.perf_counter()
            action = policy(state, player)
            self.seconds += time.perf_counter() - t0
            self.decisions += 1
            return action
        return timed


@dataclass
class Disagreement:
    """Counts of spots where the trained bot's headline (its most likely action) and the rules bot's differ."""
    spots: int = 0
    exact: int = 0
    same_category: int = 0
    mixed_agreement: float = 0.0  # the probability the trained bot gives to the rules bot's action, summed over spots
    by_street: dict[str, list[int]] = field(default_factory=lambda: {s: [0, 0, 0] for s in STREETS})  # spots, exact, category
    confusion: Counter = field(default_factory=Counter)  # (rules category, trained category) -> spots
    unseen: int = 0  # spots the trained bot had no strategy for (it played its equity fallback)

    def observe(self, state: State, trained: str, probs: dict[str, float] | None, rules: str) -> None:
        self.spots += 1
        self.exact += trained == rules
        self.same_category += category(trained) == category(rules)
        self.mixed_agreement += probs.get(rules, 0.0) if probs else float(trained == rules)
        self.unseen += probs is None
        row = self.by_street[STREETS[state.street]]
        row[0] += 1
        row[1] += trained == rules
        row[2] += category(trained) == category(rules)
        self.confusion[(category(rules), category(trained))] += 1

    def to_json(self) -> dict:
        return {"spots": self.spots, "exact": self.exact, "same_category": self.same_category,
                "mixed_agreement": round(self.mixed_agreement, 3), "unseen": self.unseen,
                "by_street": {s: v for s, v in self.by_street.items()},
                "confusion": {f"{r}|{t}": n for (r, t), n in sorted(self.confusion.items())}}

    @classmethod
    def merge(cls, docs: list[dict]) -> dict:
        total = cls()
        for d in docs:
            total.spots += d["spots"]; total.exact += d["exact"]; total.same_category += d["same_category"]  # noqa: E702
            total.mixed_agreement += d["mixed_agreement"]; total.unseen += d["unseen"]  # noqa: E702
            for s, v in d["by_street"].items():
                for i in range(3):
                    total.by_street[s][i] += v[i]
            for key, n in d["confusion"].items():
                r, t = key.split("|")
                total.confusion[(r, t)] += n
        return total.to_json()


def trained_headline(agent: StrategyAgent, state: State, player: int) -> tuple[str, dict[str, float] | None]:
    """The trained bot's most likely action and its whole mix (``None`` when it has no strategy here)."""
    actions = state.legal_actions()
    probs = agent.strategy.get(state.infoset(player))
    if probs is None or len(probs) != len(actions):
        return pot_odds_action(state, player), None
    best = max(range(len(actions)), key=probs.__getitem__)
    return actions[best], dict(zip(actions, probs))


def head_to_head_chunk(strategy: dict[str, list[float]], rules: RulesBot, cfg: Config, hands: int, seed: int,
                       equity_samples: int) -> dict:
    """One chunk: ``hands`` deals with the trained bot as subject against two rules bots, and the other way round.

    ``trained_subject`` / ``rules_subject`` are the subject's bb/100 and standard error against two copies of the
    other bot; ``disagreement`` counts the spots the subject met, as seen by both bots."""
    agent = StrategyAgent(strategy, seed=5)
    trained_clock, rules_clock = Clock(), Clock()
    disagreement = Disagreement()

    def watched(subject: str) -> Policy:
        """The subject's policy; every real decision is also put to the other bot and compared."""
        def policy(state: State, player: int) -> str:
            if len(state.legal_actions()) == 1:
                return state.legal_actions()[0]
            trained, probs = trained_headline(agent, state, player)
            ruled = resolve(state, rules.headline(state, player))
            disagreement.observe(state, trained, probs, ruled)
            return trained_play(state, player) if subject == "trained" else ruled
        return policy

    trained_play = trained_clock.wrap(agent.choose)
    rules_play = rules_clock.wrap(rules.choose)
    a_mean, a_se = match(watched("trained"), [rules_play] * (cfg.players - 1), hands, cfg, seed, equity_samples)
    b_mean, b_se = match(watched("rules"), [trained_play] * (cfg.players - 1), hands, cfg, seed + 1, equity_samples)
    return {"hands": hands, "seed": seed,
            "trained_subject": {"mean": a_mean, "se": a_se}, "rules_subject": {"mean": b_mean, "se": b_se},
            "disagreement": disagreement.to_json(),
            "trained_seconds": trained_clock.seconds, "trained_decisions": trained_clock.decisions,
            "rules_decisions": rules.decisions, "rules_hits": rules.hits, "rules_worker_ms": rules.worker_ms}


def edge(chunks: list[dict]) -> dict:
    """Trained bot's edge over the rules bot per seat, bb/100, from both directions.

    With one subject against two fillers the subject wins ``x`` and each filler ``-x/2``, so the subject's edge over a
    filler is ``1.5 x``; the rules subject's result counts against the trained bot."""
    a = pooled([(c["trained_subject"]["mean"], c["trained_subject"]["se"], c["hands"]) for c in chunks])
    b = pooled([(c["rules_subject"]["mean"], c["rules_subject"]["se"], c["hands"]) for c in chunks])
    mean = (1.5 * a[0] - 1.5 * b[0]) / 2
    se = 1.5 * math.hypot(a[1], b[1]) / 2
    return {"trained_subject": {"mean": round(a[0], 2), "se": round(a[1], 2)},
            "rules_subject": {"mean": round(b[0], 2), "se": round(b[1], 2)},
            "edge": {"mean": round(mean, 2), "se": round(se, 2)}, "hands": sum(c["hands"] for c in chunks)}


def page_timing(cfg: Config, spots: int = 120, page_iterations: int = 8000, seed: int = 3) -> dict:
    """Milliseconds per advisor decision at the benchmark's iteration count and at the web page's, on the same spots.

    Spots come from the rules bot playing two calling stations; nothing is cached."""
    from .game import Deal

    rng = random.Random(seed)
    bots = standard_bots(random.Random(7))
    probe = RulesBot(cache=False)
    states: list[tuple[State, int]] = []

    def collect(state: State, player: int) -> str:
        if len(states) < spots and len(state.legal_actions()) > 1:
            states.append((state, player))
        return probe.choose(state, player)

    from .evaluate import play
    while len(states) < spots:
        deal = Deal.random(rng, cfg.players)
        play(deal, [collect, bots["station"], bots["station"]], cfg)
    probe.close()
    out = {"spots": len(states)}
    for name, iterations in (("benchmark", probe.worker_iterations), ("page", page_iterations)):
        bot = RulesBot(iterations, cache=False)
        for state, player in states:
            bot.headline(state, player)
        out[f"{name}_iterations"] = iterations
        out[f"{name}_ms"] = round(bot.ms_per_decision(), 2)
        bot.close()
    return out
