"""Perft against published node counts (fast subset by default, everything with -m slow)."""

from __future__ import annotations

import chess
import pytest

from ferz.core.perft import perft, perft_divide
from ferz.core.position import Position
from tests.perft.positions import PERFT_POSITIONS

FAST_LIMIT = 250_000

FAST_CASES = [
    pytest.param(fen, depth, nodes, id=f"{name}-d{depth}")
    for name, fen, counts in PERFT_POSITIONS
    for depth, nodes in counts.items()
    if nodes <= FAST_LIMIT
]
SLOW_CASES = [
    pytest.param(fen, depth, nodes, id=f"{name}-d{depth}")
    for name, fen, counts in PERFT_POSITIONS
    for depth, nodes in counts.items()
    if FAST_LIMIT < nodes <= 20_000_000
]


@pytest.mark.parametrize(("fen", "depth", "nodes"), FAST_CASES)
def test_perft_fast(fen: str, depth: int, nodes: int) -> None:
    pos = Position(fen)
    assert perft(pos, depth) == nodes
    assert pos.fen() == fen  # search left the position untouched


@pytest.mark.slow
@pytest.mark.parametrize(("fen", "depth", "nodes"), SLOW_CASES)
def test_perft_slow(fen: str, depth: int, nodes: int) -> None:
    assert perft(Position(fen), depth) == nodes


@pytest.mark.slow
def test_perft_startpos_depth_6() -> None:
    assert perft(Position(), 6) == 119_060_324


def _chess_divide(board: chess.Board, depth: int) -> dict[str, int]:
    def count(b: chess.Board, d: int) -> int:
        if d == 1:
            return int(b.legal_moves.count())
        total = 0
        for m in b.legal_moves:
            b.push(m)
            total += count(b, d - 1)
            b.pop()
        return total

    result = {}
    for move in board.legal_moves:
        board.push(move)
        result[move.uci()] = count(board, depth - 1) if depth > 1 else 1
        board.pop()
    return result


@pytest.mark.parametrize(("name", "fen"), [(n, f) for n, f, _ in PERFT_POSITIONS])
def test_divide_matches_python_chess_depth_2(name: str, fen: str) -> None:
    """Every reference position, including the deep-only special cases, at a cheap depth."""
    assert perft_divide(Position(fen), 2) == _chess_divide(chess.Board(fen), 2), name


def test_divide_sums_to_perft() -> None:
    pos = Position()
    divide = perft_divide(pos, 3)
    assert len(divide) == 20
    assert sum(divide.values()) == 8902
    assert divide["e2e4"] == 600
    with pytest.raises(ValueError):
        perft_divide(pos, 0)


def test_perft_depth_zero_is_one() -> None:
    assert perft(Position(), 0) == 1
