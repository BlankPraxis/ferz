"""The record of one game (pure Python, no Qt): live position, moves, players and result.

``GameSession`` owns the *live* position. Only the controller changes it, and only through
:meth:`GameSession.play`, which validates the move against the position. Historical positions
are rebuilt by replaying the recorded moves from the initial FEN (:meth:`position_at`), which keeps
their repetition history correct and never touches the live position.
"""

from __future__ import annotations

import enum
import itertools
from dataclasses import dataclass, field
from typing import Final

from ferz.analysis import MoveAnalysis, Score
from ferz.core.constants import WHITE
from ferz.core.move import move_from, move_to
from ferz.core.position import IllegalMoveError, Position, Termination

_GAME_IDS: Final = itertools.count(1)


class EndReason(enum.Enum):
    CHECKMATE = "checkmate"
    STALEMATE = "stalemate"
    INSUFFICIENT_MATERIAL = "insufficient material"
    SEVENTYFIVE_MOVES = "seventy-five-move rule"
    FIVEFOLD_REPETITION = "fivefold repetition"
    FIFTY_MOVES = "fifty-move rule (claimed)"
    THREEFOLD_REPETITION = "threefold repetition (claimed)"
    RESIGNATION = "resignation"
    TIMEOUT = "timeout"
    TIMEOUT_VS_INSUFFICIENT = "timeout against insufficient material"


_FROM_TERMINATION: Final = {
    Termination.CHECKMATE: EndReason.CHECKMATE,
    Termination.STALEMATE: EndReason.STALEMATE,
    Termination.INSUFFICIENT_MATERIAL: EndReason.INSUFFICIENT_MATERIAL,
    Termination.SEVENTYFIVE_MOVES: EndReason.SEVENTYFIVE_MOVES,
    Termination.FIVEFOLD_REPETITION: EndReason.FIVEFOLD_REPETITION,
    Termination.FIFTY_MOVES: EndReason.FIFTY_MOVES,
    Termination.THREEFOLD_REPETITION: EndReason.THREEFOLD_REPETITION,
}


@dataclass(frozen=True, slots=True)
class GameResult:
    winner: int | None  # WHITE, BLACK or None for a draw
    reason: EndReason

    @property
    def score(self) -> str:
        if self.winner is None:
            return "½-½"
        return "1-0" if self.winner == WHITE else "0-1"

    @property
    def headline(self) -> str:
        if self.winner is None:
            return "Draw"
        return f"{'White' if self.winner == WHITE else 'Black'} wins"


@dataclass(slots=True)
class MoveRecord:
    """One played move. ``ply`` counts from 1; ``move_number`` is the FEN fullmove number."""

    ply: int
    color: int
    move_number: int
    uci: str
    san: str
    from_square: int
    to_square: int
    # Move-quality analysis, filled asynchronously (``analysis_state`` is None if never requested).
    analysis: MoveAnalysis | None = field(default=None)
    analysis_state: AnalysisState | None = field(default=None)


class AnalysisState(enum.Enum):
    PENDING = "pending"  # queued
    ANALYZING = "analyzing"  # running on the engine thread
    COMPLETE = "complete"
    UNAVAILABLE = "unavailable"  # failed, or dropped from a full queue
    CANCELLED = "cancelled"  # analysis was switched off before it ran


@dataclass(frozen=True, slots=True)
class PositionEval:
    """A search score of the position after some ply, from White's point of view."""

    score: Score
    depth: int


class GameSession:
    """One game between the human and the engine."""

    def __init__(self, initial_fen: str | None = None, human_color: int = WHITE) -> None:
        self.game_id = next(_GAME_IDS)
        start = Position(initial_fen) if initial_fen else Position.starting()
        self.initial_fen = start.fen()
        self.human_color = human_color
        self.position = start
        self.records: list[MoveRecord] = []
        # Evaluations by ply (0 = initial position), White-relative; the deepest search wins.
        self.evaluations: dict[int, PositionEval] = {}
        self.result: GameResult | None = None
        self._update_result()

    # ------------------------------------------------------------------ queries

    @property
    def engine_color(self) -> int:
        return self.human_color ^ 1

    @property
    def ply(self) -> int:
        return len(self.records)

    @property
    def side_to_move(self) -> int:
        return self.position.side

    @property
    def is_active(self) -> bool:
        return self.result is None

    @property
    def is_human_turn(self) -> bool:
        return self.is_active and self.position.side == self.human_color

    @property
    def is_engine_turn(self) -> bool:
        return self.is_active and self.position.side == self.engine_color

    def can_claim_draw(self) -> bool:
        """A fifty-move or threefold-repetition draw can be claimed in the live position."""
        return self.is_active and self.position.can_claim_draw()

    def position_at(self, ply: int) -> Position:
        """Independent copy of the position after ``ply`` moves (0 = initial position)."""
        if not 0 <= ply <= self.ply:
            raise IndexError(f"ply {ply} outside 0..{self.ply}")
        if ply == self.ply:
            return self.position.copy()
        position = Position(self.initial_fen)
        for record in self.records[:ply]:
            position.push_uci(record.uci)
        return position

    def last_move_squares(self, ply: int) -> tuple[int, int] | None:
        """(from, to) of the move that led to the position after ``ply`` moves."""
        if ply <= 0:
            return None
        record = self.records[ply - 1]
        return record.from_square, record.to_square

    def owns(self, record: MoveRecord) -> bool:
        """``record`` is still part of this game (not taken back and replaced)."""
        return 0 < record.ply <= self.ply and self.records[record.ply - 1] is record

    def record_evaluation(self, ply: int, score: Score, depth: int) -> bool:
        """Store a White-relative evaluation of the position after ``ply`` moves if it comes
        from at least as deep a search as the current one. Returns whether it was stored."""
        if not 0 <= ply <= self.ply:
            return False
        current = self.evaluations.get(ply)
        if current is not None and current.depth > depth:
            return False
        self.evaluations[ply] = PositionEval(score, depth)
        return True

    def plies_to_undo(self) -> int:
        """How many plies "undo" takes back: back to before the human's last move (0 if none)."""
        for back, record in enumerate(reversed(self.records), start=1):
            if record.color == self.human_color:
                return back
        return 0

    # ------------------------------------------------------------------ changes

    def play(self, uci: str) -> MoveRecord:
        """Play a legal move in the live position; raises ``IllegalMoveError`` otherwise."""
        if not self.is_active:
            raise IllegalMoveError("the game is over")
        move = self.position.parse_uci(uci)
        record = MoveRecord(
            ply=self.ply + 1,
            color=self.position.side,
            move_number=self.position.fullmove,
            uci=uci,
            san=self.position.san(move),
            from_square=move_from(move),
            to_square=move_to(move),
        )
        self.position.make(move)
        self.records.append(record)
        self._update_result()
        return record

    def undo(self, plies: int) -> None:
        """Take back ``plies`` moves (reopening a finished game)."""
        if not 0 <= plies <= self.ply:
            raise ValueError(f"cannot undo {plies} plies of {self.ply}")
        for _ in range(plies):
            self.position.pop()
            self.records.pop()
        for ply in [p for p in self.evaluations if p > self.ply]:
            del self.evaluations[ply]
        self.result = None
        self._update_result()

    def resign(self, color: int) -> None:
        if self.is_active:
            self.result = GameResult(color ^ 1, EndReason.RESIGNATION)

    def flag(self, color: int) -> None:
        """``color`` ran out of time. A draw if the opponent cannot possibly deliver mate."""
        if not self.is_active:
            return
        if self.position.has_insufficient_material(color ^ 1):
            self.result = GameResult(None, EndReason.TIMEOUT_VS_INSUFFICIENT)
        else:
            self.result = GameResult(color ^ 1, EndReason.TIMEOUT)

    def claim_draw(self) -> bool:
        """Claim a fifty-move or threefold-repetition draw; returns whether it was granted."""
        if not self.can_claim_draw():
            return False
        outcome = self.position.outcome(claim_draw=True)
        assert outcome is not None
        self.result = GameResult(None, _FROM_TERMINATION[outcome.termination])
        return True

    def _update_result(self) -> None:
        """Record automatic endings: mate, stalemate, dead position, 75 moves, fivefold."""
        outcome = self.position.outcome()
        if outcome is not None:
            self.result = GameResult(outcome.winner, _FROM_TERMINATION[outcome.termination])
