"""Board widget: rendering, click-to-move, drag-and-drop and the promotion chooser."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ferz import Position
from ferz.core.constants import SQUARE_NAMES
from ferz.gui import theme
from ferz.gui.widgets.board import BoardState, BoardWidget
from tests.gui.conftest import process_events, wait_until

LEFT = Qt.MouseButton.LeftButton
NO_MOD = Qt.KeyboardModifier.NoModifier


def sq(name: str) -> int:
    return SQUARE_NAMES.index(name)


@pytest.fixture
def board(qapp: QApplication) -> BoardWidget:
    widget = BoardWidget()
    widget.resize(480, 480)  # 60 px squares
    widget.show()
    process_events()
    return widget


def interactive(board: BoardWidget, fen: str | None = None) -> list[str]:
    """Show ``fen`` with its legal moves enabled; return the list collecting emitted moves."""
    position = Position(fen) if fen else Position()
    board.set_state(BoardState.from_position(position, interactive=True))
    emitted: list[str] = []
    board.move_requested.connect(emitted.append)
    return emitted


def click(board: BoardWidget, name: str) -> None:
    QTest.mouseClick(board, LEFT, NO_MOD, board.square_center(sq(name)))


def drag(board: BoardWidget, start: QPoint, end: QPoint) -> None:
    QTest.mousePress(board, LEFT, NO_MOD, start)
    middle = QPoint((start.x() + end.x()) // 2, (start.y() + end.y()) // 2)
    for point in (start + QPoint(4, 4), start + QPoint(14, 14), middle, end):
        QTest.mouseMove(board, point)
    QTest.mouseRelease(board, LEFT, NO_MOD, end)


# Read widget state through functions: mypy would otherwise narrow the properties across the
# QTest calls that change them and flag later assertions as unreachable.
def selected(board: BoardWidget) -> int | None:
    return board.selected_square


def dragging(board: BoardWidget) -> bool:
    return board.dragging


def promoting(board: BoardWidget) -> bool:
    return board.promotion_pending


def pixel(board: BoardWidget, point: QPoint) -> QColor:
    return board.grab().toImage().pixelColor(point)


# ---------------------------------------------------------------------------------- rendering


def test_starting_position_renders_with_white_at_the_bottom(board: BoardWidget) -> None:
    assert board.state.pieces == tuple(Position().board)
    g = board.board_geometry()
    assert g.square == 60 and (g.x, g.y) == (0, 0)
    light = QColor(theme.BOARD_THEMES["meadow"].light)
    dark = QColor(theme.BOARD_THEMES["meadow"].dark)
    # Empty squares show the theme colours: a3 is dark, b3 light (a1 is a dark square).
    assert pixel(board, board.square_center(sq("a3"))) == dark
    assert pixel(board, board.square_center(sq("b3"))) == light
    assert board.square_center(sq("a1")) == QPoint(30, 450)  # bottom-left
    assert board.square_center(sq("h8")) == QPoint(450, 30)  # top-right
    # Pieces are drawn on occupied squares (the square colour is covered at the centre).
    for name in ("e1", "d8", "a2", "h7"):
        centre = pixel(board, board.square_center(sq(name)))
        assert centre not in (light, dark), name


def test_flipped_board_puts_black_at_the_bottom(board: BoardWidget) -> None:
    board.set_flipped(True)
    assert board.square_center(sq("h8")) == QPoint(30, 450)
    assert board.square_center(sq("a1")) == QPoint(450, 30)
    dark = QColor(theme.BOARD_THEMES["meadow"].dark)
    assert pixel(board, board.square_center(sq("a3"))) == dark


def test_board_stays_square_and_centred_when_resized(board: BoardWidget) -> None:
    board.resize(900, 500)
    process_events()
    g = board.board_geometry()
    assert g.size == 496 and g.square == 62
    assert g.x == (900 - 496) / 2


def test_check_and_last_move_are_highlighted(board: BoardWidget) -> None:
    position = Position("4k3/8/8/8/8/8/4q3/4K3 w - - 0 1")  # white king in check
    state = BoardState.from_position(position, last_move=(sq("e5"), sq("e2")))
    assert state.check_square == sq("e1")
    board.set_state(state)
    base = QColor(theme.BOARD_THEMES["meadow"].light)  # e5 is a light square
    assert pixel(board, board.square_center(sq("e5"))) != base  # last-move tint


# ---------------------------------------------------------------------------------- clicks


def test_click_to_move(board: BoardWidget) -> None:
    emitted = interactive(board)
    click(board, "e2")
    assert selected(board) == sq("e2")
    click(board, "e4")
    assert emitted == ["e2e4"]
    assert selected(board) is None


def test_invalid_destination_and_reselection(board: BoardWidget) -> None:
    emitted = interactive(board)
    click(board, "g1")
    assert selected(board) == sq("g1")
    click(board, "b1")  # another friendly piece: selection moves
    assert selected(board) == sq("b1")
    click(board, "b4")  # not a knight move: nothing happens, selection ends
    assert selected(board) is None
    click(board, "e7")  # opponent piece: cannot be selected
    assert selected(board) is None
    click(board, "a1")  # rook without legal moves: cannot be selected
    assert selected(board) is None
    assert emitted == []


def test_clicking_the_selected_piece_again_deselects(board: BoardWidget) -> None:
    interactive(board)
    click(board, "e2")
    click(board, "e2")
    assert selected(board) is None


def test_view_only_board_ignores_input(board: BoardWidget) -> None:
    board.set_state(BoardState.from_position(Position(), interactive=False))
    emitted: list[str] = []
    board.move_requested.connect(emitted.append)
    click(board, "e2")
    click(board, "e4")
    drag(board, board.square_center(sq("d2")), board.square_center(sq("d4")))
    assert emitted == [] and selected(board) is None


def test_castling_is_submitted_as_the_king_move(board: BoardWidget) -> None:
    emitted = interactive(board, "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
    click(board, "e1")
    click(board, "g1")
    assert emitted == ["e1g1"]


# ---------------------------------------------------------------------------------- dragging


def test_drag_and_drop(board: BoardWidget) -> None:
    emitted = interactive(board)
    drag(board, board.square_center(sq("g1")), board.square_center(sq("f3")))
    assert emitted == ["g1f3"]
    assert not dragging(board)


def test_drag_shows_piece_following_the_pointer(board: BoardWidget) -> None:
    interactive(board)
    start = board.square_center(sq("e2"))
    corner = start + QPoint(-27, -27)  # inside e2 but outside the pawn's outline

    def centre_matches_corner() -> bool:
        image = board.grab().toImage()
        return image.pixelColor(start) == image.pixelColor(corner)

    assert not centre_matches_corner()  # the pawn covers the centre
    QTest.mousePress(board, LEFT, NO_MOD, start)
    pointer = board.square_center(sq("c5"))
    QTest.mouseMove(board, start + QPoint(10, -10))
    QTest.mouseMove(board, pointer)
    assert dragging(board)
    assert centre_matches_corner()  # origin drawn empty: no duplicated piece
    image = board.grab().toImage()
    c5_corner = pointer + QPoint(-27, -27)
    assert image.pixelColor(pointer) != image.pixelColor(c5_corner)  # piece under the pointer
    QTest.mouseRelease(board, LEFT, NO_MOD, pointer)
    assert not dragging(board)


def test_illegal_drop_returns_the_piece(board: BoardWidget) -> None:
    emitted = interactive(board)
    drag(board, board.square_center(sq("e2")), board.square_center(sq("e5")))
    assert emitted == [] and selected(board) is None and not dragging(board)


def test_drop_outside_the_board_is_harmless(board: BoardWidget) -> None:
    board.resize(600, 480)  # 60 px of margin left and right of the board
    process_events()
    emitted = interactive(board)
    drag(board, board.square_center(sq("e2")), QPoint(5, 200))
    assert emitted == [] and not dragging(board)


def test_drop_back_on_origin_keeps_the_selection(board: BoardWidget) -> None:
    emitted = interactive(board)
    start = board.square_center(sq("e2"))
    drag(board, start, start + QPoint(18, 18))  # still inside e2
    assert selected(board) == sq("e2")
    click(board, "e3")
    assert emitted == ["e2e3"]


def test_new_state_cancels_a_drag(board: BoardWidget) -> None:
    emitted = interactive(board)
    start = board.square_center(sq("e2"))
    QTest.mousePress(board, LEFT, NO_MOD, start)
    QTest.mouseMove(board, start + QPoint(0, -70))
    assert dragging(board)
    after = Position()
    after.push_uci("d2d4")
    board.set_state(BoardState.from_position(after, interactive=False))
    assert not dragging(board)
    QTest.mouseRelease(board, LEFT, NO_MOD, board.square_center(sq("e4")))
    assert emitted == []


# ---------------------------------------------------------------------------------- promotion

PROMOTION_FEN = "4k3/2P5/8/8/8/8/8/4K3 w - - 0 1"


@pytest.mark.parametrize("letter", ["q", "n", "r", "b"])
def test_promotion_chooser(board: BoardWidget, letter: str) -> None:
    emitted = interactive(board, PROMOTION_FEN)
    click(board, "c7")
    click(board, "c8")
    assert promoting(board) and emitted == []
    QTest.mouseClick(board, LEFT, NO_MOD, board.promotion_choice_center(letter))
    assert emitted == [f"c7c8{letter}"]
    assert not promoting(board)


def test_promotion_by_drag_on_a_flipped_board(board: BoardWidget) -> None:
    emitted = interactive(board, "4k3/8/8/8/8/8/5p2/K7 b - - 0 1")
    board.set_flipped(True)
    drag(board, board.square_center(sq("f2")), board.square_center(sq("f1")))
    assert promoting(board)
    QTest.mouseClick(board, LEFT, NO_MOD, board.promotion_choice_center("r"))
    assert emitted == ["f2f1r"]


def test_promotion_can_be_cancelled(board: BoardWidget) -> None:
    emitted = interactive(board, PROMOTION_FEN)
    click(board, "c7")
    click(board, "c8")
    QTest.keyClick(board, Qt.Key.Key_Escape)
    assert not promoting(board)
    click(board, "c7")
    click(board, "c8")
    QTest.mouseClick(board, LEFT, NO_MOD, board.square_center(sq("h1")))  # outside chooser
    assert not promoting(board)
    assert emitted == []


# ------------------------------------------------------------------------------- animation


def play(board: BoardWidget, fen: str | None, move: str) -> None:
    """Show the position after ``move`` the way the main window does (with its last move)."""
    position = Position(fen) if fen else Position()
    position.push_uci(move)
    last = (sq(move[:2]), sq(move[2:4]))
    board.set_state(BoardState.from_position(position, interactive=True, last_move=last))


def animating(board: BoardWidget) -> bool:
    return board.animating


def test_moves_slide_and_land(board: BoardWidget) -> None:
    board.animation_ms = 5000  # slow enough to look at the first frame
    board.highlight_last_move = False  # compare against the plain square colour
    light = QColor(theme.BOARD_THEMES["meadow"].light)  # e4 is a light square
    play(board, None, "e2e4")
    assert animating(board)
    # The pawn is still near e2: the target square shows its own colour, not the pawn.
    assert pixel(board, board.square_center(sq("e4"))) == light
    assert board.state.pieces[sq("e4")]  # ... although the state is already the new one
    board.finish_animation()
    assert not animating(board)
    assert pixel(board, board.square_center(sq("e4"))) != light


def test_animation_finishes_by_itself(board: BoardWidget) -> None:
    board.animation_ms = 60
    play(board, None, "g1f3")
    assert animating(board)
    wait_until(lambda: not animating(board), timeout=2.0)


def test_animation_can_be_switched_off(board: BoardWidget) -> None:
    board.animation_ms = 0
    play(board, None, "e2e4")
    assert not animating(board)


def test_dropped_piece_does_not_slide_again(board: BoardWidget) -> None:
    emitted = interactive(board)
    drag(board, board.square_center(sq("e2")), board.square_center(sq("e4")))
    assert emitted == ["e2e4"]
    play(board, None, "e2e4")
    assert not animating(board)
    # The engine's reply (not dropped by the user) slides.
    position = Position()
    position.push_uci("e2e4")
    play(board, position.fen(), "e7e5")
    assert animating(board)


def test_castling_by_drag_still_slides_the_rook(board: BoardWidget) -> None:
    fen = "4k3/8/8/8/8/8/8/4K2R w K - 0 1"
    emitted = interactive(board, fen)
    drag(board, board.square_center(sq("e1")), board.square_center(sq("g1")))
    assert emitted == ["e1g1"]
    play(board, fen, "e1g1")
    assert animating(board)
    assert {(m.origin, m.target) for m in board._motions} == {(sq("h1"), sq("f1"))}


def test_clicking_finishes_the_animation(board: BoardWidget) -> None:
    board.animation_ms = 5000
    play(board, None, "e2e4")
    assert animating(board)
    click(board, "d7")
    assert not animating(board)


def test_flipping_finishes_the_animation(board: BoardWidget) -> None:
    board.animation_ms = 5000
    play(board, None, "e2e4")
    board.set_flipped(True)
    assert not animating(board)
