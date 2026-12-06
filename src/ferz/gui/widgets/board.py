"""The chessboard widget: painting, pointer input and the promotion chooser.

The widget is a *view*. It shows a :class:`BoardState` given to it and reports the user's move
attempts through :attr:`BoardWidget.move_requested` (a UCI string). It never decides legality:
the set of moves it lets the user make is exactly ``BoardState.legal_moves``, which the controller
fills from ``Position.legal_moves()``.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import (
    QByteArray,
    QEasingCurve,
    QEvent,
    QPoint,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QSizePolicy, QWidget

from ferz.core.constants import SQUARE_NAMES
from ferz.core.position import Position
from ferz.gui import theme
from ferz.gui.assets import piece_asset_name, read_asset
from ferz.gui.geometry import BoardGeometry, promotion_cells, square_to_cell
from ferz.gui.motion import Motion, plan_motions
from ferz.gui.widgets.annotations import QUALITY_SYMBOLS

PROMOTION_CHOICES = "qnrb"  # display order in the chooser
_PROMOTION_TYPES = {"q": 5, "n": 2, "r": 4, "b": 3}


@dataclass(frozen=True, slots=True)
class BoardState:
    """Everything the board shows.

    ``pieces``: 64 piece codes (``type | colour << 3``, 0 = empty) indexed by square.
    ``legal_moves``: UCI moves the user may make; empty means the board is view-only.
    ``badge``: optional move-quality annotation ``(square, quality key)`` for history review.
    """

    pieces: tuple[int, ...]
    legal_moves: frozenset[str] = frozenset()
    last_move: tuple[int, int] | None = None
    check_square: int | None = None
    badge: tuple[int, str] | None = None

    @classmethod
    def from_position(
        cls,
        position: Position,
        *,
        interactive: bool = False,
        last_move: tuple[int, int] | None = None,
        badge: tuple[int, str] | None = None,
    ) -> BoardState:
        check = position.king_square(position.side) if position.in_check() else None
        moves = frozenset(position.legal_moves()) if interactive else frozenset()
        return cls(tuple(position.board), moves, last_move, check, badge)


class PieceRenderer:
    """Renders piece SVGs to pixmaps and caches them per (piece, pixel size)."""

    def __init__(self) -> None:
        self._renderers: dict[int, QSvgRenderer] = {}
        self._cache: dict[tuple[int, int], QPixmap] = {}

    def renderer(self, piece: int) -> QSvgRenderer:
        renderer = self._renderers.get(piece)
        if renderer is None:
            data = read_asset("pieces", piece_asset_name(piece))
            renderer = QSvgRenderer(QByteArray(data))
            if not renderer.isValid():
                raise RuntimeError(f"invalid piece asset {piece_asset_name(piece)}")
            self._renderers[piece] = renderer
        return renderer

    def pixmap(self, piece: int, size: float, ratio: float) -> QPixmap:
        """Pixmap of ``piece`` for a ``size`` x ``size`` logical-pixel square."""
        device = max(round(size * ratio), 1)
        key = (piece, device)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        if len(self._cache) > 96:  # sizes change while resizing; keep the cache bounded
            self._cache.clear()
        image = QImage(device, device, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.renderer(piece).render(painter, QRectF(0, 0, device, device))
        painter.end()
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(ratio)
        self._cache[key] = pixmap
        return pixmap


class BoardWidget(QWidget):
    """Custom-painted, resizable chessboard with click-to-move and drag-and-drop."""

    move_requested = Signal(str)  # a UCI move taken from BoardState.legal_moves
    animation_started = Signal(int)  # duration in ms of a piece-movement animation

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(QSize(256, 256))
        self.setAccessibleName("Chess board")
        self._state = BoardState.from_position(Position.starting())
        self._flipped = False
        self._board_theme = theme.BOARD_THEMES[theme.DEFAULT_BOARD_THEME]
        self.show_coordinates = True
        self.show_legal_moves = True
        self.highlight_last_move = True
        self.highlight_check = True
        self._renderer = PieceRenderer()
        self._base: QPixmap | None = None
        self._base_key: tuple[object, ...] | None = None
        # Interaction state (all cleared by cancel_interaction).
        self._selected: int | None = None
        self._press_square: int | None = None
        self._press_pos: QPointF | None = None
        self._press_was_selected = False
        self._drag_pos: QPointF | None = None
        self._promotion: tuple[int, int] | None = None  # (from, to) awaiting a piece choice
        self._dropped: tuple[int, int] | None = None  # last move made by drag-and-drop
        # Piece movement animation: the new state is shown at once, except that pieces in
        # flight are hidden on their target squares and drawn along their path on top.
        self.animation_ms = 180
        self._motions: tuple[Motion, ...] = ()
        self._progress = 1.0
        self._animation = QVariantAnimation(self)
        self._animation.setStartValue(0.0)
        self._animation.setEndValue(1.0)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.valueChanged.connect(self._on_animation_frame)
        self._animation.finished.connect(self.finish_animation)

    # ------------------------------------------------------------------ public API

    @property
    def state(self) -> BoardState:
        return self._state

    def set_state(self, state: BoardState) -> None:
        """Show ``state``. Any selection, drag or pending promotion is cancelled if it changed."""
        if state == self._state:
            return
        before = self._state
        dropped, self._dropped = self._dropped, None
        if state.pieces != before.pieces or state.legal_moves != before.legal_moves:
            self._reset_interaction()
        self._state = state
        self._start_animation(before, state, dropped)
        self.update()

    @property
    def animating(self) -> bool:
        return bool(self._motions)

    def finish_animation(self) -> None:
        """Jump any piece still travelling to its square."""
        self._animation.stop()
        if self._motions:
            self._motions = ()
            self._progress = 1.0
            self.update()

    def _start_animation(
        self, before: BoardState, after: BoardState, dropped: tuple[int, int] | None
    ) -> None:
        self.finish_animation()
        if self.animation_ms <= 0 or not self.isVisible() or before.pieces == after.pieces:
            return
        motions = plan_motions(before.pieces, after.pieces, after.last_move)
        # A piece the user dropped is already where it belongs; anything moving with it
        # (the rook when castling) still slides.
        motions = tuple(m for m in motions or () if (m.origin, m.target) != dropped)
        if not motions:
            return
        self._motions = motions
        self._progress = 0.0
        self._animation.setDuration(self.animation_ms)
        self._animation.start()
        self.animation_started.emit(self.animation_ms)

    def _on_animation_frame(self, value: object) -> None:
        self._progress = float(value)  # type: ignore[arg-type]
        self.update()

    @property
    def flipped(self) -> bool:
        """True when Black is shown at the bottom."""
        return self._flipped

    def set_flipped(self, flipped: bool) -> None:
        if flipped != self._flipped:
            self._flipped = flipped
            self.finish_animation()
            self._reset_interaction()
            self.update()

    def set_board_theme(self, key: str) -> None:
        self._board_theme = theme.BOARD_THEMES.get(key, theme.BOARD_THEMES["meadow"])
        self.update()

    def cancel_interaction(self) -> None:
        """Drop any selection, drag in progress or open promotion chooser."""
        self._reset_interaction()
        self.update()

    @property
    def selected_square(self) -> int | None:
        return self._selected

    @property
    def promotion_pending(self) -> bool:
        return self._promotion is not None

    @property
    def dragging(self) -> bool:
        return self._drag_pos is not None

    def board_geometry(self) -> BoardGeometry:
        return BoardGeometry.fit(self.width(), self.height(), self._flipped)

    def square_center(self, square: int) -> QPoint:
        """Widget coordinates of the centre of ``square`` (used by tests and animations)."""
        x, y = self.board_geometry().square_center(square)
        return QPoint(int(x), int(y))

    def promotion_choice_center(self, letter: str) -> QPoint:
        """Centre of the chooser cell for promotion piece ``letter`` (one of ``qnrb``)."""
        if self._promotion is None:
            raise RuntimeError("no promotion pending")
        g = self.board_geometry()
        col, row = promotion_cells(self._promotion[1], self._flipped)[
            PROMOTION_CHOICES.index(letter)
        ]
        return QPoint(int(g.x + (col + 0.5) * g.square), int(g.y + (row + 0.5) * g.square))

    def sizeHint(self) -> QSize:
        return QSize(640, 640)

    # ------------------------------------------------------------------ move bookkeeping

    def _movable_squares(self) -> set[int]:
        return {SQUARE_NAMES.index(m[:2]) for m in self._state.legal_moves}

    def _targets(self, square: int | None) -> set[int]:
        if square is None:
            return set()
        name = SQUARE_NAMES[square]
        return {SQUARE_NAMES.index(m[2:4]) for m in self._state.legal_moves if m[:2] == name}

    def _attempt(self, from_sq: int, to_sq: int, dropped: bool = False) -> None:
        prefix = SQUARE_NAMES[from_sq] + SQUARE_NAMES[to_sq]
        options = sorted(m for m in self._state.legal_moves if m[:4] == prefix)
        self._selected = None
        self._dropped = (from_sq, to_sq) if dropped else None
        if len(options) > 1:  # a promotion: four legal moves differing only in the piece
            self._promotion = (from_sq, to_sq)
        elif options:
            self.move_requested.emit(options[0])
        self.update()

    def _reset_interaction(self) -> None:
        self._selected = None
        self._press_square = None
        self._press_pos = None
        self._drag_pos = None
        self._promotion = None
        self._dropped = None
        self.unsetCursor()

    # ------------------------------------------------------------------ input

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.finish_animation()  # the board the user acts on is the board they see
        pos = event.position()
        if event.button() == Qt.MouseButton.RightButton:
            self.cancel_interaction()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._promotion is not None:
            self._click_promotion(pos)
            return
        square = self.board_geometry().square_at(pos.x(), pos.y())
        if square is None or not self._state.legal_moves:
            self._selected = None
            self.update()
            return
        if self._selected is not None and square in self._targets(self._selected):
            self._attempt(self._selected, square)
            return
        if square in self._movable_squares():
            self._press_was_selected = self._selected == square
            self._selected = square
            self._press_square = square
            self._press_pos = pos
        else:
            self._selected = None
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        if self._press_square is not None and self._press_pos is not None:
            if self._drag_pos is None:
                moved = (pos - self._press_pos).manhattanLength()
                if moved >= QApplication.startDragDistance():
                    self._drag_pos = pos
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)
            else:
                self._drag_pos = pos
            if self._drag_pos is not None:
                self.update()
            return
        self._update_hover_cursor(pos)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._press_square is None:
            return
        origin = self._press_square
        pos = event.position()
        if self._drag_pos is not None:
            target = self.board_geometry().square_at(pos.x(), pos.y())
            self._drag_pos = None
            if target is not None and target in self._targets(origin):
                self._attempt(origin, target, dropped=True)
            elif target != origin:
                self._selected = None  # dropped elsewhere: the piece returns, selection ends
        elif self._press_was_selected:
            self._selected = None  # second click on the selected piece deselects it
        self._press_square = None
        self._press_pos = None
        self._update_hover_cursor(pos)
        self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape and (
            self._selected is not None or self._promotion is not None or self.dragging
        ):
            self.cancel_interaction()
            return
        super().keyPressEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        if self._drag_pos is None:
            self.unsetCursor()

    def _update_hover_cursor(self, pos: QPointF) -> None:
        square = self.board_geometry().square_at(pos.x(), pos.y())
        on_target = square is not None and square in self._targets(self._selected)
        if self._promotion is not None or on_target:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        elif square is not None and square in self._movable_squares():
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.unsetCursor()

    def _click_promotion(self, pos: QPointF) -> None:
        assert self._promotion is not None
        from_sq, to_sq = self._promotion
        g = self.board_geometry()
        cells = promotion_cells(to_sq, self._flipped)
        col = int((pos.x() - g.x) // g.square)
        row = int((pos.y() - g.y) // g.square)
        self._promotion = None
        if (col, row) in cells:
            letter = PROMOTION_CHOICES[cells.index((col, row))]
            move = SQUARE_NAMES[from_sq] + SQUARE_NAMES[to_sq] + letter
            if move in self._state.legal_moves:
                self.move_requested.emit(move)
                self.update()
                return
        self._dropped = None
        self.update()

    # ------------------------------------------------------------------ painting

    def paintEvent(self, event: QPaintEvent) -> None:
        # Two layers. The base layer (squares, last-move/check highlights, coordinates, pieces,
        # chooser) depends only on the shown state and is cached in a pixmap. The overlay
        # (selected or lifted square, move hints, drop target, badge, dragged piece) is drawn
        # on top every frame with a handful of Qt calls, so selecting and dragging stay fast
        # while a search thread competes for the GIL (decision D18).
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        g = self.board_geometry()
        painter.drawPixmap(0, 0, self._base_layer(g))
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(g.x, g.y, g.size, g.size), 6, 6)
        painter.save()
        painter.setClipPath(clip)
        origin = self._press_square if self._drag_pos is not None else self._selected
        if origin is not None and self._promotion is None:
            self._paint_cell(painter, g, origin, selected=True)
            if self._drag_pos is None:
                self._paint_piece(painter, g, origin)
        self._paint_drop_target(painter, g)
        if self.show_legal_moves and self._promotion is None:
            self._paint_hints(painter, g)
        painter.restore()
        if self._motions:
            self._paint_motions(painter, g)
        if self._state.badge is not None and self._promotion is None:
            self._paint_badge(painter, g, *self._state.badge)
        if self._drag_pos is not None and self._press_square is not None:
            piece = self._state.pieces[self._press_square]
            if piece:
                size = g.square * 1.08
                pixmap = self._renderer.pixmap(piece, size, self.devicePixelRatioF())
                top_left = self._drag_pos - QPointF(size / 2, size / 2)
                painter.drawPixmap(
                    QRectF(top_left.x(), top_left.y(), size, size), pixmap, QRectF(pixmap.rect())
                )
        painter.end()

    def _base_layer(self, g: BoardGeometry) -> QPixmap:
        ratio = self.devicePixelRatioF()
        key = (
            self._state.pieces,
            self._state.last_move,
            self._state.check_square,
            self.width(),
            self.height(),
            ratio,
            self._flipped,
            self._board_theme,
            self.show_coordinates,
            self.highlight_last_move,
            self.highlight_check,
            self._promotion,
            self._motions,
        )
        if self._base_key == key and self._base is not None:
            return self._base
        pixmap = QPixmap(max(round(self.width() * ratio), 1), max(round(self.height() * ratio), 1))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(g.x, g.y, g.size, g.size), 6, 6)
        painter.setClipPath(clip)
        for square in range(64):
            self._paint_cell(painter, g, square, selected=False)
        hidden = {m.target for m in self._motions}  # pieces in flight are drawn on top
        if self._promotion is not None:
            hidden.add(self._promotion[0])  # the pawn waiting for its promotion choice
        for square, piece in enumerate(self._state.pieces):
            if piece and square not in hidden:
                self._paint_piece(painter, g, square)
        if self._promotion is not None:
            self._paint_promotion(painter, g)
        painter.end()
        self._base, self._base_key = pixmap, key
        return pixmap

    def _paint_motions(self, painter: QPainter, g: BoardGeometry) -> None:
        """Captured pieces fading out under the pieces travelling to their squares."""
        t = self._progress
        ratio = self.devicePixelRatioF()
        for m in self._motions:
            if m.captured:
                painter.setOpacity(1.0 - t)
                pixmap = self._renderer.pixmap(m.captured, g.square, ratio)
                painter.drawPixmap(self._rect(g, m.target), pixmap, QRectF(pixmap.rect()))
        painter.setOpacity(1.0)
        for m in self._motions:
            start, end = self._rect(g, m.origin), self._rect(g, m.target)
            rect = start.translated((end.topLeft() - start.topLeft()) * t)
            pixmap = self._renderer.pixmap(m.piece, g.square, ratio)
            painter.drawPixmap(rect, pixmap, QRectF(pixmap.rect()))

    def _paint_drop_target(self, painter: QPainter, g: BoardGeometry) -> None:
        if self._drag_pos is None:
            return
        target = g.square_at(self._drag_pos.x(), self._drag_pos.y())
        if target is not None and target in self._targets(self._press_square):
            rect = self._rect(g, target)
            width = max(g.square * 0.06, 2.0)
            painter.setPen(QPen(theme.HOVER_TARGET, width))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rect.adjusted(width / 2, width / 2, -width / 2, -width / 2))

    def _rect(self, g: BoardGeometry, square: int) -> QRectF:
        return QRectF(*g.square_rect(square))

    def _paint_cell(self, painter: QPainter, g: BoardGeometry, square: int, selected: bool) -> None:
        """Square colour, highlights and coordinate labels of one square (no piece)."""
        state = self._state
        rect = self._rect(g, square)
        is_light = ((square & 7) + (square >> 3)) % 2 == 1  # a1 is dark
        board_theme = self._board_theme
        painter.fillRect(rect, QColor(board_theme.light if is_light else board_theme.dark))
        if self.highlight_last_move and state.last_move is not None and square in state.last_move:
            painter.fillRect(rect, theme.LAST_MOVE)
        if selected:
            painter.fillRect(rect, theme.SELECTED)
        if self.highlight_check and square == state.check_square:
            gradient = QRadialGradient(rect.center(), g.square * 0.62)
            glow = QColor(theme.CHECK_GLOW)
            gradient.setColorAt(0.0, glow)
            glow.setAlpha(150)
            gradient.setColorAt(0.45, glow)
            glow.setAlpha(0)
            gradient.setColorAt(1.0, glow)
            painter.fillRect(rect, QBrush(gradient))
        if self.show_coordinates:
            self._paint_coordinates(painter, g, square, is_light)

    def _paint_coordinates(
        self, painter: QPainter, g: BoardGeometry, square: int, is_light: bool
    ) -> None:
        """File letter on the bottom row (bottom-right), rank number in the left column."""
        col, row = square_to_cell(square, self._flipped)
        labels = []
        if row == 7:
            labels.append(
                ("abcdefgh"[square & 7], Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
            )
        if col == 0:
            labels.append(
                (str((square >> 3) + 1), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            )
        if not labels:
            return
        font = QFont(self.font())
        font.setPixelSize(max(int(g.square * 0.15), 10))  # stays legible on small boards
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        board_theme = self._board_theme
        painter.setPen(QColor(board_theme.light_text if is_light else board_theme.dark_text))
        pad = g.square * 0.06
        rect = self._rect(g, square).adjusted(pad, pad * 0.6, -pad, -pad * 0.6)
        for text, align in labels:
            painter.drawText(rect, int(align), text)

    def _paint_piece(self, painter: QPainter, g: BoardGeometry, square: int) -> None:
        piece = self._state.pieces[square]
        if piece:
            pixmap = self._renderer.pixmap(piece, g.square, self.devicePixelRatioF())
            painter.drawPixmap(self._rect(g, square), pixmap, QRectF(pixmap.rect()))

    def _paint_hints(self, painter: QPainter, g: BoardGeometry) -> None:
        origin = self._press_square if self._drag_pos is not None else self._selected
        painter.setPen(Qt.PenStyle.NoPen)
        for square in self._targets(origin):
            rect = self._rect(g, square)
            centre = rect.center()
            if self._state.pieces[square]:
                ring = g.square * 0.085
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(theme.LEGAL_DOT, ring))
                radius = g.square / 2 - ring / 2 - g.square * 0.02
                painter.drawEllipse(centre, radius, radius)
                painter.setPen(Qt.PenStyle.NoPen)
            else:
                painter.setBrush(theme.LEGAL_DOT)
                radius = g.square * 0.16
                painter.drawEllipse(centre, radius, radius)

    def _paint_promotion(self, painter: QPainter, g: BoardGeometry) -> None:
        assert self._promotion is not None
        from_sq, to_sq = self._promotion
        painter.fillRect(QRectF(g.x, g.y, g.size, g.size), QColor(0, 0, 0, 120))
        colour_bit = self._state.pieces[from_sq] & 8
        ratio = self.devicePixelRatioF()
        for (col, row), letter in zip(
            promotion_cells(to_sq, self._flipped), PROMOTION_CHOICES, strict=True
        ):
            rect = QRectF(g.x + col * g.square, g.y + row * g.square, g.square, g.square)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.COLORS.panel_alt))
            painter.drawRect(rect)
            painter.setBrush(QColor(245, 244, 240))
            inset = g.square * 0.07
            painter.drawEllipse(rect.adjusted(inset, inset, -inset, -inset))
            piece = _PROMOTION_TYPES[letter] | colour_bit
            pixmap = self._renderer.pixmap(piece, g.square * 0.86, ratio)
            margin = g.square * 0.07
            painter.drawPixmap(
                rect.adjusted(margin, margin, -margin, -margin), pixmap, QRectF(pixmap.rect())
            )

    def _paint_badge(self, painter: QPainter, g: BoardGeometry, square: int, key: str) -> None:
        """Small move-quality badge on the top-right corner of ``square``."""
        symbol = QUALITY_SYMBOLS.get(key)
        colour = theme.QUALITY_COLORS.get(key)
        if symbol is None or colour is None:
            return
        x, y, w, _ = g.square_rect(square)
        radius = max(g.square * 0.19, 8.0)
        # Overhang the square's top-right corner, but stay inside the widget (edge files/ranks).
        cx = min(x + w - radius * 0.55, self.width() - radius - 1.5)
        cy = max(y + radius * 0.55, radius + 1.5)
        centre = QPointF(cx, cy)
        painter.setPen(QPen(QColor(255, 255, 255, 220), max(radius * 0.12, 1.0)))
        painter.setBrush(QColor(colour))
        painter.drawEllipse(centre, radius, radius)
        font = QFont(self.font())
        font.setPixelSize(max(int(radius * 1.05), 7))
        font.setWeight(QFont.Weight.Bold)
        painter.setFont(font)
        painter.setPen(QColor("#ffffff"))
        box = QRectF(centre.x() - radius, centre.y() - radius, radius * 2, radius * 2)
        painter.drawText(box, int(Qt.AlignmentFlag.AlignCenter), symbol)
