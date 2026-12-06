"""Main window integration: real engine, real board input, sidebar actions."""

from __future__ import annotations

import time
from collections.abc import Iterator

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ferz import BLACK, WHITE, SearchLimits
from ferz.core.constants import SQUARE_NAMES
from ferz.gui.app import LaunchOptions
from ferz.gui.main_window import MainWindow
from ferz.gui.settings import GameSetup
from tests.gui.conftest import process_events, wait_until


@pytest.fixture
def window(qapp: QApplication) -> Iterator[MainWindow]:
    w = MainWindow(LaunchOptions(limits=SearchLimits(depth=2)))
    w.confirmations = False
    w.show()
    process_events()
    yield w
    w.close()


def click_move(window: MainWindow, uci: str) -> None:
    board = window.board
    for name in (uci[:2], uci[2:4]):
        QTest.mouseClick(
            board,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            board.square_center(SQUARE_NAMES.index(name)),
        )


def test_play_moves_with_the_mouse_against_the_engine(window: MainWindow) -> None:
    c = window.controller
    assert c.settings.describe() == "Depth 2"
    assert window.status.text() == "Your move"
    assert window.bottom_panel.name.text() == "You" and window.top_panel.name.text() == "ferz"
    click_move(window, "e2e4")
    assert c.session.ply == 1
    assert window.status.text() == "ferz is thinking…"
    assert not window.board.state.legal_moves
    wait_until(lambda: c.session.ply == 2)
    process_events()
    assert window.status.text() == "Your move"
    assert window.board.state.legal_moves
    assert window.undo_button.isEnabled()
    window.undo_button.click()
    assert c.session.ply == 0 and not window.undo_button.isEnabled()


def test_playing_black_flips_the_board_and_the_engine_opens(window: MainWindow) -> None:
    window.start_game(GameSetup(BLACK))
    assert window.board.flipped
    assert window.bottom_panel.name.text() == "You"
    assert window.bottom_panel.detail.text() == "Black"
    wait_until(lambda: window.controller.session.ply == 1)


def test_flip_swaps_the_player_panels(window: MainWindow) -> None:
    window.flip_button.click()
    assert window.board.flipped
    assert window.top_panel.name.text() == "You" and window.bottom_panel.name.text() == "ferz"
    QTest.keyClick(window, Qt.Key.Key_F)
    assert not window.board.flipped


def test_resign_and_game_over_state(window: MainWindow) -> None:
    window.resign_button.click()
    assert "Black wins" in window.status.text() and "resignation" in window.status.text()
    assert not window.resign_button.isEnabled()
    assert not window.board.state.legal_moves


def test_checkmate_by_mouse(window: MainWindow) -> None:
    window.start_game(GameSetup(WHITE, "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"))
    click_move(window, "d1d8")
    assert window.status.text() == "White wins — checkmate"
    assert window.board.state.check_square == SQUARE_NAMES.index("g8")


def test_claim_draw_button_follows_availability(window: MainWindow) -> None:
    window.start_game(GameSetup(WHITE, "4k3/8/8/8/8/8/R7/4K3 b - - 100 80"))
    # Black (engine) moves first here; afterwards White may claim the fifty-move rule.
    wait_until(lambda: window.controller.session.ply >= 1 or not window.controller.thinking)
    process_events()
    if window.controller.session.is_active:
        assert window.draw_button.isEnabled()
        window.draw_button.click()
    assert window.controller.session.result is not None


def test_invalid_fen_is_reported_without_changing_the_game(window: MainWindow) -> None:
    game_id = window.controller.session.game_id
    window.start_game(GameSetup(WHITE, "8/8/8/8/8/8/8/8 w - - 0 1"))
    assert window.controller.session.game_id == game_id


def test_closing_during_a_long_search_is_quick(qapp: QApplication) -> None:
    w = MainWindow(LaunchOptions(player_color=BLACK, limits=SearchLimits(movetime=60_000)))
    w.confirmations = False
    w.show()
    wait_until(lambda: w.controller.thinking)
    time.sleep(0.2)
    start = time.perf_counter()
    w.close()
    assert time.perf_counter() - start < 1.5


def test_ui_stays_responsive_while_the_engine_thinks(qapp: QApplication) -> None:
    """The event loop keeps turning during a search (measured, not just assumed)."""
    w = MainWindow(LaunchOptions(player_color=BLACK, limits=SearchLimits(movetime=1500)))
    w.confirmations = False
    w.show()
    wait_until(lambda: w.controller.thinking)
    process_events(0.3)  # first paint of the whole window is not part of the measurement
    gaps: list[float] = []
    last = time.perf_counter()
    end = last + 1.0
    while time.perf_counter() < end:
        process_events()
        now = time.perf_counter()
        gaps.append(now - last)
        last = now
    w.close()
    # With the search on the worker thread, the GUI thread is never blocked for long. The GIL
    # switch interval is 5 ms; allow generous slack for a loaded CI machine.
    assert max(gaps) < 0.25, max(gaps)


def test_moves_can_be_typed(window: MainWindow) -> None:
    c = window.controller
    assert window.type_move_action.isEnabled()
    assert "not a legal move" in window.play_typed_move("e5")
    assert c.session.ply == 0  # a refused move changes nothing
    assert window.play_typed_move("Nf3") == ""
    assert c.session.ply == 1 and c.session.records[0].san == "Nf3"
    assert not window.type_move_action.isEnabled()  # the engine is thinking
    assert window.play_typed_move("e4") == "It is not your move."
    wait_until(lambda: c.session.ply == 2)
    process_events()
    assert window.type_move_action.isEnabled()
    assert "Last move" in window.board.accessibleDescription()
    c.go_first()
    assert "End" in window.play_typed_move("e4")  # reviewing: the live game is untouched
    assert c.session.ply == 2
