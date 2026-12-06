"""Board geometry: conversions between squares, display cells and pixels (no Qt).

Squares use ferz's numbering: a1 = 0, h1 = 7, a2 = 8, …, h8 = 63 (file = sq & 7, rank = sq >> 3).
A *cell* is a displayed position ``(col, row)`` with ``(0, 0)`` at the top-left of the drawn
board. With White at the bottom (``flipped=False``) a8 is cell (0, 0) and h1 is cell (7, 7);
with Black at the bottom (``flipped=True``) h1 is cell (0, 0) and a8 is cell (7, 7).
"""

from __future__ import annotations

from dataclasses import dataclass


def square_to_cell(square: int, flipped: bool) -> tuple[int, int]:
    """Displayed (col, row) of ``square``."""
    file, rank = square & 7, square >> 3
    if flipped:
        return 7 - file, rank
    return file, 7 - rank


def cell_to_square(col: int, row: int, flipped: bool) -> int:
    """Square shown at displayed cell (col, row); inverse of :func:`square_to_cell`."""
    if flipped:
        return row * 8 + (7 - col)
    return (7 - row) * 8 + col


@dataclass(frozen=True, slots=True)
class BoardGeometry:
    """Placement of the drawn board inside a widget: top-left corner and square size (pixels)."""

    x: float
    y: float
    square: float
    flipped: bool = False

    @classmethod
    def fit(cls, width: float, height: float, flipped: bool = False) -> BoardGeometry:
        """Largest board with whole-pixel squares, centred in a ``width`` x ``height`` area."""
        square = float(max(int(min(width, height) // 8), 1))
        side = square * 8
        return cls((width - side) / 2, (height - side) / 2, square, flipped)

    @property
    def size(self) -> float:
        return self.square * 8

    def square_rect(self, square: int) -> tuple[float, float, float, float]:
        """Pixel rectangle ``(x, y, w, h)`` of ``square``."""
        col, row = square_to_cell(square, self.flipped)
        return self.x + col * self.square, self.y + row * self.square, self.square, self.square

    def square_center(self, square: int) -> tuple[float, float]:
        x, y, w, h = self.square_rect(square)
        return x + w / 2, y + h / 2

    def square_at(self, px: float, py: float) -> int | None:
        """Square under pixel (px, py), or ``None`` outside the board."""
        col = int((px - self.x) // self.square)
        row = int((py - self.y) // self.square)
        if not (0 <= col < 8 and 0 <= row < 8) or px < self.x or py < self.y:
            return None
        return cell_to_square(col, row, self.flipped)


def promotion_cells(to_square: int, flipped: bool) -> list[tuple[int, int]]:
    """Cells of the promotion chooser: four cells from the promotion square towards the centre."""
    col, row = square_to_cell(to_square, flipped)
    step = 1 if row == 0 else -1
    return [(col, row + i * step) for i in range(4)]
