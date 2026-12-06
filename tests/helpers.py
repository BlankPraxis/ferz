"""Exhaustive search helpers used as oracles in tests."""

from __future__ import annotations

from collections.abc import Callable

from ferz.core.position import Position
from ferz.search.search import MATE, _is_draw


def minimax(pos: Position, depth: int, evaluator: Callable[[Position], int], ply: int = 0) -> int:
    """Plain negamax without pruning, mirroring the leaf rules of the baseline search."""
    if ply > 0 and _is_draw(pos):
        return 0
    moves = pos.gen_legal()
    if not moves:
        return -MATE + ply if pos.in_check() else 0
    if depth == 0:
        return evaluator(pos)
    best = -MATE - 1
    for move in moves:
        pos.make(move)
        best = max(best, -minimax(pos, depth - 1, evaluator, ply + 1))
        pos.unmake()
    return best


def forces_mate(pos: Position, moves_left: int) -> bool:
    """Can the side to move force checkmate within ``moves_left`` of its own moves?"""
    if moves_left == 0:
        return False
    for move in pos.gen_legal():
        pos.make(move)
        try:
            replies = pos.gen_legal()
            if not replies:
                if pos.in_check():
                    return True
                continue
            if moves_left > 1 and all(
                _reply_loses(pos, reply, moves_left - 1) for reply in replies
            ):
                return True
        finally:
            pos.unmake()
    return False


def _reply_loses(pos: Position, reply: int, moves_left: int) -> bool:
    pos.make(reply)
    try:
        return forces_mate(pos, moves_left)
    finally:
        pos.unmake()
