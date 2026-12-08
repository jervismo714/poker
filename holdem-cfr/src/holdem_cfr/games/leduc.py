"""Leduc poker.

Six cards (J, Q, K in two suits), two players, one ante each. Round 1 deals one
private card and uses a bet size of 2; round 2 reveals a public card and uses a
bet size of 4. At most two raises per round. A pair with the public card beats
any high card; otherwise the higher rank wins.

Games expose a small protocol used by the solvers: ``is_terminal``,
``is_chance``, ``chance_outcomes``, ``player``, ``legal_actions``, ``apply``,
``utility`` and ``infoset``.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

FOLD, CALL, RAISE = "f", "c", "r"
RANK_NAMES = "JQK"
BET_SIZE = (2, 4)
MAX_RAISES = 2
ANTE = 1


@dataclass(frozen=True)
class LeducState:
    hole: tuple[int, ...] = ()
    board: int | None = None
    round: int = 0
    bets: tuple[int, int] = (ANTE, ANTE)
    to_move: int = 0
    raises: int = 0
    acts: int = 0
    folded: int = -1
    history: str = ""

    # -- structure -----------------------------------------------------
    def is_terminal(self) -> bool:
        return self.folded >= 0 or (self.round == 1 and self.board is not None and self.acts == -1)

    def is_chance(self) -> bool:
        if self.is_terminal():
            return False
        return len(self.hole) < 2 or (self.round == 1 and self.board is None)

    def chance_outcomes(self) -> list[tuple[int, float]]:
        used = set(self.hole) | ({self.board} if self.board is not None else set())
        free = [c for c in range(6) if c not in used]
        return [(c, 1.0 / len(free)) for c in free]

    def player(self) -> int:
        return self.to_move

    def legal_actions(self) -> tuple[str, ...]:
        actions = [CALL]
        if self.bets[0] != self.bets[1]:
            actions.insert(0, FOLD)
        if self.raises < MAX_RAISES:
            actions.append(RAISE)
        return tuple(actions)

    # -- transitions ---------------------------------------------------
    def apply_chance(self, card: int) -> LeducState:
        if len(self.hole) < 2:
            return replace(self, hole=self.hole + (card,))
        return replace(self, board=card)

    def apply(self, action: str) -> LeducState:
        me, opp = self.to_move, 1 - self.to_move
        bets = list(self.bets)
        history = self.history + action
        if action == FOLD:
            return replace(self, folded=me, history=history)
        if action == RAISE:
            bets[me] = bets[opp] + BET_SIZE[self.round]
            return replace(
                self, bets=tuple(bets), to_move=opp, raises=self.raises + 1,
                acts=self.acts + 1, history=history,
            )
        bets[me] = bets[opp]
        acts = self.acts + 1
        if acts < 2 and self.raises == 0:  # first check of the round
            return replace(self, bets=tuple(bets), to_move=opp, acts=acts, history=history)
        if self.round == 0:  # round over, board card comes next
            return replace(
                self, bets=tuple(bets), to_move=0, raises=0, acts=0, round=1,
                history=history + "/",
            )
        return replace(self, bets=tuple(bets), acts=-1, history=history)  # showdown

    # -- payoffs / observations -----------------------------------------
    def utility(self, player: int) -> float:
        opp = 1 - player
        if self.folded >= 0:
            return float(self.bets[opp]) if self.folded == opp else -float(self.bets[player])
        score = [self._score(p) for p in (0, 1)]
        if score[player] == score[opp]:
            return 0.0
        return float(self.bets[opp]) if score[player] > score[opp] else -float(self.bets[player])

    def _score(self, player: int) -> tuple[int, int]:
        rank = self.hole[player] // 2
        paired = int(self.board is not None and self.board // 2 == rank)
        return (paired, rank)

    def infoset(self, player: int) -> str:
        board = "" if self.board is None else RANK_NAMES[self.board // 2]
        return f"{RANK_NAMES[self.hole[player] // 2]}{board}:{self.history}"


def initial_state() -> LeducState:
    return LeducState()
