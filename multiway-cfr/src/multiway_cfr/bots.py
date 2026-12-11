"""Simple rule-based opponents for benchmarking, as ``policy(state, player) -> action``."""

from __future__ import annotations

import random
from collections.abc import Callable

from .agent import _ehs, hand_equity, pot_odds_action
from .game import CALL, FOLD, State

Policy = Callable[[State, int], str]


def calling_station(state: State, player: int) -> str:
    return CALL


def weak_calling_station(rng: random.Random) -> Policy:
    """Calls almost everything, but gives up a weak hand to a big bet some of the time (a real station is not a wall)."""
    def policy(state: State, player: int) -> str:
        to_call = state.top - state.bets[player]
        if to_call <= 0:
            return CALL
        if state.street == 0:
            fold_p = 0.4 if to_call > 4 * state.cfg.big_blind and _ehs(state.deal.hole[player], ()) < 0.45 else 0.0
        elif hand_equity(state, player) < 0.3:
            size = to_call / max(state.pot, 1)
            fold_p = 0.3 if size <= 0.5 else 0.65
        else:
            fold_p = 0.0
        return FOLD if rng.random() < fold_p else CALL
    return policy


def random_bot(rng: random.Random) -> Policy:
    return lambda state, player: rng.choice(state.legal_actions())


def _raises(state: State) -> list[str]:
    return [a for a in state.legal_actions() if a not in (FOLD, CALL)]


def tight_aggressive(rng: random.Random) -> Policy:
    """Plays strong hands hard, calls on pot odds, folds the rest."""
    def policy(state: State, player: int) -> str:
        raises = _raises(state)
        facing_bet = state.top > state.bets[player]
        if state.street == 0:
            strength = _ehs(state.deal.hole[player], ())
            if strength > 0.66 and raises:
                return raises[-1] if strength > 0.76 and len(raises) > 1 else raises[0]
            if strength > 0.58:
                return CALL if state.top <= 4 * state.cfg.big_blind else pot_odds_action(state, player)
            return FOLD if facing_bet and state.top > state.cfg.big_blind else CALL
        equity = hand_equity(state, player)
        if equity > 0.7 and raises:
            return raises[-1] if equity > 0.85 else raises[0]
        if equity > 0.45 and not facing_bet and raises and rng.random() < 0.3:
            return raises[0]
        return pot_odds_action(state, player)
    return policy


def nit(rng: random.Random) -> Policy:
    """Plays only the top of its range: raises premiums, folds to bets unless strong, otherwise checks."""
    def policy(state: State, player: int) -> str:
        raises = _raises(state)
        facing_bet = state.top > state.bets[player]
        if state.street == 0:
            strength = _ehs(state.deal.hole[player], ())
            if strength > 0.72 and raises:
                return raises[0]
            if strength > 0.62:
                return CALL if state.top <= 3 * state.cfg.big_blind else FOLD
            return FOLD if facing_bet else CALL
        equity = hand_equity(state, player)
        if equity > 0.75 and raises:
            return raises[0]
        return CALL if equity > 0.6 or not facing_bet else FOLD
    return policy


def maniac(rng: random.Random) -> Policy:
    """Raises the smallest size about 60% of the time, calls otherwise; folds only total air to a postflop bet."""
    def policy(state: State, player: int) -> str:
        raises = _raises(state)
        facing_bet = state.top > state.bets[player]
        if facing_bet and state.street > 0 and hand_equity(state, player) < 0.3 and rng.random() < 0.4:
            return FOLD  # a bluffer still gives up total air to a bet
        return raises[0] if raises and rng.random() < 0.6 else CALL
    return policy


def standard_bots(rng: random.Random) -> dict[str, Policy]:
    return {"station": calling_station, "random": random_bot(rng),
            "tag": tight_aggressive(rng), "maniac": maniac(rng)}


def exploit_bots(rng: random.Random) -> dict[str, Policy]:
    """The weak-player types the advisor exploits: calling station, nit, maniac."""
    return {"station": weak_calling_station(rng), "nit": nit(rng), "maniac": maniac(rng)}
