"""Regression tests for bugs found during development (one test per bug)."""

from __future__ import annotations

import time

from ferz.core.position import Position
from ferz.evaluation import weights
from ferz.evaluation.evaluator import evaluate
from ferz.search.engine import Engine
from ferz.search.limits import SearchLimits, TimeBudget
from ferz.search.search import Searcher


def test_tempo_bonus_goes_to_the_side_to_move() -> None:
    """Bug: the tempo bonus was added to the White-relative score before the side-to-move
    flip, so it rewarded White even when Black was to move."""
    white = Position("4k3/8/8/8/8/8/8/4K3 w - - 0 1")
    black = Position("4k3/8/8/8/8/8/8/4K3 b - - 0 1")
    assert evaluate(white) == weights.TEMPO
    assert evaluate(black) == weights.TEMPO


def test_taper_rounding_is_colour_symmetric() -> None:
    """Bug: floor division of negative tapered scores made mirrored positions differ by 1 cp."""
    fen = "4k3/8/8/8/8/8/R7/4K3 w - - 0 1"
    mirrored = "4k3/r7/8/8/8/8/8/4K3 b - - 0 1"
    assert evaluate(Position(fen)) == evaluate(Position(mirrored))


def test_deadline_is_respected_by_slow_searches() -> None:
    """Bug: the stop/deadline check ran only every 1,024 nodes, so a slow search (busy or slow
    machine) could overrun ``movetime`` by a large margin."""

    def slow_evaluate(pos: Position) -> int:
        time.sleep(0.0005)  # ~2k evaluations per second
        return evaluate(pos)

    searcher = Searcher(evaluator=slow_evaluate)
    start = time.perf_counter()
    result = searcher.run(Position(), SearchLimits(movetime=200), TimeBudget(0.2, 0.2))
    elapsed = time.perf_counter() - start
    assert result.best_move is not None
    assert elapsed < 0.35, elapsed


def test_engine_search_does_not_mutate_callers_position() -> None:
    """Guard: searches must work on a copy even when aborted mid-tree."""
    pos = Position("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1")
    before = pos.fen(), pos.hash, list(pos.history)
    Engine().search(pos, SearchLimits(nodes=777))
    assert (pos.fen(), pos.hash, list(pos.history)) == before


def test_a_one_centipawn_loss_is_singular() -> None:
    # The review panel showed "1 centipawns worse than the best move" (found in Phase 16).
    from ferz.analysis import Score, classify

    _, cpl, reason = classify(Score(35), Score(34))
    assert cpl == 1 and reason == "1 centipawn worse than the best move"
    _, cpl, reason = classify(Score(35), Score(33))
    assert reason == "2 centipawns worse than the best move"
