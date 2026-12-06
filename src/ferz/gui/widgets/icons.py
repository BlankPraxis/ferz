"""Small vector icons painted at runtime (no font glyphs: they are missing on some systems)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QPolygonF

NAV_KINDS = ("first", "previous", "next", "last")


def _paint_nav(painter: QPainter, kind: str, size: float) -> None:
    """Triangle(s) pointing left or right, with a bar for first/last, in a ``size`` square."""
    s = size
    mid = s / 2
    half = s * 0.27  # half height of a triangle
    width = s * 0.32
    left = kind in ("first", "previous")
    tip = mid - width / 2 if left else mid + width / 2
    base = tip + width if left else tip - width
    if kind in ("first", "last"):
        bar_w = s * 0.08
        shift = s * 0.06 if left else -s * 0.06
        tip += shift
        base += shift
        bar_x = tip - s * 0.04 - bar_w if left else tip + s * 0.04
        painter.drawRect(QRectF(bar_x, mid - half, bar_w, 2 * half))
    painter.drawPolygon(
        QPolygonF([QPointF(tip, mid), QPointF(base, mid - half), QPointF(base, mid + half)])
    )


def nav_icon(kind: str, color: str, disabled_color: str, size: int = 24) -> QIcon:
    """Icon for a history navigation button (``kind`` in :data:`NAV_KINDS`)."""
    if kind not in NAV_KINDS:
        raise ValueError(kind)
    icon = QIcon()
    for mode, fill in ((QIcon.Mode.Normal, color), (QIcon.Mode.Disabled, disabled_color)):
        for ratio in (1.0, 2.0):
            pixmap = QPixmap(int(size * ratio), int(size * ratio))
            pixmap.setDevicePixelRatio(ratio)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(fill))
            _paint_nav(painter, kind, size)
            painter.end()
            icon.addPixmap(pixmap, mode)
    return icon
