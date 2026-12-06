"""Ply <-> table-cell mapping of the move list (pure functions; Qt is imported but not run)."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from ferz import BLACK, WHITE
from ferz.gui.widgets.move_list import cell_of, ply_at


def test_white_first() -> None:
    assert cell_of(1, WHITE) == (0, 1)  # 1. e4
    assert cell_of(2, WHITE) == (0, 2)  # 1... e5
    assert cell_of(3, WHITE) == (1, 1)
    assert ply_at(0, 1, WHITE) == 1 and ply_at(1, 2, WHITE) == 4


def test_black_first_leaves_the_first_white_cell_empty() -> None:
    assert cell_of(1, BLACK) == (0, 2)  # 1... e5
    assert cell_of(2, BLACK) == (1, 1)
    assert ply_at(0, 1, BLACK) == 0  # the empty "…" cell
    assert ply_at(0, 2, BLACK) == 1


@pytest.mark.parametrize("side", [WHITE, BLACK])
def test_round_trip(side: int) -> None:
    for ply in range(1, 200):
        assert ply_at(*cell_of(ply, side), side) == ply
