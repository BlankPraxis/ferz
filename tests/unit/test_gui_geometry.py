"""Board coordinate mapping (Qt-free)."""

from __future__ import annotations

import pytest

from ferz.core.constants import SQUARE_NAMES
from ferz.gui.geometry import BoardGeometry, cell_to_square, promotion_cells, square_to_cell


def sq(name: str) -> int:
    return SQUARE_NAMES.index(name)


@pytest.mark.parametrize(
    ("name", "flipped", "cell"),
    [
        ("a8", False, (0, 0)),
        ("h8", False, (7, 0)),
        ("a1", False, (0, 7)),
        ("h1", False, (7, 7)),
        ("e1", False, (4, 7)),  # white king starts bottom centre-right
        ("d1", False, (3, 7)),  # queen on her own colour, left of the king
        ("h1", True, (0, 0)),
        ("a1", True, (7, 0)),
        ("a8", True, (7, 7)),
        ("h8", True, (0, 7)),
        ("e8", True, (3, 7)),  # black king bottom, left of centre when flipped
    ],
)
def test_square_to_cell(name: str, flipped: bool, cell: tuple[int, int]) -> None:
    assert square_to_cell(sq(name), flipped) == cell


@pytest.mark.parametrize("flipped", [False, True])
def test_cell_mapping_is_a_bijection(flipped: bool) -> None:
    cells = {square_to_cell(s, flipped) for s in range(64)}
    assert len(cells) == 64
    for s in range(64):
        assert cell_to_square(*square_to_cell(s, flipped), flipped) == s


def test_fit_centres_a_square_board_with_whole_pixel_squares() -> None:
    g = BoardGeometry.fit(1000, 643)
    assert g.square == 80 and g.size == 640
    assert (g.x, g.y) == (180, 1.5)
    tiny = BoardGeometry.fit(5, 5)
    assert tiny.square == 1


@pytest.mark.parametrize("flipped", [False, True])
def test_pixels_round_trip(flipped: bool) -> None:
    g = BoardGeometry(10, 20, 50, flipped)
    for s in range(64):
        x, y, w, h = g.square_rect(s)
        assert (w, h) == (50, 50)
        assert g.square_at(x, y) == s  # top-left pixel belongs to the square
        assert g.square_at(x + 49.9, y + 49.9) == s
        assert g.square_at(*g.square_center(s)) == s


def test_points_outside_the_board() -> None:
    g = BoardGeometry(10, 20, 50)
    for point in [(9.9, 30), (30, 19.9), (410, 30), (30, 420), (-500, -500)]:
        assert g.square_at(*point) is None
    assert g.square_at(10, 20) == sq("a8")
    assert g.square_at(409.9, 419.9) == sq("h1")


def test_promotion_chooser_extends_towards_the_centre() -> None:
    # White promotes on e8: top row when White is at the bottom, chooser goes down.
    assert promotion_cells(sq("e8"), False) == [(4, 0), (4, 1), (4, 2), (4, 3)]
    # Black promotes on d1 with White at the bottom: bottom row, chooser goes up.
    assert promotion_cells(sq("d1"), False) == [(3, 7), (3, 6), (3, 5), (3, 4)]
    # Flipped board: Black's d1 is at the top.
    assert promotion_cells(sq("d1"), True) == [(4, 0), (4, 1), (4, 2), (4, 3)]
