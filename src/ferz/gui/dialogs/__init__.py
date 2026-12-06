"""Dialogs of the desktop application."""

from __future__ import annotations

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QDialogButtonBox


def plain_buttons(box: QDialogButtonBox) -> None:
    """Remove the platform style's stock icons from standard dialog buttons (text only)."""
    for button in box.buttons():
        button.setIcon(QIcon())
