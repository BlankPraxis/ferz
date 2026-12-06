"""Game-over dialog: result, reason and what to do next."""

from __future__ import annotations

import enum

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ferz.gui import theme
from ferz.gui.session import GameResult


class GameOverChoice(enum.Enum):
    REVIEW = "review"
    NEW_GAME = "new"
    RESTART = "restart"


class GameOverDialog(QDialog):
    def __init__(self, result: GameResult, human_color: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Game over")
        self.setModal(True)
        self.setMinimumWidth(360)
        self.choice = GameOverChoice.REVIEW
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 20)
        layout.setSpacing(6)

        if result.winner is None:
            title = "Draw"
        elif result.winner == human_color:
            title = "You won"
        else:
            title = "ferz won"
        heading = QLabel(title)
        heading.setFont(theme.ui_font(20, QFont.Weight.Bold))
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        score = QLabel(result.score)
        score.setFont(theme.ui_font(14, QFont.Weight.DemiBold))
        score.setAlignment(Qt.AlignmentFlag.AlignCenter)
        reason = QLabel(f"{result.headline} by {result.reason.value}")
        if result.winner is None:
            reason.setText(f"Draw by {result.reason.value}")
        reason.setObjectName("muted")
        reason.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for widget in (heading, score, reason):
            layout.addWidget(widget)
        layout.addSpacing(14)

        buttons = QHBoxLayout()
        review = QPushButton("Review game")
        restart = QPushButton("Rematch")
        restart.setToolTip("Same start position and colours")
        new_game = QPushButton("New game")
        new_game.setObjectName("primary")
        for button, choice in (
            (review, GameOverChoice.REVIEW),
            (restart, GameOverChoice.RESTART),
            (new_game, GameOverChoice.NEW_GAME),
        ):
            button.clicked.connect(lambda _=False, c=choice: self._choose(c))
            buttons.addWidget(button)
        layout.addLayout(buttons)
        new_game.setDefault(True)

    def _choose(self, choice: GameOverChoice) -> None:
        self.choice = choice
        self.accept()
