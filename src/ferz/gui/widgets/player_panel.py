"""Player strip shown above and below the board (name, colour, engine status)."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ferz.gui import theme
from ferz.gui.assets import icon_path

AVATAR = 40


class PlayerPanel(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 4, 2, 4)
        layout.setSpacing(12)
        self.avatar = QLabel()
        self.avatar.setFixedSize(QSize(AVATAR, AVATAR))
        self.avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.avatar)
        names = QVBoxLayout()
        names.setSpacing(0)
        self.name = QLabel()
        self.name.setFont(theme.ui_font(11.5, QFont.Weight.DemiBold))
        self.detail = QLabel()
        self.detail.setObjectName("muted")
        names.addWidget(self.name)
        names.addWidget(self.detail)
        layout.addLayout(names)
        layout.addStretch(1)
        self.status = QLabel()
        self.status.setObjectName("pill")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setMinimumWidth(120)
        self.status.hide()
        layout.addWidget(self.status)

    def set_player(self, name: str, detail: str, engine: bool) -> None:
        self.name.setText(name)
        self.detail.setText(detail)
        self.setAccessibleName(f"{name}, {detail}")
        if engine:
            pixmap = QIcon(str(icon_path("ferz.svg"))).pixmap(
                QSize(AVATAR, AVATAR), self.devicePixelRatioF()
            )
        else:
            pixmap = _initial_avatar(name[:1].upper(), self.devicePixelRatioF())
        self.avatar.setPixmap(pixmap)

    def set_status(self, text: str | None, active: bool = False) -> None:
        if not text:
            self.status.hide()
            return
        if self.status.text() != text:
            self.status.setText(text)
        if self.status.property("active") != active:  # re-polish only when the style changes
            self.status.setProperty("active", active)
            self.status.style().unpolish(self.status)
            self.status.style().polish(self.status)
        self.status.show()


def _initial_avatar(letter: str, ratio: float) -> QPixmap:
    size = int(AVATAR * ratio)
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(theme.COLORS.panel_raised))
    painter.drawRoundedRect(0, 0, size, size, size * 0.22, size * 0.22)
    font = theme.ui_font(14, QFont.Weight.Bold)
    font.setPixelSize(int(size * 0.45))
    painter.setFont(font)
    painter.setPen(QColor(theme.COLORS.text))
    painter.drawText(0, 0, size, size, int(Qt.AlignmentFlag.AlignCenter), letter)
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap
