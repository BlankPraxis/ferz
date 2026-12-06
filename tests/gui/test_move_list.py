"""Move history panel and position navigation in the main window.

The engine is the scripted stand-in from ``test_controller`` so that its replies, and when they
arrive, are decided by the test.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ferz import WHITE, Position
from ferz.gui.app import LaunchOptions
from ferz.gui.controller import GameController
from ferz.gui.main_window import MainWindow
from ferz.gui.settings import GameSetup
from ferz.gui.widgets.icons import NAV_KINDS, nav_icon
from ferz.gui.widgets.move_list import (
    CURRENT_ROLE,
    PENDING_ROLE,
    QUALITY_ROLE,
    MoveCell,
    MoveListView,
    cell_of,
)
from tests.gui.conftest import process_events, wait_until
from tests.gui.test_controller import FAST, ScriptedEngine


@pytest.fixture
def engine() -> ScriptedEngine:
    return ScriptedEngine()


@pytest.fixture
def window(qapp: QApplication, engine: ScriptedEngine) -> Iterator[MainWindow]:
    controller = GameController(FAST)
    controller._engine = engine  # type: ignore[assignment]
    w = MainWindow(LaunchOptions(), controller=controller)
    w.confirmations = False
    w.show()
    process_events()
    yield w
    w.close()
    controller.shutdown()


def play(window: MainWindow, engine: ScriptedEngine, *pairs: tuple[str, str]) -> None:
    """Play (human move, engine reply) pairs."""
    c = window.controller
    for human, reply in pairs:
        target = c.session.ply + 2
        assert c.human_move(human)
        engine.wait_started()
        engine.release(reply)
        wait_until(lambda target=target: c.session.ply == target)  # type: ignore[misc]
    process_events()


def cell_text(window: MainWindow, row: int, column: int) -> str:
    model = window.move_list.move_model
    return str(model.data(model.index(row, column)) or "")


def click_ply(window: MainWindow, ply: int) -> None:
    view = window.move_list
    index = view.move_model.index(*cell_of(ply, view.move_model.first_side))
    view.scrollTo(index)
    QTest.mouseClick(
        view.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        view.visualRect(index).center(),
    )


def test_moves_are_listed_in_san_by_move_number(window: MainWindow, engine: ScriptedEngine) -> None:
    play(window, engine, ("e2e4", "e7e5"), ("g1f3", "b8c6"), ("f1b5", "a7a6"))
    model = window.move_list.move_model
    assert model.rowCount() == 3
    rows = [[cell_text(window, r, col) for col in range(3)] for r in range(3)]
    assert rows == [["1.", "e4", "e5"], ["2.", "Nf3", "Nc6"], ["3.", "Bb5", "a6"]]
    assert model.headerData(1, Qt.Orientation.Horizontal) == "White"
    # A human move alone adds a half-filled row.
    assert window.controller.human_move("b5a4")
    process_events()
    assert model.rowCount() == 4 and cell_text(window, 3, 1) == "Ba4"
    assert cell_text(window, 3, 2) == ""


def test_clicking_a_move_shows_that_position_without_touching_the_game(
    window: MainWindow, engine: ScriptedEngine
) -> None:
    play(window, engine, ("e2e4", "e7e5"), ("g1f3", "b8c6"))
    c = window.controller
    live_fen = c.session.position.fen()
    click_ply(window, 3)  # 2. Nf3
    assert c.display_ply == 3 and c.reviewing
    expected = Position()
    for uci in ("e2e4", "e7e5", "g1f3"):
        expected.push_uci(uci)
    assert c.displayed_position().fen() == expected.fen()
    assert not window.board.state.legal_moves  # no moving from a historical position
    assert window.review_banner.isVisible()
    assert window.review_banner.text() == "Reviewing 2. Nf3 — back to game"
    click_ply(window, 2)
    assert window.review_banner.text() == "Reviewing 1… e5 — back to game"
    assert c.session.position.fen() == live_fen and c.session.ply == 4
    window.review_banner.click()
    assert not c.reviewing and not window.review_banner.isVisible()
    assert window.board.state.legal_moves


def test_clicking_the_latest_move_returns_to_the_live_game(
    window: MainWindow, engine: ScriptedEngine
) -> None:
    play(window, engine, ("d2d4", "d7d5"))
    click_ply(window, 1)
    assert window.controller.reviewing
    click_ply(window, 2)
    assert not window.controller.reviewing


def test_keyboard_navigation(window: MainWindow, engine: ScriptedEngine) -> None:
    play(window, engine, ("e2e4", "c7c5"), ("g1f3", "d7d6"))
    c = window.controller
    QTest.keyClick(window, Qt.Key.Key_Left)
    assert c.display_ply == 3
    QTest.keyClick(window, Qt.Key.Key_Left)
    assert c.display_ply == 2 and window.move_list.move_model.data(
        window.move_list.move_model.index(0, 2), Qt.ItemDataRole.UserRole + 1
    )
    QTest.keyClick(window, Qt.Key.Key_Home)
    assert c.display_ply == 0
    assert window.review_banner.text() == "Reviewing the start position — back to game"
    assert c.displayed_position().fen() == Position().fen()
    QTest.keyClick(window, Qt.Key.Key_Left)  # already at the start
    assert c.display_ply == 0
    QTest.keyClick(window, Qt.Key.Key_Right)
    assert c.display_ply == 1
    QTest.keyClick(window, Qt.Key.Key_End)
    assert not c.reviewing and c.display_ply == 4
    QTest.keyClick(window, Qt.Key.Key_Right)  # already live
    assert not c.reviewing


def test_navigation_buttons_and_their_enabled_state(
    window: MainWindow, engine: ScriptedEngine
) -> None:
    buttons = window.nav_buttons
    assert not any(b.isEnabled() for b in buttons.values())  # no moves yet
    play(window, engine, ("e2e4", "e7e5"))
    assert buttons["first"].isEnabled() and buttons["previous"].isEnabled()
    assert not buttons["next"].isEnabled() and not buttons["last"].isEnabled()
    buttons["previous"].click()
    assert window.controller.display_ply == 1
    assert all(b.isEnabled() for b in buttons.values())
    buttons["first"].click()
    assert window.controller.display_ply == 0
    assert not buttons["first"].isEnabled() and not buttons["previous"].isEnabled()
    buttons["next"].click()
    assert window.controller.display_ply == 1
    buttons["last"].click()
    assert not window.controller.reviewing


def test_engine_move_while_reviewing_keeps_the_view(
    window: MainWindow, engine: ScriptedEngine
) -> None:
    play(window, engine, ("e2e4", "e7e5"))
    c = window.controller
    assert c.human_move("g1f3")
    engine.wait_started()
    c.go_first()
    assert c.display_ply == 0
    engine.release("b8c6")
    wait_until(lambda: c.session.ply == 4)
    process_events()
    assert c.reviewing and c.display_ply == 0  # the reply did not yank the view forward
    assert cell_text(window, 1, 2) == "Nc6"  # but it is in the list
    assert "start position" in window.review_banner.text()
    c.go_live()
    assert window.board.state.legal_moves


def test_undo_shrinks_the_list(window: MainWindow, engine: ScriptedEngine) -> None:
    play(window, engine, ("e2e4", "e7e5"), ("g1f3", "b8c6"))
    assert window.move_list.move_model.rowCount() == 2
    window.undo_button.click()  # takes back the engine's reply and the human move
    assert window.controller.session.ply == 2
    assert window.move_list.move_model.rowCount() == 1
    window.undo_button.click()
    assert window.move_list.move_model.rowCount() == 0


def test_undo_while_reviewing_returns_to_a_valid_view(
    window: MainWindow, engine: ScriptedEngine
) -> None:
    play(window, engine, ("e2e4", "e7e5"), ("g1f3", "b8c6"))
    c = window.controller
    c.set_display_ply(3)
    window.undo_button.click()
    assert c.display_ply <= c.session.ply
    assert c.displayed_position().fen() == c.session.position_at(c.display_ply).fen()


def test_game_starting_with_black_to_move(window: MainWindow, engine: ScriptedEngine) -> None:
    fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
    window.start_game(GameSetup(WHITE, fen))
    engine.wait_started()  # Black (the engine) is to move first
    engine.release("c7c5")
    c = window.controller
    wait_until(lambda: c.session.ply == 1)
    process_events()
    model = window.move_list.move_model
    assert [cell_text(window, 0, col) for col in range(3)] == ["1.", "…", "c5"]
    assert model.ply_for(model.index(0, 1)) is None  # the "…" placeholder is not a move
    assert c.human_move("g1f3")
    engine.wait_started()
    engine.release("b8c6")
    wait_until(lambda: c.session.ply == 3)
    process_events()
    assert [cell_text(window, 1, col) for col in range(3)] == ["2.", "Nf3", "Nc6"]
    click_ply(window, 1)
    assert window.review_banner.text() == "Reviewing 1… c5 — back to game"


def test_new_game_clears_the_list(window: MainWindow, engine: ScriptedEngine) -> None:
    play(window, engine, ("e2e4", "e7e5"))
    window.controller.go_first()
    window.start_game(GameSetup(WHITE))
    assert window.move_list.move_model.rowCount() == 0
    assert not window.controller.reviewing and not window.review_banner.isVisible()


def test_long_lists_follow_the_newest_move_and_scroll_to_reviewed_moves(
    qapp: QApplication,
) -> None:
    view = MoveListView()
    view.resize(300, 200)
    view.show()
    cells = [MoveCell("Nf3" if i % 2 == 0 else "Nf6") for i in range(80)]
    view.move_model.set_moves(cells, WHITE, 1)
    view.show_ply(80, follow=True)
    process_events()
    bar = view.verticalScrollBar()
    assert bar.maximum() > 0 and bar.value() == bar.maximum()
    view.show_ply(1, follow=False)
    process_events()
    assert bar.value() == 0
    first = view.move_model.index(0, 1)
    assert view.move_model.data(first, CURRENT_ROLE) is True
    view.close()


def test_annotations_reach_the_model(qapp: QApplication) -> None:
    view = MoveListView()
    view.move_model.set_moves(
        [MoveCell("e4", quality="best"), MoveCell("e5", pending=True)], WHITE, 1
    )
    model = view.move_model
    assert model.data(model.index(0, 1), QUALITY_ROLE) == "best"
    assert model.data(model.index(0, 2), PENDING_ROLE) is True
    assert model.data(model.index(0, 2), Qt.ItemDataRole.AccessibleTextRole) == (
        "e5 analysis pending"
    )


@pytest.mark.parametrize("kind", NAV_KINDS)
def test_nav_icons_are_painted(qapp: QApplication, kind: str) -> None:
    icon = nav_icon(kind, "#ffffff", "#777777")
    image = icon.pixmap(24, 24).toImage()
    opaque = sum(image.pixelColor(x, y).alpha() > 0 for x in range(24) for y in range(24))
    assert 20 < opaque < 24 * 24 // 2


def test_nav_icon_rejects_unknown_kinds(qapp: QApplication) -> None:
    with pytest.raises(ValueError):
        nav_icon("sideways", "#fff", "#777")
