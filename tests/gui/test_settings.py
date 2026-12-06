"""Settings: persistence, the dialog, applying changes to a running game, and game clocks."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from dataclasses import replace

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QDialogButtonBox

from ferz import BLACK, WHITE, Position, SearchConfig, SearchLimits, SearchResult
from ferz.gui import theme
from ferz.gui.app import LaunchOptions
from ferz.gui.clock import GameClock
from ferz.gui.controller import GameController
from ferz.gui.dialogs.settings_dialog import SettingsDialog
from ferz.gui.main_window import MainWindow
from ferz.gui.preferences_store import KEY, PreferenceStore
from ferz.gui.runner import Priority
from ferz.gui.session import EndReason
from ferz.gui.settings import (
    BOARD_THEME_KEYS,
    AnalysisSettings,
    AppearanceSettings,
    EngineSettings,
    GameSetup,
    MoveAnimation,
    Orientation,
    Preferences,
    SearchMode,
    TimeControl,
)
from tests.gui.conftest import process_events, wait_until
from tests.gui.test_controller import FAST, ScriptedEngine

OFF = AnalysisSettings(enabled=False)
CLOCK = replace(FAST, mode=SearchMode.CLOCK, time_control=TimeControl(60, 1))


class RecordingEngine(ScriptedEngine):
    """Scripted engine that logs when searches and maintenance calls happen."""

    def __init__(self) -> None:
        super().__init__()
        self.events: list[str] = []
        self.lock = threading.Lock()

    def log(self, event: str) -> None:
        with self.lock:
            self.events.append(event)

    def search(
        self, position: Position, limits: SearchLimits | None = None, **kw: object
    ) -> SearchResult:
        self.log("search-start")
        try:
            return super().search(position, limits, **kw)  # type: ignore[arg-type]
        finally:
            self.log("search-end")

    def set_hash_size(self, size: int) -> None:
        self.log(f"hash {size}")

    def set_config(self, config: SearchConfig) -> None:
        self.log(f"config null_move={config.null_move}")

    def clear_hash(self) -> None:
        self.log("clear")


class FakeTime:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def engine() -> RecordingEngine:
    return RecordingEngine()


@pytest.fixture
def controller(qapp: QApplication, engine: RecordingEngine) -> Iterator[GameController]:
    c = GameController(FAST, analysis=OFF)
    c._engine = engine  # type: ignore[assignment]
    c.new_game(GameSetup(WHITE))
    yield c
    c.shutdown()


def store() -> PreferenceStore:
    return PreferenceStore()  # in the per-test temporary directory (conftest)


# ------------------------------------------------------------------------------ persistence


def test_store_round_trip_and_location(tmp_path_factory: pytest.TempPathFactory) -> None:
    s = store()
    assert s.location.endswith("ferz.ini") and "qsettings" in s.location
    assert s.load() == (Preferences(), [])
    prefs = Preferences(appearance=AppearanceSettings(board_theme="slate"))
    assert s.save(prefs)
    assert PreferenceStore().load() == (prefs, [])


def test_corrupted_store_gives_defaults_and_warnings() -> None:
    settings = QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, "ferz", "ferz")
    settings.setValue(KEY, "{definitely not json")
    settings.sync()
    prefs, warnings = store().load()
    assert prefs == Preferences() and warnings


def test_preferences_survive_a_restart(qapp: QApplication) -> None:
    first = MainWindow(LaunchOptions())
    first.confirmations = False
    custom = Preferences(
        AppearanceSettings("walnut", show_coordinates=False, orientation=Orientation.WHITE),
        EngineSettings(mode=SearchMode.MOVETIME, movetime_ms=700, hash_mb=8),
        AnalysisSettings(enabled=False, depth=4, show_eval_bar=False),
    )
    first.apply_preferences(custom)
    first.close()
    second = MainWindow(LaunchOptions(player_color=BLACK))
    second.confirmations = False
    try:
        assert second.preferences == custom
        assert second.controller.settings == custom.engine
        assert second.controller.analysis_settings == custom.analysis
        assert not second.board.show_coordinates
        assert second.board._board_theme is theme.BOARD_THEMES["walnut"]
        assert not second.board.flipped  # White at the bottom although playing Black
        assert second.eval_bar.isHidden()
    finally:
        second.close()


def test_command_line_limits_apply_to_this_run_only(qapp: QApplication) -> None:
    store().save(Preferences(engine=EngineSettings(depth=7)))
    w = MainWindow(LaunchOptions(limits=SearchLimits(depth=2)))
    w.confirmations = False
    try:
        assert w.controller.settings.depth == 2
        assert w.preferences.engine.depth == 7
        assert store().load()[0].engine.depth == 7
    finally:
        w.close()


def test_invalid_saved_settings_are_reported_at_startup(qapp: QApplication) -> None:
    settings = QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, "ferz", "ferz")
    settings.setValue(KEY, '{"schema": 1, "engine": {"depth": 0}}')
    settings.sync()
    w = MainWindow(LaunchOptions())
    w.confirmations = False
    try:
        assert w.settings_warnings and w.controller.settings.depth == EngineSettings().depth
    finally:
        w.close()


def test_board_theme_keys_match_the_themes() -> None:
    assert set(BOARD_THEME_KEYS) == set(theme.BOARD_THEMES)


# ---------------------------------------------------------------------------------- dialog


def test_dialog_shows_and_returns_the_preferences(qapp: QApplication) -> None:
    custom = Preferences(
        AppearanceSettings(
            "slate", False, True, False, True, Orientation.WHITE, MoveAnimation.SLOW
        ),
        EngineSettings(
            mode=SearchMode.CLOCK,
            nodes=12_000,
            hash_mb=64,
            move_overhead_ms=100,
            time_control=TimeControl(900, 10, 40),
            features=replace(SearchConfig(), futility=False),
        ),
        AnalysisSettings(True, 5, False, True, False),
    )
    dialog = SettingsDialog(custom)
    assert dialog.preferences() == custom
    dialog.set_preferences(Preferences())
    assert dialog.preferences() == Preferences()


def test_restore_defaults_apply_and_presets(qapp: QApplication) -> None:
    custom = Preferences(engine=EngineSettings(mode=SearchMode.NODES, nodes=999))
    dialog = SettingsDialog(custom)
    received: list[Preferences] = []
    dialog.applied.connect(received.append)
    dialog.preset_buttons["Deep"].click()
    assert dialog.preferences().engine.mode is SearchMode.MOVETIME
    assert dialog.preferences().engine.movetime_ms == 3000
    dialog.buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults).click()
    assert dialog.preferences() == Preferences() and not received  # not applied yet
    dialog.buttons.button(QDialogButtonBox.StandardButton.Apply).click()
    assert received == [Preferences()]


def test_large_hash_needs_confirmation(qapp: QApplication) -> None:
    answers: list[int] = []

    def decline(size: int) -> bool:
        answers.append(size)
        return False

    dialog = SettingsDialog(Preferences(), confirm_hash=decline)
    received: list[Preferences] = []
    dialog.applied.connect(received.append)
    dialog.hash.setValue(2048)
    assert not dialog.hash_warning.isHidden()
    assert not dialog.apply() and not received and answers == [2048]
    dialog.hash.setValue(256)
    assert dialog.hash_warning.isHidden()
    assert dialog.apply() and received[-1].engine.hash_mb == 256


def test_clear_hash_runs_on_the_engine_thread(
    controller: GameController, engine: RecordingEngine
) -> None:
    dialog = SettingsDialog(Preferences())
    dialog.clear_hash_requested.connect(controller.clear_hash)
    dialog.clear_hash.click()
    wait_until(lambda: "clear" in engine.events)


# ------------------------------------------------------------------ applying during a game


def test_hash_and_features_change_only_between_searches(
    controller: GameController, engine: RecordingEngine
) -> None:
    assert controller.human_move("e2e4")
    engine.wait_started()
    changed = replace(FAST, hash_mb=8, features=replace(SearchConfig(), null_move=False))
    assert controller.apply_engine_settings(changed) is False
    process_events(0.2)
    assert engine.events == ["search-start"]  # nothing touched the engine mid-search
    engine.release("e7e5")
    wait_until(lambda: len(engine.events) >= 4)
    assert engine.events[:2] == ["search-start", "search-end"]
    assert set(engine.events[2:4]) == {"hash 8", "config null_move=False"}


def test_new_limits_restart_a_running_search(
    controller: GameController, engine: RecordingEngine
) -> None:
    assert controller.human_move("e2e4")
    engine.wait_started()
    controller.apply_engine_settings(replace(FAST, depth=3))
    engine.wait_started()  # the restarted search
    assert engine.limits[-1] == SearchLimits(depth=3)
    engine.release("e7e5")
    wait_until(lambda: controller.session.ply == 2)


def test_appearance_and_display_apply_immediately(qapp: QApplication) -> None:
    w = MainWindow(LaunchOptions())
    w.confirmations = False
    try:
        game_id = w.controller.session.game_id
        prefs = replace(
            w.current_preferences(),
            appearance=AppearanceSettings(
                "slate", False, False, False, False, Orientation.PLAYER, MoveAnimation.OFF
            ),
            analysis=AnalysisSettings(show_eval_bar=False, show_ratings=False),
        )
        assert w.apply_preferences(prefs) == "Applied and saved."
        board = w.board
        assert not (board.show_coordinates or board.show_legal_moves)
        assert not (board.highlight_last_move or board.highlight_check)
        assert board.animation_ms == 0
        assert w.eval_bar.isHidden() and w.review_panel.isHidden()
        assert w.controller.session.game_id == game_id  # the game was not reset
    finally:
        w.close()


def test_hidden_ratings_hide_badges(qapp: QApplication) -> None:
    from ferz.analysis import Classification, MoveAnalysis, Score
    from ferz.gui.main_window import move_cell
    from ferz.gui.session import AnalysisState, MoveRecord

    record = MoveRecord(1, WHITE, 1, "e2e4", "e4", 12, 28)
    record.analysis = MoveAnalysis(
        WHITE, "e2e4", "e4", "e2e4", "e4", Score(30), Score(30), 0,
        Classification.BEST, 6, "the engine's choice", Score(30),
    )  # fmt: skip
    record.analysis_state = AnalysisState.COMPLETE
    assert move_cell(record).quality == "best"
    assert move_cell(record, show_ratings=False).quality is None


# ---------------------------------------------------------------------------------- clocks


def clock_game(c: GameController, control: TimeControl) -> FakeTime:
    """Switch ``c`` to a clock game driven by a fake time source."""
    c.apply_engine_settings(replace(FAST, mode=SearchMode.CLOCK, time_control=control))
    c.new_game(GameSetup(WHITE))
    now = FakeTime()
    assert c.clock is not None
    c.clock = GameClock(control, now)
    c.clock.start(c.session.side_to_move)
    return now


def test_clock_game_passes_the_clocks_to_the_engine(
    controller: GameController, engine: RecordingEngine
) -> None:
    now = clock_game(controller, TimeControl(60, 1, 40))
    now.t += 5
    assert controller.human_move("e2e4")
    engine.wait_started()
    assert engine.limits[-1] == SearchLimits(
        wtime=56_000, btime=60_000, winc=1000, binc=1000, movestogo=40
    )
    now.t += 3
    engine.release("e7e5")
    wait_until(lambda: controller.session.ply == 2)
    clock = controller.clock
    assert clock is not None and clock.running == WHITE
    assert clock.remaining(BLACK) == pytest.approx(58)


def test_human_loses_on_time(controller: GameController, engine: RecordingEngine) -> None:
    now = clock_game(controller, TimeControl(10, 0))
    results: list[object] = []
    controller.game_over.connect(results.append)
    now.t += 10.5
    wait_until(lambda: controller.session.result is not None)
    assert controller.session.result is not None
    assert controller.session.result.reason is EndReason.TIMEOUT
    assert controller.session.result.winner == BLACK and results


def test_engine_flag_fall_drops_its_late_move(
    controller: GameController, engine: RecordingEngine
) -> None:
    now = clock_game(controller, TimeControl(10, 0))
    assert controller.human_move("e2e4")
    engine.wait_started()
    now.t += 11
    wait_until(lambda: controller.session.result is not None)
    assert controller.session.result is not None and controller.session.result.winner == WHITE
    engine.release("e7e5")  # arrives after the flag fell
    process_events(0.3)
    assert controller.session.ply == 1


def test_timeout_against_bare_king_is_a_draw(controller: GameController) -> None:
    controller.apply_engine_settings(replace(FAST, mode=SearchMode.CLOCK))
    controller.new_game(GameSetup(WHITE, "4k3/8/8/8/8/8/8/R3K3 w - - 0 1"))
    now = FakeTime()
    controller.clock = GameClock(TimeControl(10, 0), now)
    controller.clock.start(WHITE)
    now.t += 11
    wait_until(lambda: controller.session.result is not None)
    assert controller.session.result is not None
    assert controller.session.result.reason is EndReason.TIMEOUT_VS_INSUFFICIENT


def test_clock_change_during_a_game_waits_for_the_next_game(
    controller: GameController, engine: RecordingEngine
) -> None:
    assert controller.human_move("e2e4")
    engine.wait_started()
    engine.release("e7e5")
    wait_until(lambda: controller.session.ply == 2)
    assert controller.apply_engine_settings(CLOCK) is True
    assert controller.clock is None and not controller.settings.uses_clock
    assert controller.next_game_settings == CLOCK
    controller.new_game(GameSetup(WHITE))
    assert controller.settings == CLOCK and controller.clock is not None
    assert controller.next_game_settings is None


def test_clock_change_before_the_first_move_applies_at_once(controller: GameController) -> None:
    assert controller.apply_engine_settings(CLOCK) is False
    assert controller.clock is not None and controller.clock.running == WHITE
    assert controller.apply_engine_settings(FAST) is False
    assert controller.clock is None


def test_undo_restores_the_clocks(controller: GameController, engine: RecordingEngine) -> None:
    now = clock_game(controller, TimeControl(60, 0))
    now.t += 4
    assert controller.human_move("e2e4")
    engine.wait_started()
    now.t += 2
    engine.release("e7e5")
    wait_until(lambda: controller.session.ply == 2)
    now.t += 10
    controller.undo()
    clock = controller.clock
    assert clock is not None
    assert clock.remaining(WHITE) == pytest.approx(56) and clock.remaining(BLACK) == 60
    assert clock.running == WHITE


def test_window_shows_both_clocks(qapp: QApplication) -> None:
    store().save(Preferences(engine=CLOCK, analysis=OFF))
    w = MainWindow(LaunchOptions())
    w.confirmations = False
    w.show()
    try:
        process_events(0.15)
        human, engine_panel = w._panels()
        assert human.clock.isVisible() and engine_panel.clock.isVisible()
        assert human.clock.text() in ("1:00", "0:59") and engine_panel.clock.text() == "1:00"
        assert human.clock.property("running") is True
        start = time.monotonic()
        wait_until(lambda: human.clock.text() == "0:59", timeout=3)
        assert time.monotonic() - start < 2.5
    finally:
        w.close()


@pytest.mark.parametrize("clock", [False, True])
def test_move_animation_holds_engine_work_back(qapp: QApplication, clock: bool) -> None:
    store().save(Preferences(engine=CLOCK if clock else FAST, analysis=OFF))
    w = MainWindow(LaunchOptions())
    w.confirmations = False
    w.show()
    try:
        process_events(0.05)
        runner = w.controller.runner
        assert runner.settle_s == pytest.approx(0.22)  # normal speed (180 ms) plus margin
        calls: list[tuple[float, Priority]] = []

        def record(seconds: float, priority: Priority = Priority.GAMEPLAY) -> None:
            calls.append((seconds, priority))

        runner.defer_starts = record  # type: ignore[method-assign]
        assert w.controller.human_move("e2e4")
        assert w.board.animating
        # With a clock the engine's time runs, so only analysis may wait for the slide.
        assert calls == [(0.18, Priority.ANALYSIS if clock else Priority.GAMEPLAY)]
    finally:
        w.close()


def test_no_animation_means_no_pause(qapp: QApplication) -> None:
    off = AppearanceSettings(move_animation=MoveAnimation.OFF)
    store().save(Preferences(appearance=off, engine=FAST, analysis=OFF))
    w = MainWindow(LaunchOptions())
    w.show()
    try:
        assert w.controller.runner.settle_s == 0
        assert w.controller.human_move("e2e4")
        assert not w.board.animating
    finally:
        w.close()
