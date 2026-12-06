"""Top-level application window."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QVBoxLayout,
    QWidget,
)

from ferz import Position, __version__
from ferz.core.move import move_from, move_to
from ferz.gui.app import LaunchOptions
from ferz.gui.widgets.board import BoardState, BoardWidget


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

        # Phase 10: the board plays both sides locally; Phase 11 replaces this with the
        # game controller (human vs engine).
        self.position = Position.from_fen(options.fen) if options.fen else Position.starting()
        self.board = BoardWidget()
        self.board.move_requested.connect(self._play)
        layout.addWidget(self.board, stretch=1)
        flip = QShortcut(QKeySequence("F"), self)
        flip.activated.connect(self._flip)
        self._refresh()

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

    def _play(self, uci: str) -> None:
        self.position.push_uci(uci)
        self._refresh()

    def _flip(self) -> None:
        self.board.set_flipped(not self.board.flipped)

    def _refresh(self) -> None:
        stack = self.position.move_stack
        last = (move_from(stack[-1]), move_to(stack[-1])) if stack else None
        interactive = self.position.outcome() is None
        self.board.set_state(
            BoardState.from_position(self.position, interactive=interactive, last_move=last)
        )
