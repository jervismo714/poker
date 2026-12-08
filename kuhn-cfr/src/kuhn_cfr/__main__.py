"""Train CFR on Kuhn poker and print the learned strategy.

Usage: python -m kuhn_cfr [--iterations N]
"""

from __future__ import annotations

import argparse

from .cfr import CFRTrainer
from .exploitability import exploitability

GAME_VALUE = -1 / 18  # Nash value of Kuhn poker for player 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=10_000)
    args = parser.parse_args()

    trainer = CFRTrainer()
    value = trainer.train(args.iterations)
    strategy = trainer.average_strategy()

    print(f"Iterations: {args.iterations}")
    print(f"Average game value (P0): {value:+.5f}  (Nash: {GAME_VALUE:+.5f})")
    print(f"Exploitability: {exploitability(strategy):.6f} chips/hand\n")
    print(f"{'infoset':<8}{'pass':>8}{'bet':>8}")
    for key, probs in strategy.items():
        print(f"{key:<8}{probs[0]:>8.3f}{probs[1]:>8.3f}")

    jack, king = strategy["J"][1], strategy["K"][1]
    print(f"\nBluff check: P(bet | J) = {jack:.3f}, P(bet | K) = {king:.3f}, "
          f"ratio J/K = {jack / king:.3f} (Nash: exactly 1/3)")


if __name__ == "__main__":
    main()
