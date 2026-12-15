"""Benchmark a strategy at a simulated table against rule-based bots.

The agent is rotated through every seat on each deal (cards fixed), which removes
most card luck and positional bias. Results are bb/100 with a standard error over
deals. ``self-play`` sanity-checks the engine: all seats run the same strategy, so
the average must be zero.
"""

from __future__ import annotations

import argparse
import itertools
import math
import random
from pathlib import Path

from .agent import StrategyAgent
from .cards import evaluate
from .bots import Policy, standard_bots
from .game import Config, Deal, State
from .train import load_strategy

TABLES = {
    "2 stations": ("station", "station"),
    "2 random": ("random", "random"),
    "2 TAG": ("tag", "tag"),
    "2 maniacs": ("maniac", "maniac"),
    "station + TAG": ("station", "tag"),
    "TAG + maniac": ("tag", "maniac"),
}


def runouts(known: tuple[int, ...], dead: set[int], rng: random.Random, samples: int) -> list[tuple[int, ...]]:
    """Completions of a board of ``known`` cards to five: all of them when there are at most ``samples``, else a sample."""
    missing = 5 - len(known)
    deck = [c for c in range(52) if c not in dead]
    if missing == 0:
        return [known]
    if missing == 1 or math.comb(len(deck), missing) <= samples:
        return [known + extra for extra in itertools.combinations(deck, missing)]
    return [known + tuple(rng.sample(deck, missing)) for _ in range(samples)]


def final_utilities(state: State, rng: random.Random | None = None, samples: int = 0,
                    legacy_settle: bool = False) -> list[float]:
    """Net chips per seat. With ``samples`` > 0 a hand that ended all-in before the river is settled by the
    average share of the pot over unseen board completions instead of by the board that happened to fall
    (all-in equity), which removes the luck of the last cards from the benchmark.

    Every dealt hole card is dead, folded ones too: the real board comes from the rest of the deck, so this is the
    true expectation, and it matches ``equity`` (the luck correction). Before 15 Dec 2026 folded cards went back
    into the deck, which on a 6-max table moved a single all-in by up to ~30 bb; ``legacy_settle`` keeps that old
    settlement so old scores can be reproduced and the size of the bug measured."""
    n = state.cfg.players
    contenders = state.active()
    if samples <= 0 or len(contenders) < 2 or state.street == 3:
        return [state.utility(p) for p in range(n)]
    deal = state.deal
    known = deal.board[: (0, 3, 4, 5)[state.street]]
    holders = contenders if legacy_settle else range(n)
    dead = set(known) | {c for p in holders for c in deal.hole[p]}
    share = dict.fromkeys(contenders, 0.0)
    boards = runouts(known, dead, rng or random.Random(0), samples)
    for board in boards:
        scores = {p: evaluate(deal.hole[p] + board) for p in contenders}
        best = max(scores.values())
        winners = [p for p, s in scores.items() if s == best]
        for p in winners:
            share[p] += 1 / len(winners)
    pot = state.pot
    return [(share[p] / len(boards) * pot if p in share else 0.0) - state.invested[p] for p in range(n)]


def play(deal: Deal, policies: list[Policy], cfg: Config, rng: random.Random | None = None,
         equity_samples: int = 0) -> list[float]:
    return play_adjusted(deal, policies, cfg, rng, equity_samples)[0]


def equity(deal: Deal, contenders: list[int], street: int, rng: random.Random, samples: int) -> dict[int, float]:
    """Each contender's share of the pot at showdown over the boards that can still come, with the board known up
    to ``street`` (0 preflop .. 3 river). Every dealt hole card is dead, folded ones too: the real board is drawn
    from the rest of the deck, so this is the true expectation (exact when few boards remain, else a sample)."""
    known = deal.board[: (0, 3, 4, 5)[street]]
    dead = set(known) | {c for hole in deal.hole for c in hole}
    share = dict.fromkeys(contenders, 0.0)
    boards = runouts(known, dead, rng, samples)
    for board in boards:
        scores = {p: evaluate(deal.hole[p] + board) for p in contenders}
        best = max(scores.values())
        winners = [p for p, s in scores.items() if s == best]
        for p in winners:
            share[p] += 1 / len(winners)
    return {p: v / len(boards) for p, v in share.items()}


def play_adjusted(deal: Deal, policies: list[Policy], cfg: Config, rng: random.Random | None = None,
                  equity_samples: int = 0, luck_samples: int = 0, luck_seed: int = 0,
                  legacy_settle: bool = False) -> tuple[list[float], list[float]]:
    """``(net chips per seat, the same with board luck taken out)``.

    The luck term is a control variate in the spirit of AIVAT, with all-in equity as the value estimate: each time
    new board cards fall with two or more players in the hand, every contender is charged the change in their pot
    equity that the cards brought (``pot * (equity after - equity before)``, the pot and contenders as they stand
    when the cards fall). Given everything before the cards, that change averages exactly zero over the cards that
    could fall, so the adjusted result has the same expectation as the raw one, whatever the policies do; what it
    removes is the swing from who the board happened to favour. Identical play on the same deal gets identical
    corrections (the equity sample is seeded by ``luck_seed`` and the action history), so a duplicate comparison
    still cancels exactly. With ``luck_samples`` 0 the second list equals the first. ``legacy_settle``: see
    ``final_utilities``."""
    state = State(deal, cfg)
    n = cfg.players
    correction = [0.0] * n
    while not state.is_terminal():
        p = state.to_move
        before = state
        state = state.apply(policies[p](state, p))
        if luck_samples > 0 and state.street > before.street:
            contenders = state.active()
            if len(contenders) >= 2:
                draw = random.Random(f"{luck_seed}|{state.history}")
                was = equity(deal, contenders, before.street, draw, luck_samples)
                now = equity(deal, contenders, state.street, draw, luck_samples)
                for c in contenders:
                    correction[c] += state.pot * (now[c] - was[c])
    raw = final_utilities(state, rng, equity_samples, legacy_settle)
    return raw, [r - c for r, c in zip(raw, correction)]


def summarise(results: list[float]) -> tuple[float, float]:
    mean = sum(results) / len(results)
    var = sum((r - mean) ** 2 for r in results) / (len(results) - 1)
    return mean * 100, math.sqrt(var / len(results)) * 100


def match(agent: Policy, opponents: list[Policy], hands: int, cfg: Config,
          seed: int = 1, equity_samples: int = 0) -> tuple[float, float]:
    """Mean and standard error (bb/100) of the agent, averaged over all seats per deal.

    ``equity_samples`` > 0 scores all-in hands by equity (see ``final_utilities``)."""
    rng = random.Random(seed)
    equity_rng = random.Random(seed ^ 0xE0017)
    n = cfg.players
    results = []
    for _ in range(hands):
        deal = Deal.random(rng, n)
        total = 0.0
        for seat in range(n):
            others = iter(opponents[(seat + k) % len(opponents)] for k in range(n - 1))
            policies = [agent if p == seat else next(others) for p in range(n)]
            total += play(deal, policies, cfg, equity_rng, equity_samples)[seat]
        results.append(total / n / cfg.big_blind)
    return summarise(results)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("strategy", type=Path)
    parser.add_argument("--hands", type=int, default=2000, help="deals per table (each played from every seat)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--equity-samples", type=int, default=0,
                        help="score all-in hands by equity over this many sampled board completions (0 = actual board)")
    args = parser.parse_args()

    strategy, cfg = load_strategy(args.strategy)
    bots = standard_bots(random.Random(7))
    print(f"{len(strategy):,} infosets, {cfg.players} players")

    agent = StrategyAgent(strategy, seed=5)
    mean, se = match(agent.choose, [agent.choose], args.hands // 4, cfg, args.seed, args.equity_samples)
    print(f"{'self-play':<16} {mean:+8.1f} ± {se:5.1f} bb/100  (should be ~0)")
    for name, kinds in TABLES.items():
        agent = StrategyAgent(strategy, seed=5)
        mean, se = match(agent.choose, [bots[k] for k in kinds], args.hands, cfg, args.seed, args.equity_samples)
        print(f"vs {name:<13} {mean:+8.1f} ± {se:5.1f} bb/100  (fallback {agent.fallback_rate:.0%})")


if __name__ == "__main__":
    main()
