"""Scrollable move list: numbered rows with the White and Black moves in SAN.

The list is a view of the controller's records. Clicking a move shows the position after it;
the cell of the displayed move is highlighted. Each move can carry a move-quality annotation
(symbol + colour, or a faint pending marker) supplied by :class:`MoveCell`.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    QRect,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QWidget,
)

from ferz.core.constants import BLACK, WHITE
from ferz.gui import theme
from ferz.gui.widgets.annotations import QUALITY_SYMBOLS

ROW_HEIGHT = 32
NUMBER_WIDTH = 46
CURRENT_ROLE = Qt.ItemDataRole.UserRole + 1
QUALITY_ROLE = Qt.ItemDataRole.UserRole + 2
PENDING_ROLE = Qt.ItemDataRole.UserRole + 3

_Index = QModelIndex | QPersistentModelIndex


@dataclass(frozen=True, slots=True)
class MoveCell:
    """What one move cell shows."""

    san: str
    quality: str | None = None  # classification key (see widgets.annotations), if analysed
    pending: bool = False  # analysis requested but not finished
    tooltip: str = ""


def ply_at(row: int, column: int, first_side: int) -> int:
    """1-based ply shown at (row, column); column 1 = White, 2 = Black. May be out of range."""
    offset = 1 if first_side == BLACK else 0
    return row * 2 + (column - 1) + 1 - offset


def cell_of(ply: int, first_side: int) -> tuple[int, int]:
    """(row, column) of the 1-based ``ply``; inverse of :func:`ply_at`."""
    index = ply - 1 + (1 if first_side == BLACK else 0)
    return index // 2, 1 + index % 2


class MoveListModel(QAbstractTableModel):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cells: list[MoveCell] = []
        self._first_side = WHITE
        self._first_number = 1
        self._current = 0  # displayed ply (0 = start position)

    # ------------------------------------------------------------------ updates

    def set_moves(self, cells: list[MoveCell], first_side: int, first_number: int) -> None:
        shape = (len(cells), first_side, first_number)
        old_shape = (len(self._cells), self._first_side, self._first_number)
        if shape == old_shape:
            changed = [i for i, (a, b) in enumerate(zip(cells, self._cells, strict=True)) if a != b]
            self._cells = list(cells)
            for i in changed:
                index = self.index(*cell_of(i + 1, first_side))
                self.dataChanged.emit(index, index)
            return
        self.beginResetModel()
        self._cells = list(cells)
        self._first_side = first_side
        self._first_number = first_number
        self.endResetModel()

    def set_current(self, ply: int) -> None:
        if ply == self._current:
            return
        previous, self._current = self._current, ply
        for p in (previous, ply):
            if p > 0:
                index = self.index(*cell_of(p, self._first_side))
                self.dataChanged.emit(index, index)

    @property
    def first_side(self) -> int:
        return self._first_side

    # ------------------------------------------------------------------ model API

    def rowCount(self, parent: _Index = QModelIndex()) -> int:  # noqa: B008
        if parent.isValid() or not self._cells:
            return 0
        return cell_of(len(self._cells), self._first_side)[0] + 1

    def columnCount(self, parent: _Index = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else 3

    def ply_for(self, index: _Index) -> int | None:
        if not index.isValid() or index.column() == 0:
            return None
        ply = ply_at(index.row(), index.column(), self._first_side)
        return ply if 1 <= ply <= len(self._cells) else None

    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid():
            return None
        if index.column() == 0:
            if role == Qt.ItemDataRole.DisplayRole:
                return f"{self._first_number + index.row()}."
            return None
        ply = self.ply_for(index)
        if ply is None:
            if role == Qt.ItemDataRole.DisplayRole and index.row() == 0 and index.column() == 1:
                return "…"  # the game started with Black to move
            return None
        cell = self._cells[ply - 1]
        if role == Qt.ItemDataRole.DisplayRole:
            return cell.san
        if role == Qt.ItemDataRole.ToolTipRole:
            return cell.tooltip or None
        if role == Qt.ItemDataRole.AccessibleTextRole:
            label = cell.quality or ("analysis pending" if cell.pending else "")
            return f"{cell.san} {label}".strip()
        if role == CURRENT_ROLE:
            return ply == self._current
        if role == QUALITY_ROLE:
            return cell.quality
        if role == PENDING_ROLE:
            return cell.pending
        return None

    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> object:
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return ("", "White", "Black")[section]
        return None

    def flags(self, index: _Index) -> Qt.ItemFlag:
        if self.ply_for(index) is None:
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled


class _MoveDelegate(QStyledItemDelegate):
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        rect: QRect = option.rect
        text = index.data(Qt.ItemDataRole.DisplayRole)
        if not text:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = theme.COLORS
        if index.column() == 0:
            painter.setPen(QColor(c.text_faint))
            painter.drawText(rect.adjusted(8, 0, -4, 0), int(Qt.AlignmentFlag.AlignVCenter), text)
            painter.restore()
            return
        current = bool(index.data(CURRENT_ROLE))
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        box = rect.adjusted(2, 3, -4, -3)
        if current:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(c.panel_raised))
            painter.drawRoundedRect(box, 6, 6)
        elif hovered and index.flags() & Qt.ItemFlag.ItemIsEnabled:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(c.panel_alt))
            painter.drawRoundedRect(box, 6, 6)
        font = QFont(option.font)
        font.setWeight(QFont.Weight.DemiBold if current else QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(QColor(c.text))
        painter.drawText(box.adjusted(10, 0, -30, 0), int(Qt.AlignmentFlag.AlignVCenter), text)

        quality = index.data(QUALITY_ROLE)
        badge = QRect(box.right() - 26, box.center().y() - 10, 21, 21)
        if quality in QUALITY_SYMBOLS:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.QUALITY_COLORS[quality]))
            painter.drawEllipse(badge)
            symbol_font = QFont(option.font)
            symbol_font.setPixelSize(11)
            symbol_font.setWeight(QFont.Weight.Bold)
            painter.setFont(symbol_font)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(badge, int(Qt.AlignmentFlag.AlignCenter), QUALITY_SYMBOLS[quality])
        elif index.data(PENDING_ROLE):
            painter.setPen(QPen(QColor(c.text_faint), 1.6))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(badge.adjusted(5, 5, -5, -5))
        painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index: _Index) -> QSize:
        return QSize(80, ROW_HEIGHT)


class MoveListView(QTableView):
    """Table of moves. Emits :attr:`ply_selected` when the user clicks a move."""

    ply_selected = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.move_model = MoveListModel(self)
        self.setModel(self.move_model)
        self.setItemDelegate(_MoveDelegate(self))
        self.setShowGrid(False)
        self.setMouseTracking(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # arrow keys navigate the game instead
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setAccessibleName("Move list")
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        header = self.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setHighlightSections(False)
        self.setColumnWidth(0, NUMBER_WIDTH)
        self.clicked.connect(self._on_clicked)

    def _on_clicked(self, index: QModelIndex) -> None:
        ply = self.move_model.ply_for(index)
        if ply is not None:
            self.ply_selected.emit(ply)

    def show_ply(self, ply: int, follow: bool) -> None:
        """Mark ``ply`` as displayed; scroll to it (``follow``: scroll to the newest move)."""
        model = self.move_model
        model.set_current(ply)
        if follow and model.rowCount() > 0:
            self.scrollToBottom()
        elif ply > 0:
            self.scrollTo(model.index(*cell_of(ply, model.first_side)))
