"""When the window plays which sound (with a recording player: these tests are silent)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from ferz import SearchLimits
from ferz.gui.app import LaunchOptions
from ferz.gui.main_window import MainWindow
from ferz.gui.preferences_store import PreferenceStore
from ferz.gui.settings import AnalysisSettings, AppearanceSettings, GameSetup, Preferences
from ferz.gui.sound import Sound, SoundPlayer
from tests.gui.conftest import process_events, wait_until


class Recorder(SoundPlayer):
    def __init__(self, available: bool = True) -> None:
        super().__init__(platform="test", which=lambda _: "/bin/true" if available else None)
        self.played: list[tuple[Sound, int]] = []

    def play(self, sound: Sound, volume: int) -> bool:
        self.played.append((sound, volume))
        return True


def make_window(appearance: AppearanceSettings | None = None) -> tuple[MainWindow, Recorder]:
    prefs = Preferences(
        appearance=appearance or AppearanceSettings(sound_volume=60),
        analysis=AnalysisSettings(enabled=False),
    )
    PreferenceStore().save(prefs)
    recorder = Recorder()
    w = MainWindow(LaunchOptions(limits=SearchLimits(depth=1)), sound=recorder)
    w.confirmations = False
    return w, recorder


@pytest.fixture
def window(qapp: QApplication) -> Iterator[tuple[MainWindow, Recorder]]:
    w, recorder = make_window()
    yield w, recorder
    w.close()


def test_launch_is_silent_and_moves_sound(window: tuple[MainWindow, Recorder]) -> None:
    w, sounds = window
    assert sounds.played == []
    c = w.controller
    assert c.human_move("e2e4")
    assert sounds.played == [(Sound.MOVE, 60)]
    wait_until(lambda: c.session.ply == 2)  # the engine's reply sounds too
    process_events()
    assert len(sounds.played) == 2


def test_undo_review_and_settings_are_silent(window: tuple[MainWindow, Recorder]) -> None:
    w, sounds = window
    c = w.controller
    assert c.human_move("e2e4")
    wait_until(lambda: c.session.ply == 2)
    process_events()
    sounds.played.clear()
    c.go_first()
    c.go_live()
    c.undo()
    w.apply_preferences(w.current_preferences())
    process_events()
    assert sounds.played == []


def test_new_game_and_resignation(window: tuple[MainWindow, Recorder]) -> None:
    w, sounds = window
    w.controller.new_game(GameSetup(0))
    assert sounds.played == [(Sound.START, 60)]
    w.controller.resign()
    assert sounds.played[-1] == (Sound.END, 60)


def test_checkmate_plays_check_then_end(window: tuple[MainWindow, Recorder]) -> None:
    w, sounds = window
    w.controller.new_game(GameSetup(0, "6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1"))
    sounds.played.clear()
    assert w.controller.human_move("a1a8")
    assert sounds.played == [(Sound.CHECK, 60)]
    wait_until(lambda: len(sounds.played) == 2, timeout=2)
    assert sounds.played[-1] == (Sound.END, 60)


def test_sounds_can_be_switched_off(qapp: QApplication) -> None:
    w, sounds = make_window(AppearanceSettings(sound_enabled=False))
    try:
        assert w.controller.human_move("e2e4")
        w.controller.resign()
        assert sounds.played == []
        on = replace(w.current_preferences().appearance, sound_enabled=True, sound_volume=30)
        w.apply_preferences(replace(w.current_preferences(), appearance=on))
        w.controller.new_game(GameSetup(0))
        assert sounds.played == [(Sound.START, 30)]
    finally:
        w.close()


def test_settings_dialog_sound_tab(qapp: QApplication) -> None:
    from ferz.gui.dialogs.settings_dialog import SettingsDialog

    prefs = Preferences(appearance=AppearanceSettings(sound_volume=40))
    dialog = SettingsDialog(prefs)
    assert dialog.preferences() == prefs
    requested: list[int] = []
    dialog.test_sound_requested.connect(requested.append)
    dialog.sound_volume.setValue(85)
    dialog.test_sound.click()
    assert requested == [85] and dialog.volume_label.text() == "85 %"
    assert dialog.preferences().appearance.sound_volume == 85
    dialog.sound_enabled.setChecked(False)
    assert not dialog.test_sound.isEnabled() and not dialog.sound_volume.isEnabled()
    # Without an audio player the tab says what to install and cannot test.
    missing = SettingsDialog(prefs, sound_problem="No audio player was found.")
    assert not missing.sound_problem.isHidden() and not missing.test_sound.isEnabled()
    assert SettingsDialog(prefs).sound_problem.isHidden()


def test_window_test_button_plays_through_its_player(
    window: tuple[MainWindow, Recorder],
) -> None:
    w, sounds = window
    from PySide6.QtCore import QTimer

    def press_test() -> None:
        dialog = w.settings_dialog
        dialog.sound_volume.setValue(25)
        dialog.test_sound.click()
        dialog.reject()

    QTimer.singleShot(0, press_test)
    w.open_settings()
    assert sounds.played == [(Sound.MOVE, 25)]
