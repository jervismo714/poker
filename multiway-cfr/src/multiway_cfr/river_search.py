"""Real-time search on the river: re-solve the last betting round with exact hands instead of buckets.

The blueprint (the trained 3-player strategy) sees a river hand only through its bucket, one of 7 strength groups
times a board-texture flag, so two quite different hands often play the same way. On the river nothing is left to
deal, so the rest of the hand is a small game that can be solved exactly in a fraction of a second:

1. **Ranges.** Replay the hand's public actions and, for every pair of hole cards each remaining player could
   hold, multiply the blueprint's probability of every action that player took with that hand. That is how
   likely each hand is to have got here if everyone played the blueprint (Bayes' rule, uniform start).
2. **Solve.** Build the river betting tree from the current spot with the game's own bet sizes, then run
   discounted CFR (alpha 1.5, beta 0, gamma 2) over both players' whole ranges at once, with every hand's exact
   showdown rank and card blockers. Folded hands are not removed from the ranges, since nobody sees them.
3. **Play.** Take the averaged strategy of the hand actually held at the root and sample an action from it.

Only heads-up rivers in the 3-player game are searched: two players left (the commonest river, and the one where
a vector solve is cheap) and a blueprint to read ranges from. Everything else keeps playing the blueprint. The
search is "unsafe" re-solving: it trusts the blueprint's ranges, which is fine against fixed opponents but can be
exploited by an opponent who knows it. It needs numpy (``pip install numpy``); nothing else in the package does.

    python -m multiway_cfr.river_search --strategy champion.pkl.xz --deals 300
"""

from __future__ import annotations

import argparse
import random
import time
from itertools import combinations
from pathlib import Path

from . import abstraction
from .game import FOLD, State

DEFAULT_ITERATIONS = 200
MAX_HANDS = 400  # per player; the lightest hands are dropped beyond this (they barely move the solution)
MIN_WEIGHT = 1e-3  # hands below this share of the heaviest hand's weight are dropped
_COMBOS = list(combinations(range(52), 2))


def _numpy():
    try:
        import numpy
    except ImportError as exc:  # optional: only the search needs it
        raise SystemExit("river search needs numpy: pip install numpy") from exc
    return numpy


class _Node:
    __slots__ = ("player", "actions", "children", "regret", "total", "fold_winner", "pot", "invested")

    def __init__(self) -> None:
        self.player = -1  # seat to act; -1 for a terminal
        self.actions: list[str] = []
        self.children: list[_Node] = []
        self.regret = self.total = None
        self.fold_winner = -1  # terminal won by a fold: the seat left, else -1 for a showdown
        self.pot = 0
        self.invested: tuple[int, ...] = ()


def build_tree(state: State) -> _Node:
    """The public betting tree from ``state`` to the end of the river (cards play no part in it)."""
    node = _Node()
    if state.is_terminal():
        active = state.active()
        node.fold_winner = active[0] if len(active) == 1 else -1
        node.pot, node.invested = state.pot, state.invested
        return node
    node.player = state.to_move
    node.actions = state.legal_actions()
    node.children = [build_tree(state.apply(a)) for a in node.actions]
    return node


def tree_size(node: _Node) -> int:
    return 1 + sum(tree_size(c) for c in node.children)


class RiverSearch:
    """Solves heads-up river spots of the 3-player game against blueprint ranges.

    ``choose(state, player)`` returns an action; call it only where ``applies(state)`` is true."""

    def __init__(self, strategy: dict[str, list[float]], iterations: int = DEFAULT_ITERATIONS, seed: int = 0,
                 max_hands: int = MAX_HANDS, min_weight: float = MIN_WEIGHT) -> None:
        self.np = _numpy()
        self.strategy = strategy
        self.iterations, self.max_hands, self.min_weight = iterations, max_hands, min_weight
        self.rng = random.Random(seed)
        self.searches = 0
        self.seconds = 0.0
        self._buckets: dict[tuple, int] = {}

    # -- ranges -----------------------------------------------------------------
    def applies(self, state: State) -> bool:
        return (state.street == 3 and not state.is_terminal() and len(state.active()) == 2
                and len(state.legal_actions()) > 1)

    def _bucket(self, hole: tuple[int, int], board: tuple[int, ...], street: int) -> int:
        key = (hole, board[: 2 + street] if street else ())
        if key not in self._buckets:
            self._buckets[key] = (abstraction.preflop_bucket(hole) if street == 0
                                  else abstraction.postflop_bucket(hole, key[1]))
        return self._buckets[key]

    def decisions(self, state: State, player: int) -> list[tuple[int, str, int, int]]:
        """``player``'s past choices in this hand as (street, history before it, actions offered, action taken)."""
        replay = State(state.deal, state.cfg)
        out = []
        for action in state.history:
            if action == "/":
                continue
            legal = replay.legal_actions()
            if replay.to_move == player and len(legal) > 1:
                out.append((replay.street, replay.history, len(legal), legal.index(action)))
            replay = replay.apply(action)
        return out

    def range_of(self, state: State, player: int, known: set[int]) -> dict[tuple[int, int], float]:
        """Each hand ``player`` could hold (none touching ``known`` cards), weighted by how likely the blueprint
        was to play it the way they did. An unseen spot counts every action as equally likely."""
        board = state.deal.board
        weights = {hole: 1.0 for hole in _COMBOS if hole[0] not in known and hole[1] not in known}
        for street, history, offered, taken in self.decisions(state, player):
            heaviest = max(weights.values())
            for hole in list(weights):
                w = weights[hole]
                if w < self.min_weight * heaviest * 1e-3:  # long dead: skip the bucket lookup
                    del weights[hole]
                    continue
                probs = self.strategy.get(f"{player}:{self._bucket(hole, board, street)}:{history}")
                weights[hole] = w * (probs[taken] if probs is not None and len(probs) == offered else 1 / offered)
        return weights

    def modelled_range(self, table_state: State, player: int, known: set[int], model, miss: float = 0.02
                       ) -> dict[tuple[int, int], float]:
        """Like ``range_of``, but from an opponent model: replay the hand at its own table (``table_state``, any
        size) with each possible hand in ``player``'s seat and ask ``model(state, player)`` what it would do.
        A hand whose model action differs from the one taken keeps ``miss`` of its weight per difference."""
        from .game import Deal
        deal = table_state.deal
        out = {}
        for hole in _COMBOS:
            if hole[0] in known or hole[1] in known:
                continue
            holes = list(deal.hole)
            holes[player] = hole
            replay = State(Deal(tuple(holes), deal.board), table_state.cfg)
            w = 1.0
            for action in table_state.history:
                if action == "/":
                    continue
                if replay.to_move == player and len(replay.legal_actions()) > 1 and model(replay, player) != action:
                    w *= miss
                replay = replay.apply(action)
            out[hole] = w
        return out

    def _trim(self, weights: dict[tuple[int, int], float], keep: tuple[int, int] | None) -> list[tuple[tuple[int, int], float]]:
        heaviest = max(weights.values(), default=0.0)
        if heaviest <= 0.0:  # the blueprint could not have played this way: fall back to every hand alike
            weights, heaviest = dict.fromkeys(weights, 1.0), 1.0
        kept = sorted(((h, w) for h, w in weights.items() if w >= self.min_weight * heaviest), key=lambda hw: -hw[1])
        kept = kept[: self.max_hands]
        if keep is not None and all(h != keep for h, _ in kept):
            kept.append((keep, max(weights.get(keep, 0.0), self.min_weight * heaviest)))
        return kept

    # -- solving ------------------------------------------------------------------
    def solve(self, state: State, hands: dict[int, list[tuple[int, int]]], reach: dict[int, object],
              iterations: int | None = None) -> _Node:
        """Run discounted CFR on the river tree from ``state``; returns the root with summed strategies.

        ``hands[p]`` lists the hands of seat ``p`` (the two contenders) and ``reach[p]`` their weights."""
        np = self.np
        from .cards import evaluate
        a, b = state.active()
        board = state.deal.board
        rank = {p: np.array([evaluate(h + board) for h in hands[p]]) for p in (a, b)}
        cards = {p: [set(h) for h in hands[p]] for p in (a, b)}
        compat = np.array([[0.0 if ca & cb else 1.0 for cb in cards[b]] for ca in cards[a]])
        diff = rank[a][:, None] - rank[b][None, :]
        win_a = compat * ((diff > 0) + 0.5 * (diff == 0))
        mats = {a: (compat, win_a), b: (compat.T, (compat - win_a).T)}  # (compatible, share won) from each side
        root = build_tree(state)
        self._init(root, {p: len(hands[p]) for p in (a, b)})
        other = {a: b, b: a}
        for t in range(1, (iterations or self.iterations) + 1):
            pos, neg, avg = t ** 1.5 / (t ** 1.5 + 1), 0.5, (t / (t + 1)) ** 2
            for me in (a, b):
                self._walk(root, me, reach[other[me]], mats[me], pos, neg, avg)
        return root

    def _init(self, node: _Node, sizes: dict[int, int]) -> None:
        if node.player >= 0:
            node.regret = self.np.zeros((sizes[node.player], len(node.actions)))
            node.total = self.np.zeros_like(node.regret)
            for child in node.children:
                self._init(child, sizes)

    def _policy(self, node: _Node):
        np = self.np
        plus = np.maximum(node.regret, 0.0)
        sums = plus.sum(axis=1, keepdims=True)
        return np.where(sums > 0, plus / np.where(sums > 0, sums, 1.0), 1.0 / len(node.actions))

    def _walk(self, node: _Node, me: int, opp_reach, mats, pos: float, neg: float, avg: float):
        """Counterfactual values of ``me``'s hands below ``node`` given the opponent's reach."""
        if node.player < 0:
            compat, won = mats
            seen = compat @ opp_reach
            if node.fold_winner >= 0:
                return seen * ((node.pot if node.fold_winner == me else 0) - node.invested[me])
            return node.pot * (won @ opp_reach) - node.invested[me] * seen
        policy = self._policy(node)
        if node.player == me:
            values = [self._walk(c, me, opp_reach, mats, pos, neg, avg) for c in node.children]
            stacked = self.np.stack(values, axis=1)
            here = (policy * stacked).sum(axis=1)
            regret = node.regret
            regret *= self.np.where(regret > 0, pos, neg)
            regret += stacked - here[:, None]
            return here
        node.total *= avg
        node.total += opp_reach[:, None] * policy
        total = 0.0
        for i, child in enumerate(node.children):
            total = total + self._walk(child, me, opp_reach * policy[:, i], mats, pos, neg, avg)
        return total

    @staticmethod
    def average(node: _Node, row: int) -> list[float]:
        total = node.total[row]
        s = float(total.sum())
        return [float(x) / s for x in total] if s > 0 else [1 / len(node.actions)] * len(node.actions)

    # -- playing --------------------------------------------------------------------
    def plan(self, state: State, player: int, table_state: State | None = None, model=None) -> tuple[list[str], list[float]]:
        """The solved strategy for ``player``'s actual hand at ``state``: (actions, probabilities). With ``model``
        the opponent's range comes from that policy replayed at ``table_state`` (``modelled_range``)."""
        np = self.np
        if state.to_move != player:
            raise ValueError(f"seat {player} is not the one to act")
        started = time.time()
        own = state.deal.hole[player]
        board = set(state.deal.board)
        opp = next(p for p in state.active() if p != player)
        mine = self._trim(self.range_of(state, player, board), own)
        known = board | set(own)
        theirs = self._trim(self.modelled_range(table_state or state, opp, known, model) if model is not None
                            else self.range_of(state, opp, known), None)
        hands = {player: [h for h, _ in mine], opp: [h for h, _ in theirs]}
        reach = {player: np.array([w for _, w in mine]), opp: np.array([w for _, w in theirs])}
        root = self.solve(state, hands, reach)
        self.searches += 1
        self.seconds += time.time() - started
        return root.actions, self.average(root, hands[player].index(own))

    def choose(self, state: State, player: int, table_state: State | None = None, model=None) -> str:
        actions, probs = self.plan(state, player, table_state, model)
        return self.rng.choices(actions, weights=probs)[0]


class SearchFirst:
    """Policy wrapper: ``search`` plays the heads-up rivers of the 3-player game, ``policy`` everything else.

    At a bigger table a spot counts when every seat before the button folded (the hybrid's 3-handed spots); the
    search then runs on that 3-player hand."""

    def __init__(self, policy, search: RiverSearch, cfg3, model=None) -> None:
        self.policy, self.search, self.cfg3, self.model = policy, search, cfg3, model

    def choose(self, state: State, player: int) -> str:
        if state.street == 3 and len(state.active()) == 2:
            from .hybrid import three_handed
            mini = state if state.cfg.players == self.cfg3.players else three_handed(state, self.cfg3)
            if mini is not None and self.search.applies(mini):
                return self.search.choose(mini, player, state, self.model)
        return self.policy(state, player)

    __call__ = choose


def exploitability(search: RiverSearch, state: State, hands: dict, reach: dict, root: _Node) -> float:
    """How much a best response gains against the averaged strategies in ``root``, summed over both players and
    divided by the total reach mass, in chips: zero at an exact equilibrium. For tests and tuning."""
    np = search.np
    from .cards import evaluate
    a, b = state.active()
    board = state.deal.board
    rank = {p: np.array([evaluate(h + board) for h in hands[p]]) for p in (a, b)}
    compat = np.array([[0.0 if set(ha) & set(hb) else 1.0 for hb in hands[b]] for ha in hands[a]])
    diff = rank[a][:, None] - rank[b][None, :]
    win_a = compat * ((diff > 0) + 0.5 * (diff == 0))
    mats = {a: (compat, win_a), b: (compat.T, (compat - win_a).T)}
    other = {a: b, b: a}

    def avg_policy(node):
        s = node.total.sum(axis=1, keepdims=True)
        return np.where(s > 0, node.total / np.where(s > 0, s, 1.0), 1.0 / len(node.actions))

    def value(node, me, opp_reach, best):
        if node.player < 0:
            compat_m, won = mats[me]
            seen = compat_m @ opp_reach
            if node.fold_winner >= 0:
                return seen * ((node.pot if node.fold_winner == me else 0) - node.invested[me])
            return node.pot * (won @ opp_reach) - node.invested[me] * seen
        policy = avg_policy(node)
        if node.player == me:
            vals = np.stack([value(c, me, opp_reach, best) for c in node.children], axis=1)
            return vals.max(axis=1) if best else (policy * vals).sum(axis=1)
        return sum(value(c, me, opp_reach * policy[:, i], best) for i, c in enumerate(node.children))

    gap = 0.0
    for me in (a, b):
        gap += float(reach[me] @ (value(root, me, reach[other[me]], True) - value(root, me, reach[other[me]], False)))
    mass = float(reach[a] @ compat @ reach[b])
    return gap / mass if mass > 0 else 0.0


def main() -> None:
    from .agent import StrategyAgent
    from .evaluate import summarise
    from .game import Deal
    from .hybrid import load

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--strategy", type=Path, required=True, help="3-player strategy pickle (.pkl or .pkl.xz)")
    parser.add_argument("--deals", type=int, default=300, help="deals, each played from all 3 seats twice")
    parser.add_argument("--iterations", type=int, default=DEFAULT_ITERATIONS)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--trust-unsigned", action="store_true")
    args = parser.parse_args()
    strategy, cfg = load(args.strategy, args.trust_unsigned)
    if cfg.players != 3:
        raise SystemExit("river search reads ranges from a 3-player strategy")
    search = RiverSearch(strategy, args.iterations, seed=args.seed)
    rng = random.Random(args.seed)
    gains = []
    started = time.time()
    for index in range(args.deals):
        deal = Deal.random(rng, 3)
        total = 0.0
        for seat in range(3):  # duplicate: the same deal and the same blueprint draws, with and without the search
            results = []
            for searching in (False, True):
                agents = [StrategyAgent(strategy, seed=(index * 3 + seat) * 3 + p) for p in range(3)]
                state = State(deal, cfg)
                while not state.is_terminal():
                    p = state.to_move
                    if searching and p == seat and search.applies(state):
                        action = search.choose(state, p)
                        agents[p].choose(state, p)  # keep that agent's random draws in step with the plain replay
                    else:
                        action = agents[p].choose(state, p)
                    state = state.apply(action)
                results.append(state.utility(seat))
            total += results[1] - results[0]
        gains.append(total / 3 / cfg.big_blind)
    mean, se = summarise(gains)
    print(f"river search vs blueprint self-play: {mean:+.1f} ± {se:.1f} bb/100 over {args.deals} deals; "
          f"{search.searches} searches, {search.seconds / max(search.searches, 1):.2f} s each, "
          f"{time.time() - started:.0f} s in all")


if __name__ == "__main__":
    main()
