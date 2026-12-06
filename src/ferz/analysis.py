"""Move-quality analysis: how good was a played move, according to ferz's own search.

For a move played from position *P* by the *mover*:

1. **Root search** of *P* to depth *D* gives the engine's preferred move and its score.
2. If the played move is that move, it is **Best** and no further search is needed.
3. Otherwise a **child search** of the position after the played move, to depth *D - 1*
   (the root move has already been made), scores the played move.
4. Both scores are converted to the **mover's perspective** (the engine reports scores relative
   to the side to move, so the child score is negated and its mate distance shifted by one
   move) and compared.
5. If the played move scores *at least as well* as the engine's choice, the two independent
   searches are not directly comparable (the root used depth *D*, the child *D - 1*), so the
   engine's move is re-scored with the same child search. A played move that still scores at
   least as well is a verified tied alternative (**Best**); otherwise the like-for-like loss
   is used and the result is marked low-confidence when the two methods disagreed by more
   than :data:`DISAGREEMENT_CP`.
6. Ordinary scores give a centipawn loss (CPL), classified with :class:`Thresholds`. Mate
   scores never enter a subtraction; :func:`classify` handles them explicitly.

These are estimates from a shallow pure-Python search, not a reproduction of any commercial
classification. See ``docs/ALGORITHMS.md`` ("Move-quality analysis") for the limitations.
"""

from __future__ import annotations

import enum
import itertools
import threading
from dataclasses import dataclass, field

from ferz.core.constants import WHITE
from ferz.core.position import Position
from ferz.search.engine import Engine
from ferz.search.limits import SearchLimits, SearchResult

__all__ = [
    "DEFAULT_THRESHOLDS",
    "DISAGREEMENT_CP",
    "Classification",
    "MoveAnalysis",
    "Score",
    "Thresholds",
    "analyse_move",
    "classify",
]

DISAGREEMENT_CP = 50
"""Root and child search disagreeing by more than this is reported as low confidence."""


class Classification(enum.StrEnum):
    """Move-quality classes, best to worst. Values are stable keys (used by the GUI)."""

    BEST = "best"
    EXCELLENT = "excellent"
    GOOD = "good"
    INACCURACY = "inaccuracy"
    MISTAKE = "mistake"
    BLUNDER = "blunder"

    @property
    def label(self) -> str:
        return self.value.capitalize()


@dataclass(frozen=True, slots=True)
class Thresholds:
    """Centipawn-loss boundaries (inclusive upper bounds) and the mate/clamp heuristics.

    ``cpl <= excellent`` → Excellent, ``<= good`` → Good, ``<= inaccuracy`` → Inaccuracy,
    ``<= mistake`` → Mistake, anything larger → Blunder. Best is never assigned from a CPL
    alone: it needs the engine's move or a verified tie (see the module docstring).

    ``clamp`` bounds ordinary scores before subtracting, so that dropping from +15 to +9 in a
    completely won position is not called a blunder. ``winning`` and ``lost`` are the
    centipawn levels used by the mate rules in :func:`classify`.
    """

    excellent: int = 20
    good: int = 60
    inaccuracy: int = 120
    mistake: int = 250
    clamp: int = 1000
    winning: int = 500
    lost: int = 1000

    def __post_init__(self) -> None:
        bounds = (0, self.excellent, self.good, self.inaccuracy, self.mistake)
        if any(a >= b for a, b in itertools.pairwise(bounds)):
            raise ValueError("thresholds must be positive and strictly increasing")
        if self.clamp <= self.mistake or self.winning <= 0 or self.lost <= 0:
            raise ValueError("clamp must exceed the mistake bound; winning/lost must be > 0")

    def for_cpl(self, cpl: int) -> Classification:
        if cpl <= self.excellent:
            return Classification.EXCELLENT
        if cpl <= self.good:
            return Classification.GOOD
        if cpl <= self.inaccuracy:
            return Classification.INACCURACY
        if cpl <= self.mistake:
            return Classification.MISTAKE
        return Classification.BLUNDER


DEFAULT_THRESHOLDS = Thresholds()


@dataclass(frozen=True, slots=True)
class Score:
    """A search score from one side's point of view: centipawns or a forced mate.

    ``mate`` is ``None`` for an ordinary score. Otherwise it is the number of moves of the
    mating side: ``+n`` means this side mates in *n*, ``-n`` means it is mated in *n*
    (``n >= 1``). ``cp`` is only meaningful when ``mate`` is ``None``.
    """

    cp: int = 0
    mate: int | None = None

    def __post_init__(self) -> None:
        if self.mate == 0:
            raise ValueError("mate distance must be non-zero (a mated position has no score)")

    @classmethod
    def from_result(cls, result: SearchResult) -> Score:
        """Score of the searched position for its side to move."""
        if result.mate is not None and result.mate != 0:
            return cls(0, result.mate)
        return cls(result.score, None)

    @property
    def is_mate(self) -> bool:
        return self.mate is not None

    def key(self) -> tuple[int, int]:
        """Sort key: larger is better for this side (mating > any cp > being mated)."""
        if self.mate is None:
            return (1, self.cp)
        if self.mate > 0:
            return (2, -self.mate)  # a faster mate is better
        return (0, -self.mate)  # being mated later is better

    def negated(self) -> Score:
        """The same evaluation from the opponent's point of view."""
        return Score(-self.cp, None) if self.mate is None else Score(0, -self.mate)

    def before_move(self) -> Score:
        """Score of the position *before* the move that led here, for the side that moved.

        ``self`` is the score of the position after the move, for the side now to move. Mate
        distances are counted from the earlier position: if the side now to move is mated in
        *k*, the mover mates in *k + 1* (counting the move just played); if the side now to
        move mates in *m*, the mover is mated in *m*.
        """
        if self.mate is None:
            return Score(-self.cp, None)
        return Score(0, -self.mate + 1) if self.mate < 0 else Score(0, -self.mate)

    def after_move(self) -> Score | None:
        """Inverse of :meth:`before_move`; ``None`` when the move mates (no position score)."""
        if self.mate is None:
            return Score(-self.cp, None)
        if self.mate == 1:
            return None
        return Score(0, -(self.mate - 1)) if self.mate > 0 else Score(0, -self.mate)

    def for_white(self, side: int) -> Score:
        """Convert a score for ``side`` to White's point of view."""
        return self if side == WHITE else self.negated()

    def format(self) -> str:
        """``+0.35``, ``-1.20``, ``0.00``, ``M3`` (this side mates), ``-M2`` (is mated)."""
        if self.mate is not None:
            return f"M{self.mate}" if self.mate > 0 else f"-M{-self.mate}"
        if self.cp == 0:
            return "0.00"
        return f"{self.cp / 100:+.2f}"


@dataclass(frozen=True, slots=True)
class MoveAnalysis:
    """The analysis of one played move. Scores are from the mover's point of view and count
    mate distances from the position before the move."""

    mover: int
    move: str
    move_san: str
    best_move: str
    best_san: str
    best: Score  # score of the engine's move used in the comparison
    played: Score
    cpl: int | None  # best - played in centipawns; None when a mate score is involved
    classification: Classification
    depth: int  # root search depth (the child search uses depth - 1)
    reason: str  # one-line explanation, e.g. "missed a forced mate"
    root: Score  # depth-D score of the position before the move (the evaluation bar uses it)
    low_confidence: bool = False
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def is_engine_choice(self) -> bool:
        return self.move == self.best_move

    def best_for_white(self) -> Score:
        return self.best.for_white(self.mover)

    def played_for_white(self) -> Score:
        return self.played.for_white(self.mover)


def classify(
    best: Score, played: Score, thresholds: Thresholds = DEFAULT_THRESHOLDS
) -> tuple[Classification, int | None, str]:
    """Classify a move that is *not* the engine's choice and scores worse than it.

    Both scores are from the mover's perspective. Returns (classification, CPL or ``None``
    when a mate score is involved, short reason).
    """
    t = thresholds
    c = Classification
    if best.mate is not None and best.mate > 0:  # the mover had a forced mate
        if played.mate is not None and played.mate > 0:
            delay = played.mate - best.mate
            if delay <= 0:
                return c.BEST, None, "mates as fast as the best move"
            if delay <= 2:
                return c.EXCELLENT, None, "still mates, slightly slower"
            return c.GOOD, None, "still mates, but much slower"
        if played.mate is not None:
            return c.BLUNDER, None, "had a forced mate, allowed one instead"
        if played.cp >= t.winning:
            return c.INACCURACY, None, "missed a forced mate (still winning)"
        if played.cp >= 200:
            return c.MISTAKE, None, "missed a forced mate"
        return c.BLUNDER, None, "missed a forced mate and threw the win away"

    if best.mate is not None:  # the mover was getting mated whatever they played
        if played.mate is not None and played.mate < 0:
            if -played.mate >= -best.mate:
                return c.BEST, None, "delays the mate as long as possible"
            return c.INACCURACY, None, "hastens an unavoidable mate"
        # The played-move search no longer sees the mate (shallower horizon): no loss.
        return c.BEST, None, "the mate is unavoidable"

    if played.mate is not None and played.mate < 0:  # allowed the opponent a forced mate
        if best.cp <= -t.lost:
            return c.MISTAKE, None, "allows a forced mate in a lost position"
        return c.BLUNDER, None, "allows a forced mate"

    if played.mate is not None:  # played finds a mate the root search did not see
        return c.BEST, None, "finds a forced mate"

    clamp = t.clamp
    best_cp = max(-clamp, min(clamp, best.cp))
    played_cp = max(-clamp, min(clamp, played.cp))
    cpl = max(0, best_cp - played_cp)
    if cpl == 0:
        return t.for_cpl(0), 0, "no measurable loss"
    unit = "centipawn" if cpl == 1 else "centipawns"
    return t.for_cpl(cpl), cpl, f"{cpl} {unit} worse than the best move"


def _searched(result: SearchResult, stop: threading.Event | None) -> bool:
    return not result.stopped and not (stop is not None and stop.is_set())


def analyse_move(
    engine: Engine,
    position: Position,
    move: str,
    depth: int,
    *,
    thresholds: Thresholds = DEFAULT_THRESHOLDS,
    stop_event: threading.Event | None = None,
    root: SearchResult | None = None,
) -> MoveAnalysis | None:
    """Analyse ``move`` (UCI, legal) played from ``position``; ``None`` if stopped.

    ``root`` may supply an existing search of ``position`` to depth ``depth`` (for example the
    gameplay search that chose the move); it must come from a comparable fixed-depth search.
    ``position`` is not modified.
    """
    if depth < 2:
        raise ValueError("analysis depth must be at least 2")
    mover = position.side
    if move not in position.legal_moves():
        raise ValueError(f"illegal move {move!r} in {position.fen()}")
    move_san = position.san(move)
    if root is None:
        root = engine.search(position, SearchLimits(depth=depth), stop_event=stop_event)
        if not _searched(root, stop_event):
            return None
    if root.best_move is None:
        raise ValueError("the position has no legal moves")
    best = Score.from_result(root)
    best_san = position.san(root.best_move)

    def result(
        best_score: Score,
        played: Score,
        classification: Classification,
        cpl: int | None,
        reason: str,
        low: bool = False,
        notes: tuple[str, ...] = (),
    ) -> MoveAnalysis:
        return MoveAnalysis(
            mover, move, move_san, root.best_move or "", best_san, best_score, played, cpl,
            classification, depth, reason, best, low, notes,
        )  # fmt: skip

    if move == root.best_move:
        cpl0 = None if best.is_mate else 0
        return result(best, best, Classification.BEST, cpl0, "the engine's choice")

    def score_after(uci: str) -> Score | None:
        """Mover-relative score of ``uci`` via a depth-1-shallower search (None if stopped)."""
        child = position.copy()
        child.push_uci(uci)
        outcome = child.outcome()
        if outcome is not None:  # checkmate or an automatic draw: nothing to search
            return Score(0, 1) if outcome.winner == mover else Score(0, None)
        found = engine.search(child, SearchLimits(depth=depth - 1), stop_event=stop_event)
        if not _searched(found, stop_event):
            return None
        return Score.from_result(found).before_move()

    played = score_after(move)
    if played is None:
        return None
    if played.key() < best.key():
        classification, cpl, reason = classify(best, played, thresholds)
        return result(best, played, classification, cpl, reason)

    # The played move looks at least as good as the engine's choice. Re-score the engine's
    # move with the same child search so that both sides of the comparison match.
    best_child = score_after(root.best_move)
    if best_child is None:
        return None
    if best.is_mate or played.is_mate:
        disagreement = played.key() != best.key()
    else:
        disagreement = played.cp - best.cp > DISAGREEMENT_CP
    notes = (
        ("the root and played-move searches disagreed; the best move was re-checked",)
        if disagreement
        else ()
    )
    if played.key() >= best_child.key():
        cpl = None if played.is_mate or best_child.is_mate else 0
        return result(
            best_child, played, Classification.BEST, cpl,
            "as good as the engine's move (verified)", disagreement, notes,
        )  # fmt: skip
    classification, cpl, reason = classify(best_child, played, thresholds)
    return result(best_child, played, classification, cpl, reason, disagreement, notes)
