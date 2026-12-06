"""Fixtures for GUI tests. They run on Qt's offscreen platform, so no display is needed.

Every test module in this directory starts with ``pytest.importorskip("PySide6")`` so that a
core-only development install (``pip install -e ".[dev]"``) reports these tests as skipped.
Set ``FERZ_GUI_TEST_PLATFORM`` (e.g. ``wayland``) to watch them run on a real display.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterator
from importlib.util import find_spec

import pytest

if find_spec("PySide6") is not None:
    os.environ["QT_QPA_PLATFORM"] = os.environ.get("FERZ_GUI_TEST_PLATFORM", "offscreen")

    from PySide6.QtCore import QCoreApplication, QEventLoop, QSettings
    from PySide6.QtWidgets import QApplication

    @pytest.fixture(scope="session")
    def qapp() -> QApplication:
        from ferz.gui.app import create_application

        app = create_application(["ferz-tests"])
        assert isinstance(app, QApplication)
        return app

    @pytest.fixture(autouse=True)
    def isolated_settings(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
        """Never read or write the developer's real preferences during tests."""
        path = tmp_path_factory.mktemp("qsettings")
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        for scope in (QSettings.Scope.UserScope, QSettings.Scope.SystemScope):
            QSettings.setPath(QSettings.Format.IniFormat, scope, str(path))
        yield

    @pytest.fixture(autouse=True)
    def silent_sound(monkeypatch: pytest.MonkeyPatch) -> None:
        """Windows built without an explicit player get one that finds no audio player."""
        from ferz.gui import main_window
        from ferz.gui.sound import SoundPlayer

        monkeypatch.setattr(
            main_window, "SoundPlayer", lambda: SoundPlayer(platform="test", which=lambda _: None)
        )

    def process_events(duration: float = 0.0) -> None:
        """Run the Qt event loop for ``duration`` seconds (at least one pass)."""
        end = time.monotonic() + duration
        while True:
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 20)
            if time.monotonic() >= end:
                return
            time.sleep(0.005)

    def wait_until(predicate: Callable[[], bool], timeout: float = 10.0) -> None:
        """Process events until ``predicate()`` is true; fail the test after ``timeout``."""
        end = time.monotonic() + timeout
        while not predicate():
            if time.monotonic() > end:
                raise AssertionError(f"condition not met within {timeout} s")
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 20)
            time.sleep(0.002)
