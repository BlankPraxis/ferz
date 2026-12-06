"""Application bootstrap: the window opens on the offscreen platform."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from ferz.gui.app import LaunchOptions
from ferz.gui.main_window import MainWindow
from tests.gui.conftest import process_events


def test_main_window_opens(qapp: QApplication) -> None:
    window = MainWindow(LaunchOptions())
    window.show()
    process_events()
    assert window.isVisible()
    assert "ferz" in window.windowTitle()
    assert qapp.applicationName() == "ferz"
    assert not qapp.windowIcon().isNull()
    window.close()
