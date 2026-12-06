"""Piece-movement planning for the board animation (pure Python; no Qt needed)."""

from __future__ import annotations

import pytest

from ferz.core.constants import SQUARE_NAMES
from ferz.core.position import Position
from ferz.gui.motion import Motion, plan_motions


def sq(name: str) -> int:
    return SQUARE_NAMES.index(name)


def after(fen: str, *moves: str) -> tuple[tuple[int, ...], tuple[int, ...]]:
    position = Position.from_fen(fen)
    before = tuple(position.board)
    for move in moves:
        position.push_uci(move)
    return before, tuple(position.board)


def slides(motions: tuple[Motion, ...] | None) -> set[tuple[str, str]]:
    assert motions is not None
    return {(SQUARE_NAMES[m.origin], SQUARE_NAMES[m.target]) for m in motions}


START = Position.starting().fen()


def test_no_change_and_a_plain_move() -> None:
    board = tuple(Position.starting().board)
    assert plan_motions(board, board) == ()
    before, now = after(START, "e2e4")
    (motion,) = plan_motions(before, now, (sq("e2"), sq("e4"))) or ()
    assert motion == Motion(before[sq("e2")], sq("e2"), sq("e4"), 0)


def test_capture_fades_the_captured_piece() -> None:
    before, now = after("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1", "e4d5")
    (motion,) = plan_motions(before, now) or ()
    assert slides((motion,)) == {("e4", "d5")}
    assert motion.captured == before[sq("d5")] != 0


@pytest.mark.parametrize(
    ("move", "expected"),
    [("e1g1", {("e1", "g1"), ("h1", "f1")}), ("e1c1", {("e1", "c1"), ("a1", "d1")})],
)
def test_castling_moves_king_and_rook(move: str, expected: set[tuple[str, str]]) -> None:
    before, now = after("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1", move)
    assert slides(plan_motions(before, now)) == expected


def test_en_passant_pawn_disappears() -> None:
    before, now = after("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1", "e5d6")
    assert slides(plan_motions(before, now)) == {("e5", "d6")}


def test_promotion_travels_as_a_pawn() -> None:
    before, now = after("4k3/P7/8/8/8/8/8/4K3 w - - 0 1", "a7a8q")
    for hint in ((sq("a7"), sq("a8")), None):
        (motion,) = plan_motions(before, now, hint) or ()
        assert (motion.origin, motion.target) == (sq("a7"), sq("a8"))
        assert motion.piece == before[sq("a7")]  # the pawn; the queen appears on arrival


def test_undo_reverses_and_restores_captures() -> None:
    fen = "4k3/8/8/3p4/8/4N3/8/4K3 w - - 0 1"
    before, now = after(fen, "e3d5")
    # Undo is the reverse change: the knight slides back, the pawn reappears without a slide.
    assert slides(plan_motions(now, before)) == {("d5", "e3")}
    # Undo of a promotion: the queen slides back and becomes a pawn again.
    before, now = after("4k3/P7/8/8/8/8/8/4K3 w - - 0 1", "a7a8q")
    assert slides(plan_motions(now, before)) == {("a8", "a7")}


def test_undo_of_two_plies_moves_both_pieces() -> None:
    before, now = after(START, "g1f3", "g8f6")
    assert slides(plan_motions(now, before)) == {("f3", "g1"), ("f6", "g8")}


def test_hint_resolves_two_identical_pieces() -> None:
    # Knights on b1 and f1 can both reach d2. Without a hint the nearer one is chosen.
    fen = "4k3/8/8/8/8/8/8/1N2KN2 w - - 0 1"
    for move in ("b1d2", "f1d2"):
        before, now = after(fen, move)
        assert slides(plan_motions(before, now, (sq(move[:2]), sq("d2")))) == {(move[:2], "d2")}


def test_large_jumps_are_not_animated() -> None:
    before, now = after(START, "e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "g8f6")
    assert plan_motions(now, before) is None
