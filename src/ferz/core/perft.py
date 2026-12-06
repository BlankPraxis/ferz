"""Perft: count leaf nodes of the legal move tree, used to verify move generation."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ferz.core.move import move_to_uci

if TYPE_CHECKING:
    from ferz.core.position import Position


def perft(pos: Position, depth: int) -> int:
    """Number of leaf nodes at ``depth`` plies (bulk-counted at the last ply)."""
    if depth <= 0:
        return 1
    moves = pos.gen_legal()
    if depth == 1:
        return len(moves)
    total = 0
    make = pos.make
    unmake = pos.unmake
    for move in moves:
        make(move)
        total += perft(pos, depth - 1)
        unmake()
    return total


def perft_divide(pos: Position, depth: int) -> dict[str, int]:
    """Leaf-node counts per root move, keyed by UCI notation (sorted by move text)."""
    if depth < 1:
        raise ValueError("perft divide requires depth >= 1")
    result: dict[str, int] = {}
    for move in pos.gen_legal():
        pos.make(move)
        result[move_to_uci(move)] = perft(pos, depth - 1)
        pos.unmake()
    return dict(sorted(result.items()))
