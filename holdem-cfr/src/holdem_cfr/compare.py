"""Compare two trained strategies: vs baselines, and head-to-head.

    python -m holdem_cfr.compare old.pkl new.pkl --hands 3000

The old strategy was trained with different rules (all-in always offered, strength
buckets); ``OLD_CONFIG`` reproduces them. Head-to-head is played in the new game:
the old bot sees the hand through bet-size translation, as it would against Slumbot.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

from .agent import StrategyAgent, off_tree_action, real_raise_target, translate_raise
from .evaluate import aggressive, calling_station, match, random_policy
from .games.nlhe import CALL, DEFAULT_CONFIG, FOLD, Deal, NLHEConfig, NLHEState
from .train_nlhe import load_strategy

OLD_CONFIG = NLHEConfig(card_abstraction=1, allin_spr=float("inf"))


class TranslatedPlayer:
    """Plays a strategy trained under ``own_cfg`` inside a game with another config."""

    def __init__(self, strategy, own_cfg: NLHEConfig, seed: int = 0, **agent_kwargs) -> None:
        self.cfg = own_cfg
        self.agent = StrategyAgent(strategy, seed=seed, **agent_kwargs)

    def __call__(self, real: NLHEState, player: int) -> str:
        walk = NLHEState(real.deal, real.cfg)
        own = NLHEState(Deal(real.deal.hole, real.deal.board, abstraction=self.cfg.card_abstraction),
                        self.cfg)
        off = False
        for ch in real.history.replace("/", ""):
            actor = walk.player()
            if not off:
                if ch in (FOLD, CALL):
                    own = own.apply(FOLD if ch == FOLD and own.bets[0] != own.bets[1] else CALL)
                else:
                    target = dict(walk.raise_targets())[ch]
                    to_call = max(walk.bets) - walk.bets[actor]
                    label = translate_raise(own, target, walk.pot, max(walk.bets), to_call)
                    if label is None or label not in own.legal_actions():
                        off = True
                    else:
                        own = own.apply(label)
                if not off and (own.is_terminal() or own.street != walk.street and False):
                    off = True
            walk = walk.apply(ch)
        if not off and (own.street != real.street or own.player() != player):
            off = True
        legal_real = real.legal_actions()
        if off:
            self.agent.decisions += 1
            self.agent.fallbacks += 1
            return off_tree_action(real.deal.hole[player], real.deal.board[: real.street + 2 if real.street else 0],
                                   real.bets, player)
        label = self.agent.choose(own, player)
        if label in (FOLD, CALL):
            return label if label in legal_real else CALL
        target = real_raise_target(own, label, real.bets, player, real.last_raise)
        raises = [(abs(t - target), a) for a, t in real.raise_targets()]
        return min(raises)[1] if raises else CALL


def report(name: str, policy, opponent, cfg: NLHEConfig, hands: int) -> None:
    mean, se = match(policy, opponent, hands, cfg=cfg)
    print(f"  {name:<24} {mean:+8.1f} ± {se:5.1f} bb/100")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--hands", type=int, default=2000)
    args = parser.parse_args()
    old, new = load_strategy(args.old), load_strategy(args.new)
    import random
    rng = random.Random(3)
    baselines = {"random": random_policy(rng), "calling station": calling_station,
                 "aggressive": aggressive(rng)}
    for label, strat, cfg in (("old", old, OLD_CONFIG), ("new", new, DEFAULT_CONFIG)):
        print(f"{label} strategy ({len(strat):,} infosets) vs baselines, own game:")
        for name, opp in baselines.items():
            agent = StrategyAgent(strat, seed=5)
            report(f"vs {name}", agent.choose, opp, cfg, args.hands)
            print(f"    fallback rate {agent.fallback_rate:.1%}")
    print("head-to-head in the new game (new minus old):")
    new_agent = StrategyAgent(new, seed=7)
    old_player = TranslatedPlayer(old, OLD_CONFIG, seed=8)
    report("new vs old", new_agent.choose, old_player, DEFAULT_CONFIG, args.hands)
    print(f"    old bot off-tree/unseen {old_player.agent.fallback_rate:.1%}, "
          f"new bot unseen {new_agent.fallback_rate:.1%}")


if __name__ == "__main__":
    main()
