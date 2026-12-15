"""Opponents that are harder on a strategy than the fixed rule-based tables.

* ``train_attacker`` approximates a best response: one learner runs external-sampling CFR while every other seat
  plays the target strategy unchanged. The result is a lower bound on how exploitable the target is (more
  iterations can only find more), so a higher attacker score is a worse result for the target.
* ``match_offtree`` plays the target against bots that raise to sizes outside the abstraction (a third of the
  pot, two thirds, overbets). The target sees each such raise through pseudo-harmonic translation onto
  the sizes it knows (``translation="nearest"`` gives the old snap-to-nearest reading).
"""

from __future__ import annotations

import dataclasses
import math
import random

from .agent import StrategyAgent, hand_equity, pot_odds_action
from .bots import Policy
from .evaluate import final_utilities, summarise
from .translation import translate_size
from .cards import evaluate
from .game import ALL_IN, CALL, FOLD, Config, Deal, State, initial_state
from .table import NodeTable

OFF_PREFLOP = (("x", 0.3), ("m", 1.0), ("b", 3.0))
OFF_POSTFLOP = (("t", 1 / 3), ("w", 2 / 3), ("o", 1.5), ("d", 2.0))
OFF_LABELS = tuple(label for label, _ in OFF_PREFLOP + OFF_POSTFLOP)


# -- best attacker ------------------------------------------------------------------------------------------
class Attacker:
    """External-sampling CFR for one seat against fixed opponents."""

    def __init__(self, cfg: Config, target: Policy, seed: int = 0, prune_prob: float = 0.0) -> None:
        self.cfg, self.target = cfg, target
        self.rng = random.Random(seed)
        self.nodes = NodeTable()
        self.iteration = 0
        self.prune_prob = prune_prob  # Pluribus-style: skip zero-regret actions on this share of visits (0 = never)
        self.preference = None  # an exploit.Preference: weights calling a bet when the strategy is worked out
        self.discounts = 0  # Discounted CFR steps applied so far (``discount``)
        self.runouts = 0  # all-in before the river: average the result over this many boards (0 = the deal's board)
        self.exact_river = False  # with ``runouts``: one card to come is always enumerated (15 Dec review, fix 2)
        self._runout_rng = random.Random(seed + 7919)

    def decay(self, factor: float) -> None:
        """Multiply every regret and strategy sum by ``factor`` (below 1), so newer traversals count for more.

        The greedy ``strategy`` only compares regrets within a row, so this changes play only through what later
        traversals add; it lets the table forget what it learned against older opponents faster."""
        for buf in (self.nodes.regret, self.nodes.strat):
            for i in range(len(buf)):
                buf[i] *= factor

    def discount(self, alpha: float = 1.5, gamma: float = 2.0) -> tuple[float, float]:
        """One Discounted CFR step (Brown and Sandholm 2019) over everything learned so far: positive regrets times
        ``t^alpha / (t^alpha + 1)`` and strategy sums times ``(t / (t + 1))^gamma``, ``t`` counting the steps.

        Regrets here are never negative (CFR+ floors them at 0), so the third DCFR factor has nothing to act on. The
        trainer takes one step per save, not per traversal, so early saves (factors 0.5, 0.74, 0.84 ...) forget much
        and later ones little. Returns the two factors."""
        self.discounts += 1
        t = self.discounts
        keep_regret = t ** alpha / (t ** alpha + 1.0)
        keep_strat = (t / (t + 1.0)) ** gamma
        regret, strat = self.nodes.regret, self.nodes.strat
        for i in range(len(regret)):
            regret[i] *= keep_regret
        for i in range(len(strat)):
            strat[i] *= keep_strat
        return keep_regret, keep_strat

    def train(self, iterations: int) -> None:
        for _ in range(iterations):
            self.iteration += 1
            seat = self.iteration % self.cfg.players
            self._traverse(initial_state(self.rng, self.cfg), seat, 1.0)

    def _terminal(self, state: State, seat: int) -> float:
        """The seat's result at the end of the hand. With ``runouts``, a hand that ends all in before the river is
        worth its expected result over the cards still to come (every card when few are left, else ``runouts``
        random boards), not the one board the deal holds: no decision is left, so this is an unbiased, lower-variance
        estimate (a zero-variance chance baseline in the sense of VR-MCCFR). In 6-max a turn all in leaves 36 cards,
        more than 32 runouts, so it was sampled; ``exact_river`` enumerates every river card instead (exact)."""
        contenders = state.active()
        if self.runouts <= 0 or len(contenders) < 2 or state.street >= 3:
            return state.utility(seat)
        if seat not in contenders:
            return -float(state.invested[seat])
        shown = state.deal.board[: (2 + state.street) if state.street else 0]
        need = 5 - len(shown)
        dead = set(shown)
        for hole in state.deal.hole:
            dead.update(hole)
        deck = [c for c in range(52) if c not in dead]
        if need == 1 and (self.exact_river or len(deck) <= self.runouts):
            boards = [shown + (c,) for c in deck]
        else:
            rng = self._runout_rng
            boards = [shown + tuple(rng.sample(deck, need)) for _ in range(self.runouts)]
        holes, pot, mine = state.deal.hole, float(state.pot), float(state.invested[seat])
        total = 0.0
        for board in boards:
            scores = {p: evaluate(holes[p] + board) for p in contenders}
            best = max(scores.values())
            if scores[seat] == best:
                total += pot / sum(1 for v in scores.values() if v == best)
        return total / len(boards) - mine

    def _traverse(self, state: State, seat: int, reach: float) -> float:
        if state.is_terminal():
            return self._terminal(state, seat)
        player = state.to_move
        if player != seat:
            return self._traverse(state.apply(self.target(state, player)), seat, reach)
        actions = state.legal_actions()
        n = len(actions)
        group, bucket = self._parts(state, player)
        _, off = self.nodes.locate(group, bucket, n)
        regret, strat_sum = self.nodes.regret, self.nodes.strat
        positive = [max(r, 0.0) for r in regret[off:off + n]]
        if self.preference is not None and n > 1:
            favoured = self._favour(state, actions)
            if favoured is not None:  # Preference-CFR: that action gets more weight than its regret alone gives
                positive[favoured[0]] *= favoured[1]
        total = sum(positive)
        strategy = [r / total for r in positive] if total > 0.0 else [1.0 / n] * n
        children = [state.apply(a) for a in actions]
        explore = range(n)
        if (self.prune_prob > 0.0 and total > 0.0 and state.street < 3
                and self.rng.random() < self.prune_prob):
            # An action with no regret has no weight in the strategy, so skipping it leaves the value and the
            # strategy sum unchanged; only its regret is not updated this time. Never on the river, never an action
            # that ends the hand, and the other visits still try every action, so a skipped action can come back.
            explore = [i for i in range(n) if positive[i] > 0.0 or children[i].is_terminal()]
        utils = {i: self._traverse(children[i], seat, reach * strategy[i]) for i in explore}
        value = sum(strategy[i] * u for i, u in utils.items())
        for i in range(n):
            strat_sum[off + i] += self.iteration * reach * strategy[i]
        for i, u in utils.items():
            regret[off + i] = max(regret[off + i] + u - value, 0.0)
        return value

    def _parts(self, state: State, player: int) -> tuple[str, int]:
        """The table row's group and bucket for this spot (the exact infoset; ``Exploiter`` can coarsen it)."""
        return state.infoset_parts(player)

    def _favour(self, state: State, actions: list[str]) -> tuple[int, float] | None:
        """``(action index, weight)`` the preference favours here, or ``None``: calling a postflop bet it covers."""
        pref = self.preference
        if actions[0] == FOLD and pref.applies(state.history):
            return 1, pref.degree
        return None

    def strategy(self) -> dict[str, list[float]]:
        """Greedy play: the action with the largest regret at each infoset (uniform where none is positive).

        Against a fixed opponent this is a pure best-response estimate. The CFR average, which suits equilibrium
        play, still carries the near-uniform early iterations and lost to its own target at 30k traversals."""
        out = {}
        for name, (regret, _) in self.nodes.pairs():
            best = max(regret)
            n = len(regret)
            out[name] = ([1.0 if r == best else 0.0 for r in regret] if best > 0.0 else [1.0 / n] * n)
        return out


def train_attacker(cfg: Config, target: Policy, iterations: int, seed: int = 0) -> dict[str, list[float]]:
    attacker = Attacker(cfg, target, seed)
    attacker.train(iterations)
    return attacker.strategy()


def match_attacker(strategy: dict[str, list[float]], attacker_strategy: dict[str, list[float]], hands: int,
                   cfg: Config, seed: int = 2, equity_samples: int = 0) -> tuple[float, float, float]:
    """The attacker's bb/100 against ``players - 1`` copies of ``strategy`` and its fallback rate.

    The champion's own result against the attacker is minus this figure divided by ``players - 1``."""
    from .evaluate import match

    attacker = StrategyAgent(attacker_strategy, seed=3)
    target = StrategyAgent(strategy, seed=9)
    mean, se = match(attacker.choose, [target.choose] * (cfg.players - 1), hands, cfg, seed, equity_samples)
    return mean, se, attacker.fallback_rate


# -- off-tree sizes -------------------------------------------------------------------------------------------
def sizer(rng: random.Random) -> Policy:
    """Value-bets big, probes small, and always raises to a size the abstraction does not contain."""
    def policy(state: State, player: int) -> str:
        off = [a for a in state.legal_actions() if a in OFF_LABELS]
        facing_bet = state.top > state.bets[player]
        equity = hand_equity(state, player)
        if off:
            if equity > 0.7:
                return off[-1] if rng.random() < 0.6 else off[len(off) // 2]
            if equity > 0.45 and not facing_bet and rng.random() < 0.4:
                return off[0]
            if facing_bet and equity > 0.55 and rng.random() < 0.25:
                return off[len(off) // 2]
        return pot_odds_action(state, player)
    return policy


def offtree_config(cfg: Config) -> Config:
    def widen(sizes, extra):  # a menu that already has a label (the wide one has t, w and o) keeps its own size
        taken = {label for label, _ in sizes}
        return sizes + tuple((label, frac) for label, frac in extra if label not in taken)
    return dataclasses.replace(cfg, preflop_sizes=widen(cfg.preflop_sizes, OFF_PREFLOP),
                               postflop_sizes=widen(cfg.postflop_sizes, OFF_POSTFLOP))


# Fallback for callers that pass no rng: one shared stream, so a size is not read the same way every time.
_TRANSLATION_RNG = random.Random()


def _fraction(state: State, target: int) -> float:
    to_call = state.top - state.bets[state.to_move]
    return (target - state.top) / max(state.pot + to_call, 1)


def translate(real: State, shadow: State, action: str, mode: str = "harmonic",
              rng: random.Random | None = None) -> str:
    """The action in the abstract game that stands for ``action`` in the real one.

    ``mode`` is ``"harmonic"`` (random pick between the two bracketing sizes, pseudo-harmonic weights) or
    ``"nearest"`` (closest size by ratio)."""
    legal = shadow.legal_actions()
    if action in legal:
        return action
    raises = [a for a in legal if a not in (FOLD, CALL)]
    if action in (FOLD, CALL) or not raises:
        return CALL if CALL in legal else legal[0]
    if action == ALL_IN:
        return raises[-1]
    frac = max(_fraction(real, dict(real.raise_targets())[action]), 1e-6)
    if mode == "harmonic":
        points = [(label, _fraction(shadow, target)) for label, target in shadow.raise_targets()]
        return translate_size(points, frac, rng or _TRANSLATION_RNG)
    # the shares of the pot the abstract sizes stand for here (the open is a fixed number of big blinds, not a share)
    sizes = {label: _fraction(shadow, target) for label, target in shadow.raise_targets() if label != ALL_IN}
    sized = [a for a in raises if a in sizes]
    if not sized:
        return raises[-1]
    return min(sized, key=lambda a: abs(math.log(frac / sizes[a])))


def nearest_legal(real: State, label: str, cfg: Config) -> str:
    """A legal real action standing for an abstract ``label`` the real game does not offer (nearest size, else all-in)."""
    legal = real.legal_actions()
    raises = [a for a in legal if a not in (FOLD, CALL)]
    if label in (FOLD, CALL) or not raises:
        return CALL
    wanted = dict(cfg.preflop_sizes if real.street == 0 else cfg.postflop_sizes).get(label)
    real_sizes = dict(real.cfg.preflop_sizes if real.street == 0 else real.cfg.postflop_sizes)
    sized = [a for a in raises if a in real_sizes]
    if label == ALL_IN or wanted is None or not sized:
        return raises[-1]
    return min(sized, key=lambda a: abs(math.log(real_sizes[a] / wanted)))


def play_offtree(deal: Deal, seat: int, target: Policy, bots: Policy, cfg: Config, real_cfg: Config,
                 rng: random.Random, equity_samples: int = 0, translation: str = "harmonic",
                 translation_rng: random.Random | None = None) -> float:
    """One hand: ``target`` in ``seat`` thinks in the abstract game, the other seats play the real, wider one."""
    real, shadow = State(deal, real_cfg), State(deal, cfg)
    while not real.is_terminal():
        player = real.to_move
        synced = shadow is not None and not shadow.is_terminal() and shadow.to_move == player and shadow.street == real.street
        if player == seat:
            action = target(shadow, player) if synced else pot_odds_action(real, player)
            if action not in real.legal_actions():
                action = nearest_legal(real, action, cfg)
        else:
            action = bots(real, player)
        if synced:
            shadow = shadow.apply(translate(real, shadow, action, translation, translation_rng))
        else:
            shadow = None
        real = real.apply(action)
    return final_utilities(real, rng, equity_samples)[seat]


def match_offtree_policy(target: Policy, cfg: Config, hands: int, seed: int = 1,
                         equity_samples: int = 0, translation: str = "harmonic") -> tuple[float, float]:
    """bb/100 of the ``target`` policy against two sizers, every seat rotated."""
    real_cfg = offtree_config(cfg)
    bots = sizer(random.Random(7))
    rng, equity_rng = random.Random(seed), random.Random(seed ^ 0xE0017)
    translation_rng = random.Random(seed ^ 0x7A11)
    results = []
    for _ in range(hands):
        deal = Deal.random(rng, cfg.players)
        total = sum(play_offtree(deal, seat, target, bots, cfg, real_cfg, equity_rng, equity_samples,
                                translation, translation_rng)
                    for seat in range(cfg.players))
        results.append(total / cfg.players / cfg.big_blind)
    return summarise(results)


def match_offtree(strategy: dict[str, list[float]], cfg: Config, hands: int, seed: int = 1,
                  equity_samples: int = 0, translation: str = "harmonic") -> tuple[float, float, float]:
    """bb/100 of ``strategy`` against two sizers, every seat rotated; also its fallback rate."""
    agent = StrategyAgent(strategy, seed=5)
    mean, se = match_offtree_policy(agent.choose, cfg, hands, seed, equity_samples, translation)
    return mean, se, agent.fallback_rate


# -- scoring rows -------------------------------------------------------------------------------------------
def hard_rows(strategy: dict[str, list[float]], cfg: Config, hands: int, attack_iterations: int,
              equity_samples: int = 0) -> list[dict]:
    """Result rows for the two harder tests (roles ``attacker`` and ``offtree``), as bb/100 of ``strategy``.

    The attacker row is the strategy's own result against its attacker, so it is normally negative; the
    attacker's gain is kept beside it. The attacker is trained on other deals than the ones it is scored on."""
    rows = []
    if attack_iterations > 0:
        attacker = train_attacker(cfg, StrategyAgent(strategy, seed=11).choose, attack_iterations, seed=4)
        gain, se, fallback = match_attacker(strategy, attacker, hands, cfg, equity_samples=equity_samples)
        others = cfg.players - 1
        rows.append({"table": "vs best attacker", "role": "attacker", "mean": round(-gain / others, 2),
                     "se": round(se / others, 2), "hands": hands, "attacker_gain": round(gain, 2),
                     "attack_iterations": attack_iterations, "attacker_fallback": round(fallback, 3)})
        del attacker
    mean, se, fallback = match_offtree(strategy, cfg, hands, equity_samples=equity_samples)
    rows.append({"table": "2 off-tree sizers", "role": "offtree", "mean": round(mean, 2), "se": round(se, 2),
                 "hands": hands, "fallback": round(fallback, 3)})
    return rows
