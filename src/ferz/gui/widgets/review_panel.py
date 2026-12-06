"""Review of the displayed move: classification, played vs best move, loss, depth.

The panel also shows the evaluation of the displayed position with its sign (the narrow
evaluation bar shows only its magnitude).
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPaintEvent
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ferz.gui import theme
from ferz.gui.analysis_view import ReviewText
from ferz.gui.widgets.annotations import QUALITY_SYMBOLS

MAX_ROWS = 4


class QualityBadge(QWidget):
    """Round badge with the classification symbol (the word is always shown next to it)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._quality: str | None = None
        self.setFixedSize(QSize(22, 22))

    def set_quality(self, quality: str | None) -> None:
        self._quality = quality
        self.setVisible(quality is not None)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        if self._quality is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.QUALITY_COLORS[self._quality]))
        p.drawEllipse(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))
        font = QFont(self.font())
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.Bold)
        p.setFont(font)
        p.setPen(QColor("#ffffff"))
        p.drawText(self.rect(), int(Qt.AlignmentFlag.AlignCenter), QUALITY_SYMBOLS[self._quality])
        p.end()


class ReviewPanel(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("review")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.badge = QualityBadge()
        self.title = QLabel()
        self.title.setFont(theme.ui_font(10.5, QFont.Weight.DemiBold))
        self.headline = QLabel()
        self.headline.setFont(theme.ui_font(10.5, QFont.Weight.DemiBold))
        self.evaluation = QLabel()
        self.evaluation.setObjectName("muted")
        top.addWidget(self.badge)
        top.addWidget(self.title)
        top.addWidget(self.headline)
        top.addStretch(1)
        top.addWidget(self.evaluation)
        layout.addLayout(top)
        self.reason = QLabel()
        self.reason.setObjectName("muted")
        self.reason.setWordWrap(True)
        layout.addWidget(self.reason)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(2)
        self.row_labels: list[QLabel] = []
        self.row_values: list[QLabel] = []
        for i in range(MAX_ROWS):
            label, value = QLabel(), QLabel()
            label.setObjectName("faint")
            grid.addWidget(label, i, 0)
            grid.addWidget(value, i, 1)
            self.row_labels.append(label)
            self.row_values.append(value)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        self.note = QLabel()
        self.note.setObjectName("faint")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.set_text(None, "")

    def set_text(self, text: ReviewText | None, evaluation: str) -> None:
        """Show ``text`` (``None``: the start position, nothing to review)."""
        self.evaluation.setText(evaluation)
        if text is None:
            self.badge.set_quality(None)
            self.title.setText("Start position")
            self.headline.setText("")
            self.reason.setText("Moves are rated by ferz's own search as they are played.")
            self.reason.show()
            rows: tuple[tuple[str, str], ...] = ()
            note = ""
        else:
            self.badge.set_quality(text.quality)
            self.title.setText(text.title)
            self.headline.setText(text.headline)
            color = theme.QUALITY_COLORS.get(text.quality or "", theme.COLORS.text_muted)
            self.headline.setStyleSheet(f"color: {color};")
            self.reason.setText(text.reason)
            self.reason.setVisible(bool(text.reason))
            rows = text.rows
            note = text.note
        for i in range(MAX_ROWS):
            visible = i < len(rows)
            self.row_labels[i].setVisible(visible)
            self.row_values[i].setVisible(visible)
            if visible:
                self.row_labels[i].setText(rows[i][0])
                self.row_values[i].setText(rows[i][1])
        self.note.setText(note)
        self.note.setVisible(bool(note))
        summary = " · ".join(
            part
            for part in (
                self.title.text(),
                self.headline.text(),
                self.reason.text(),
                *(f"{a} {b}" for a, b in rows),
                evaluation,
            )
            if part
        )
        self.setAccessibleDescription(summary)
