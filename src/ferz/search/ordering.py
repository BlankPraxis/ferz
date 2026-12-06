"""Move-ordering support: piece values for MVV-LVA and static exchange evaluation (SEE)."""

from __future__ import annotations

from typing import Final

from ferz.core.attacks import (
    BISHOP_MASK,
    BISHOP_TABLE,
    ROOK_FILE_MASK,
    ROOK_FILE_TABLE,
    ROOK_RANK_MASK,
    ROOK_RANK_TABLE,
)
from ferz.core.constants import BISHOP, KING, KNIGHT, PAWN, QUEEN, ROOK, WHITE
from ferz.core.move import FLAG_CASTLE, FLAG_EN_PASSANT
from ferz.core.movegen import attackers_to
from ferz.core.position import Position

SEE_VALUES: Final = (0, 100, 320, 330, 500, 900, 20000)
"""Piece values by piece type for exchange evaluation (king effectively infinite)."""

_PIECE_ORDER: Final = (PAWN, KNIGHT, BISHOP, ROOK, QUEEN, KING)


def see_ge(pos: Position, move: int, threshold: int = 0) -> bool:
    """Is the static exchange value of ``move`` at least ``threshold``?

    Plays out the sequence of captures on the destination square, each side always recapturing
    with its least valuable attacker (x-ray attackers behind moved sliders are revealed).
    Pins are ignored. Castling counts as 0; promotions are treated as ordinary pawn moves.
    """
    flag = move >> 15
    if flag == FLAG_CASTLE:
        return threshold <= 0
    board = pos.board
    bb = pos.bb
    frm = move & 63
    to = (move >> 6) & 63
    us = pos.side
    victim = PAWN if flag == FLAG_EN_PASSANT else board[to] & 7
    swap = SEE_VALUES[victim] - threshold
    if swap < 0:
        return False
    swap = SEE_VALUES[board[frm] & 7] - swap
    if swap <= 0:
        return True

    occupied = (pos.occ[0] | pos.occ[1]) ^ (1 << frm) ^ (1 << to)
    if flag == FLAG_EN_PASSANT:
        occupied ^= 1 << (to - 8 if us == WHITE else to + 8)
    attackers = (attackers_to(bb, to, 0, occupied) | attackers_to(bb, to, 1, occupied)) & occupied
    diagonal = bb[BISHOP] | bb[BISHOP | 8] | bb[QUEEN] | bb[QUEEN | 8]
    orthogonal = bb[ROOK] | bb[ROOK | 8] | bb[QUEEN] | bb[QUEEN | 8]
    side = us
    result = 1
    while True:
        side ^= 1
        attackers &= occupied
        mine = attackers & pos.occ[side]
        if not mine:
            break
        result ^= 1
        o = side << 3
        for piece_type in _PIECE_ORDER:
            candidates = mine & bb[piece_type | o]
            if candidates:
                break
        else:  # pragma: no cover - mine is non-empty so some type matches
            break
        if piece_type == KING:
            # The king may only capture if the opponent has no attackers left.
            if attackers & pos.occ[side ^ 1]:
                result ^= 1
            break
        swap = SEE_VALUES[piece_type] - swap
        if swap < result:
            break
        occupied ^= candidates & -candidates
        if piece_type in (PAWN, BISHOP, QUEEN):
            attackers |= BISHOP_TABLE[to][occupied & BISHOP_MASK[to]] & diagonal
        if piece_type in (ROOK, QUEEN):
            attackers |= (
                ROOK_RANK_TABLE[to][occupied & ROOK_RANK_MASK[to]]
                | ROOK_FILE_TABLE[to][occupied & ROOK_FILE_MASK[to]]
            ) & orthogonal
    return bool(result)


def see_value(pos: Position, move: int) -> int:
    """Exact SEE value by binary search over ``see_ge`` (used in tests and diagnostics)."""
    low, high = -SEE_VALUES[QUEEN] * 2, SEE_VALUES[QUEEN] * 2
    while low < high:
        mid = (low + high + 1) // 2
        if see_ge(pos, move, mid):
            low = mid
        else:
            high = mid - 1
    return low
