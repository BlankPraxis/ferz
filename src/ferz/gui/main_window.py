"""Top-level application window."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QVBoxLayout,
    QWidget,
)

from ferz import __version__
from ferz.gui.app import LaunchOptions


class MainWindow(QMainWindow):
    """Board column on the left, analysis sidebar on the right."""

    def __init__(self, options: LaunchOptions) -> None:
        super().__init__()
        self.options = options
        self.setWindowTitle("ferz — Chess")
        self.setMinimumSize(QSize(860, 600))
        self.resize(1280, 860)

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(18, 14, 18, 18)
        layout.setSpacing(18)

        self.board_area = QFrame()
        self.board_area.setObjectName("card")
        layout.addWidget(self.board_area, stretch=1)

        sidebar = QFrame()
        sidebar.setObjectName("card")
        sidebar.setFixedWidth(360)
        side_layout = QVBoxLayout(sidebar)
        title = QLabel("Game analysis")
        title.setObjectName("heading")
        version = QLabel(f"ferz {__version__}")
        version.setObjectName("faint")
        side_layout.addWidget(title)
        side_layout.addStretch(1)
        side_layout.addWidget(version, alignment=Qt.AlignmentFlag.AlignRight)
        layout.addWidget(sidebar)

        self.setCentralWidget(central)
