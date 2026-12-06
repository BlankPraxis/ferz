"""Colours, fonts and the application style sheet.

Every colour used by the GUI is defined here, so the look can be changed in one place. Widgets that
paint themselves (board, evaluation bar, move list) read :data:`COLORS` and the board themes; the
standard widgets are styled through :func:`style_sheet`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from PySide6.QtGui import QColor, QFont, QFontDatabase

from ferz.gui.assets import icon_path


@dataclass(frozen=True, slots=True)
class Palette:
    window: str = "#1e1f22"  # application background
    panel: str = "#28292d"  # sidebar cards
    panel_alt: str = "#303136"  # hovered rows, inputs, secondary buttons
    panel_raised: str = "#393a40"  # pressed / selected rows
    border: str = "#3b3c42"
    text: str = "#ecebe8"
    text_muted: str = "#a09f9b"
    text_faint: str = "#76767a"
    accent: str = "#7fa650"  # primary actions, focus rings
    accent_hover: str = "#8db75b"
    accent_text: str = "#ffffff"
    danger: str = "#d0574b"
    eval_white: str = "#f2f1ee"
    eval_black: str = "#3a3a3d"


COLORS: Final = Palette()


@dataclass(frozen=True, slots=True)
class BoardTheme:
    name: str
    light: str
    dark: str
    light_text: str  # coordinate labels drawn on light squares
    dark_text: str


BOARD_THEMES: Final = {
    "meadow": BoardTheme("Meadow", "#ebe9cf", "#6f9150", "#6f9150", "#ebe9cf"),
    "walnut": BoardTheme("Walnut", "#efd9b4", "#b07d53", "#a2734c", "#f4e3c6"),
    "slate": BoardTheme("Slate", "#dfe4e8", "#7b8fa1", "#71879b", "#e8ecef"),
}
DEFAULT_BOARD_THEME: Final = "meadow"

# Overlays drawn on top of squares (RGBA so they work on every board theme).
LAST_MOVE: Final = QColor(246, 222, 92, 112)
SELECTED: Final = QColor(246, 222, 92, 150)
HOVER_TARGET: Final = QColor(255, 255, 255, 60)
LEGAL_DOT: Final = QColor(20, 24, 20, 56)
CHECK_GLOW: Final = QColor(226, 52, 44)

# Move-quality colours (text alternatives are always shown as well; see widgets.move_history).
QUALITY_COLORS: Final = {
    "best": "#5fb34a",
    "excellent": "#8cc152",
    "good": "#7c9b6a",
    "inaccuracy": "#e6c229",
    "mistake": "#ea8a2c",
    "blunder": "#de4a3c",
}

_FAMILIES: Final = ("Inter", "Segoe UI", "SF Pro Text", "Ubuntu", "Cantarell", "DejaVu Sans")


def ui_font(point_size: float = 10.0, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    """The UI font: the first installed family of a short list of clean sans-serif faces."""
    installed = set(QFontDatabase.families())
    families: list[str] = [f for f in _FAMILIES if f in installed] or ["sans-serif"]
    font = QFont()
    font.setFamilies(families)
    font.setPointSizeF(point_size)
    font.setWeight(weight)
    return font


def style_sheet() -> str:
    c = COLORS
    check = icon_path("check.svg").as_posix()
    return f"""
QMainWindow, QDialog {{ background: {c.window}; color: {c.text}; }}
QWidget {{ color: {c.text}; }}
QToolTip {{
    background: {c.panel_raised}; color: {c.text}; border: 1px solid {c.border};
    padding: 6px 8px; border-radius: 6px;
}}
QFrame#card {{ background: {c.panel}; border-radius: 10px; }}
QLabel#muted {{ color: {c.text_muted}; }}
QLabel#faint {{ color: {c.text_faint}; }}
QLabel#heading {{ font-weight: 600; }}
QLabel#pill {{
    background: {c.panel_alt}; color: {c.text_muted}; border-radius: 14px; padding: 6px 14px;
}}
QLabel#pill[active="true"] {{ background: {c.accent}; color: {c.accent_text}; font-weight: 600; }}
QLabel#clock {{
    background: {c.panel_alt}; color: {c.text_muted}; border-radius: 6px; padding: 6px 12px;
}}
QLabel#clock[running="true"] {{ background: {c.eval_white}; color: #1e1f22; }}
QLabel#clock[low="true"] {{ background: {c.danger}; color: #ffffff; }}
QLabel#banner {{
    background: {c.panel_alt}; color: {c.text}; border-radius: 6px; padding: 6px 10px;
}}

QPushButton {{
    background: {c.panel_alt}; color: {c.text}; border: 1px solid {c.border};
    border-radius: 7px; padding: 7px 12px;
}}
QPushButton:hover {{ background: {c.panel_raised}; }}
QPushButton:pressed {{ background: {c.border}; }}
QPushButton:disabled {{ color: {c.text_faint}; background: {c.panel}; }}
QPushButton:focus {{ border: 1px solid {c.accent}; }}
QPushButton#primary {{
    background: {c.accent}; color: {c.accent_text}; border: none; font-weight: 600;
    padding: 10px 14px;
}}
QPushButton#primary:hover {{ background: {c.accent_hover}; }}
QPushButton#primary:disabled {{ background: {c.panel_alt}; color: {c.text_faint}; }}
QPushButton#segment {{ padding: 8px 10px; }}
QPushButton#segment:checked {{
    background: {c.accent}; color: {c.accent_text}; border: 1px solid {c.accent}; font-weight: 600;
}}
QPushButton#banner {{
    background: {c.panel_alt}; color: {c.text}; border: 1px solid {c.accent}; text-align: left;
    padding: 8px 12px;
}}
QLabel#title {{ font-size: 15pt; font-weight: 700; }}
QLabel#status {{ font-size: 11pt; color: {c.text}; }}
QLabel#error {{ color: {c.danger}; }}
QPushButton#nav {{ padding: 7px 0; font-size: 13pt; }}
QPushButton#icon {{ padding: 5px 8px; border-radius: 6px; }}

QFrame#review {{ background: {c.panel_alt}; border-radius: 8px; }}
QTableView {{
    background: {c.panel}; border: none; gridline-color: transparent;
    selection-background-color: transparent; outline: 0;
}}
QHeaderView::section {{
    background: {c.panel}; color: {c.text_faint}; border: none; padding: 4px 12px;
}}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{
    background: {c.panel_raised}; border-radius: 4px; min-height: 24px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit {{
    background: {c.panel_alt}; color: {c.text}; border: 1px solid {c.border};
    border-radius: 6px; padding: 5px 8px; selection-background-color: {c.accent};
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus,
QPlainTextEdit:focus {{
    border: 1px solid {c.accent};
}}
QComboBox QAbstractItemView {{
    background: {c.panel_alt}; color: {c.text}; selection-background-color: {c.panel_raised};
    border: 1px solid {c.border};
}}
QSlider::groove:horizontal {{ height: 4px; background: {c.panel_raised}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {c.accent}; border-radius: 2px; }}
QSlider::sub-page:horizontal:disabled {{ background: {c.text_faint}; }}
QSlider::handle:horizontal {{
    width: 14px; height: 14px; margin: -5px 0; border-radius: 7px;
    background: {c.text}; border: 1px solid {c.border};
}}
QSlider::handle:horizontal:hover {{ border: 1px solid {c.accent}; }}
QSlider:focus {{ outline: none; }}
QCheckBox, QRadioButton {{ spacing: 8px; }}
QCheckBox:disabled, QRadioButton:disabled {{ color: {c.text_faint}; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 16px; height: 16px; border: 1px solid {c.text_faint}; border-radius: 4px;
    background: {c.panel_alt};
}}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {c.accent}; }}
QCheckBox::indicator:checked {{
    background: {c.accent}; border-color: {c.accent}; image: url({check});
}}
QRadioButton::indicator:checked {{
    border-color: {c.accent};
    background: qradialgradient(cx: 0.5, cy: 0.5, radius: 0.5, fx: 0.5, fy: 0.5,
        stop: 0 {c.accent}, stop: 0.5 {c.accent}, stop: 0.56 {c.panel_alt}, stop: 1 {c.panel_alt});
}}
QCheckBox::indicator:checked:disabled {{ background: {c.panel_raised}; border-color: {c.border}; }}
QGroupBox {{
    border: 1px solid {c.border}; border-radius: 8px; margin-top: 14px; padding: 10px 10px 8px;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {c.text_muted}; }}
QTabWidget::pane {{ border: 1px solid {c.border}; border-radius: 8px; top: -1px; }}
QTabBar::tab {{
    background: transparent; color: {c.text_muted}; padding: 8px 14px; border: none;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:selected {{ color: {c.text}; border-bottom: 2px solid {c.accent}; }}
QMenuBar {{ background: {c.window}; color: {c.text}; }}
QMenuBar::item:selected {{ background: {c.panel_alt}; }}
QMenu {{ background: {c.panel}; color: {c.text}; border: 1px solid {c.border}; }}
QMenu::item {{ padding: 6px 22px; }}
QMenu::item:selected {{ background: {c.panel_raised}; }}
QMenu::separator {{ height: 1px; background: {c.border}; margin: 4px 8px; }}
"""
