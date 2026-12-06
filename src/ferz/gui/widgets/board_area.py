"""The board column: player strips, evaluation bar and board, sized together.

The board is the largest square whose side is a multiple of 8 pixels that fits between the two
player strips; the strips take the board's width and the evaluation bar its height, so everything
stays aligned at any window size.
"""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QWidget

from ferz.gui.widgets.board import BoardWidget

GAP = 8
BAR_WIDTH = 26
BAR_GAP = 10
MIN_BOARD = 256


class BoardArea(QWidget):
    def __init__(
        self,
        board: BoardWidget,
        top: QWidget,
        bottom: QWidget,
        eval_bar: QWidget | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.board = board
        self.top = top
        self.bottom = bottom
        self.eval_bar = eval_bar
        for child in (board, top, bottom, eval_bar):
            if child is not None:
                child.setParent(self)

    def _panel_height(self) -> int:
        return max(self.top.sizeHint().height(), self.bottom.sizeHint().height(), 48)

    def _bar_visible(self) -> bool:
        return self.eval_bar is not None and not self.eval_bar.isHidden()

    def relayout(self) -> None:
        width, height = self.width(), self.height()
        panel = self._panel_height()
        bar = BAR_WIDTH + BAR_GAP if self._bar_visible() else 0
        side = min(width - bar, height - 2 * (panel + GAP))
        side = max(side - side % 8, MIN_BOARD)
        x = (width - (bar + side)) // 2 + bar
        y = max((height - (side + 2 * (panel + GAP))) // 2, 0)
        self.top.setGeometry(x, y, side, panel)
        self.board.setGeometry(x, y + panel + GAP, side, side)
        self.bottom.setGeometry(x, y + panel + GAP + side + GAP, side, panel)
        if self.eval_bar is not None:
            self.eval_bar.setGeometry(x - bar, y + panel + GAP, BAR_WIDTH, side)

    def resizeEvent(self, event: QResizeEvent) -> None:
        self.relayout()
        super().resizeEvent(event)

    def minimumSizeHint(self) -> QSize:
        panel = self._panel_height()
        bar = BAR_WIDTH + BAR_GAP if self.eval_bar is not None else 0
        return QSize(MIN_BOARD + bar, MIN_BOARD + 2 * (panel + GAP))

    def sizeHint(self) -> QSize:
        return QSize(820, 820)
