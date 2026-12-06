"""Process-level setup of the desktop application and its entry point :func:`run_gui`."""

from __future__ import annotations

import os
import sys
from collections.abc import MutableMapping
from dataclasses import dataclass

from ferz.search.limits import SearchLimits

APP_NAME = "ferz"
ORGANIZATION = "ferz"

WSLG_RUNTIME_DIR = "/mnt/wslg/runtime-dir"


@dataclass(frozen=True, slots=True)
class LaunchOptions:
    """Command-line overrides for the first game (``ferz gui --color ... --depth ...``)."""

    fen: str | None = None
    player_color: int | None = None  # WHITE / BLACK; None = use the saved preference
    random_color: bool = False
    limits: SearchLimits | None = None  # None = use the saved engine settings


def prepare_qt_environment(
    environ: MutableMapping[str, str] | None = None,
    platform: str = sys.platform,
    wslg_runtime_dir: str = WSLG_RUNTIME_DIR,
) -> str | None:
    """Make Qt find the WSLg Wayland compositor. Returns the socket path if it changed anything.

    Under WSLg ``WAYLAND_DISPLAY=wayland-0`` is set, but the socket lives in
    ``/mnt/wslg/runtime-dir`` while ``XDG_RUNTIME_DIR`` often points at ``/run/user/<uid>``, so
    Qt's Wayland plugin fails ("Failed to create wl_display") and Qt falls back to X11, which needs
    ``libxcb-cursor0`` (not installed by default on Ubuntu). Pointing ``WAYLAND_DISPLAY`` at the
    absolute socket path fixes this for this process only. Nothing is changed when the user chose
    a platform (``QT_QPA_PLATFORM``) or when the socket is where Qt expects it.
    """
    env = os.environ if environ is None else environ
    if platform != "linux" or env.get("QT_QPA_PLATFORM"):
        return None
    display = env.get("WAYLAND_DISPLAY", "")
    if not display or os.path.isabs(display):
        return None
    runtime_dir = env.get("XDG_RUNTIME_DIR", "")
    if runtime_dir and os.path.exists(os.path.join(runtime_dir, display)):
        return None
    socket = os.path.join(wslg_runtime_dir, display)
    if not os.path.exists(socket):
        return None
    env["WAYLAND_DISPLAY"] = socket
    return socket


def load_qt() -> str:
    """Import the Qt modules the GUI needs; return the Qt version.

    Raises ``ImportError`` (with ``name`` starting with ``PySide6``) when the optional ``gui`` extra
    is missing or Qt's shared libraries cannot be loaded.
    """
    from PySide6.QtCore import qVersion

    return str(qVersion())


def create_application(argv: list[str] | None = None) -> object:
    """Create (or return the existing) ``QApplication`` with ferz's name, font and style."""
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtWidgets import QApplication

    from ferz.gui import theme
    from ferz.gui.assets import icon_path

    existing = QApplication.instance()
    if isinstance(existing, QApplication):
        return existing
    QGuiApplication.setApplicationName(APP_NAME)
    QGuiApplication.setOrganizationName(ORGANIZATION)
    QGuiApplication.setApplicationDisplayName("ferz")
    QGuiApplication.setDesktopFileName("ferz")
    app = QApplication(argv if argv is not None else sys.argv[:1])
    app.setStyle("Fusion")  # identical widget metrics on every platform; colours from theme
    app.setFont(theme.ui_font())
    app.setStyleSheet(theme.style_sheet())
    app.setWindowIcon(QIcon(str(icon_path("ferz.svg"))))
    return app


def run_gui(options: LaunchOptions | None = None) -> int:
    """Start the application and block until the main window is closed."""
    prepare_qt_environment()
    from PySide6.QtWidgets import QApplication

    from ferz.gui.main_window import MainWindow

    # Hand the GIL back to the GUI thread after 1 ms instead of 5 ms while the engine thread
    # searches: animations get several times more frames and engine replies are not slower
    # (measured in docs/BENCHMARKS.md, decision D24). Only the GUI process is affected.
    sys.setswitchinterval(0.001)
    app = create_application()
    assert isinstance(app, QApplication)
    window = MainWindow(options or LaunchOptions())
    window.show()
    return int(app.exec())
