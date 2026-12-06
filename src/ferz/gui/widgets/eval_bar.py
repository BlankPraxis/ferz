"""Vertical evaluation bar beside the board (White's share from :func:`white_share`).

White's part is on White's side of the board: at the bottom normally, at the top when the
board is flipped. The numeric score is written at the end of the side that is better.
"""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from ferz.gui import theme
from ferz.gui.analysis_view import white_share
from ferz.gui.controller import EvalView


class EvalBar(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._view = EvalView()
        self._flipped = False
        self._share = 0.5  # shown (animated) White share
        self._target = 0.5
        self._animation = QVariantAnimation(self)
        self._animation.setDuration(280)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.valueChanged.connect(self._on_frame)
        self.setAccessibleName("Evaluation bar")

    # ------------------------------------------------------------------ state

    @property
    def view(self) -> EvalView:
        return self._view

    @property
    def target_share(self) -> float:
        return self._target

    def label(self) -> str:
        view = self._view
        if view.result is not None:
            return view.result
        if view.score is not None:
            return view.score.format()
        return "…" if view.pending else "-"

    def set_view(self, view: EvalView, animate: bool = True) -> None:
        if view == self._view:
            return
        self._view = view
        if view.result is not None:
            target = 0.5 if view.result == "½-½" else (1.0 if view.result == "1-0" else 0.0)
        elif view.score is not None:
            target = white_share(view.score)
        else:
            target = self._target  # unknown: keep the bar where it is, dimmed
        self.setToolTip(self._tooltip())
        self.setAccessibleDescription(self._tooltip())
        if target != self._target:
            self._target = target
            self._animation.stop()
            if animate and self.isVisible():
                self._animation.setStartValue(self._share)
                self._animation.setEndValue(target)
                self._animation.start()
            else:
                self._share = target
        self.update()

    def set_flipped(self, flipped: bool) -> None:
        if flipped != self._flipped:
            self._flipped = flipped
            self.update()

    def _tooltip(self) -> str:
        view = self._view
        if view.result is not None:
            return f"Game over: {view.result}"
        if view.score is None:
            return "Evaluating…" if view.pending else "No evaluation for this position"
        source = "current search" if view.live else "search"
        return f"{view.score.format()} (White's view; {source} depth {view.depth})"

    def _on_frame(self, value: object) -> None:
        self._share = float(value)  # type: ignore[arg-type]
        self.update()

    # ------------------------------------------------------------------ painting

    def paintEvent(self, event: QPaintEvent) -> None:
        c = theme.COLORS
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        known = self._view.score is not None or self._view.result is not None
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c.eval_black))
        p.drawRoundedRect(rect, 4, 4)
        white_h = rect.height() * self._share
        if self._flipped:
            white = QRectF(rect.left(), rect.top(), rect.width(), white_h)
        else:
            white = QRectF(rect.left(), rect.bottom() - white_h, rect.width(), white_h)
        p.save()
        p.setClipRect(white)
        p.setBrush(QColor(c.eval_white))
        p.drawRoundedRect(rect, 4, 4)
        p.restore()
        if not known:  # dim the stale proportion while nothing is known for this position
            p.setBrush(QColor(30, 31, 34, 150))
            p.drawRoundedRect(rect, 4, 4)
        # Midline: the balanced point.
        p.setPen(QPen(QColor(c.accent), 1.0))
        mid = rect.center().y()
        p.drawLine(int(rect.left()), int(mid), int(rect.right()), int(mid))

        font = QFont(self.font())
        font.setPixelSize(10)
        font.setWeight(QFont.Weight.Bold)
        p.setFont(font)
        white_better = self._share >= 0.5
        at_bottom = white_better != self._flipped
        box = QRectF(rect.left(), rect.top() + 4, rect.width(), 16)
        if at_bottom:
            box.moveBottom(rect.bottom() - 4)
        if known:
            p.setPen(QColor(c.eval_black if white_better else c.eval_white))
        else:
            p.setPen(QColor(c.text_muted))
        p.drawText(box, int(Qt.AlignmentFlag.AlignCenter), _compact(self.label()))
        p.end()


def _compact(text: str) -> str:
    """Bar label: the side is shown by where the label sits, so the sign is dropped; values of
    ten pawns or more get one decimal so that they fit the bar ("16.3")."""
    if len(text) > 1:
        text = text.lstrip("+-")
    if not text.startswith("M") and "." in text and len(text) > 4:
        text = f"{float(text):.1f}"
    return text
