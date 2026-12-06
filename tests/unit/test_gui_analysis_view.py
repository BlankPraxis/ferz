"""Evaluation-bar mapping and review texts (pure Python; no Qt needed)."""

from __future__ import annotations

import dataclasses

import pytest

from ferz import BLACK, WHITE
from ferz.analysis import Classification, MoveAnalysis, Score
from ferz.gui.analysis_view import move_label, move_tooltip, review_text, white_share
from ferz.gui.session import AnalysisState, MoveRecord


def test_share_is_balanced_symmetric_monotonic_and_bounded() -> None:
    assert white_share(Score(0)) == 0.5
    previous = 0.0
    for cp in range(-3000, 3001, 25):
        share = white_share(Score(cp))
        assert 0.05 <= share <= 0.95
        assert share >= previous
        assert share == pytest.approx(1 - white_share(Score(-cp)))
        previous = share
    assert white_share(Score(100)) == pytest.approx(0.6225, abs=1e-3)
    assert white_share(Score(300)) == pytest.approx(0.8176, abs=1e-3)


def test_mates_fill_the_bar() -> None:
    assert white_share(Score(0, 3)) == 1.0
    assert white_share(Score(0, -1)) == 0.0
    assert white_share(Score(99_999)) < white_share(Score(0, 40))


def record(color: int = WHITE, state: AnalysisState | None = None) -> MoveRecord:
    san = "Nf3" if color == WHITE else "Nc6"
    return MoveRecord(3 if color == WHITE else 4, color, 2, "g1f3", san, 6, 21, None, state)


def analysis(
    mover: int, best: Score, played: Score, cpl: int | None, cls: Classification
) -> MoveAnalysis:
    return MoveAnalysis(
        mover, "g1f3", "Nf3", "d2d4", "d4", best, played, cpl, cls, 6, "a reason", best
    )


def test_move_labels() -> None:
    assert move_label(record(WHITE)) == "2. Nf3"
    assert move_label(record(BLACK)) == "2… Nc6"


@pytest.mark.parametrize(
    ("state", "headline"),
    [
        (None, "Not analysed."),
        (AnalysisState.PENDING, "Waiting for analysis…"),
        (AnalysisState.ANALYZING, "Analysing…"),
        (AnalysisState.UNAVAILABLE, "Analysis unavailable for this move."),
        (AnalysisState.CANCELLED, "Not analysed (analysis was switched off)."),
    ],
)
def test_review_text_for_unfinished_states(state: AnalysisState | None, headline: str) -> None:
    text = review_text(record(state=state))
    assert text.headline == headline and text.quality is None and not text.rows


def test_review_text_shows_white_relative_values() -> None:
    r = record(BLACK, AnalysisState.COMPLETE)
    r.analysis = analysis(BLACK, Score(140), Score(85), 55, Classification.GOOD)
    text = review_text(r)
    assert text.quality == "good" and text.headline == "Good" and text.reason == "A reason"
    # The mover is Black: +1.40 for Black is -1.40 from White's side.
    assert dict(text.rows) == {
        "Played": "Nf3   -0.85",
        "Best": "d4   -1.40",
        "Loss": "55 cp",
        "Depth": "6",
    }
    tip = move_tooltip(r)
    assert (
        tip.startswith("2… Nc6 — Good") and "Loss: 55 cp" in tip and "White's point of view" in tip
    )


def test_review_text_for_mates_has_no_centipawn_loss() -> None:
    r = record(WHITE, AnalysisState.COMPLETE)
    r.analysis = analysis(WHITE, Score(0, 2), Score(600), None, Classification.INACCURACY)
    rows = dict(review_text(r).rows)
    assert rows["Best"] == "d4   M2" and rows["Played"] == "Nf3   +6.00" and "Loss" not in rows


def test_engine_choice_shows_only_the_played_move() -> None:
    r = record(WHITE, AnalysisState.COMPLETE)
    a = MoveAnalysis(WHITE, "g1f3", "Nf3", "g1f3", "Nf3", Score(20), Score(20), 0,
                     Classification.BEST, 6, "the engine's choice", Score(20))  # fmt: skip
    r.analysis = a
    text = review_text(r)
    assert [label for label, _ in text.rows] == ["Played", "Depth"]
    assert text.headline == "Best"


def test_low_confidence_is_reported() -> None:
    r = record(WHITE, AnalysisState.COMPLETE)
    a = analysis(WHITE, Score(10), Score(10), 0, Classification.BEST)
    r.analysis = dataclasses.replace(a, low_confidence=True)
    assert review_text(r).note.startswith("Low confidence")
