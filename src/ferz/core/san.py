"""Standard Algebraic Notation (SAN) for legal moves.

SAN is generated from the position *before* the move. Disambiguation looks only at other legal
moves of the same piece kind to the same square (FIDE Laws, Appendix C): the origin file is added
if it identifies the piece, otherwise the rank, otherwise both. The check (``+``) or checkmate
(``#``) suffix is determined by playing the move. Castling is ``O-O`` / ``O-O-O``, promotion
``e8=Q``. Pawn captures always name the origin file (``exd5``), and en passant has no suffix.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from ferz.core.constants import FILE_NAMES, PAWN, RANK_NAMES, SQUARE_NAMES
from ferz.core.move import FLAG_CASTLE, FLAG_EN_PASSANT

if TYPE_CHECKING:
    from ferz.core.position import Position

_PIECE_LETTERS: Final = ".PNBRQK"  # index by piece type


def move_to_san(position: Position, move: int) -> str:
    """SAN of the legal encoded ``move`` in ``position`` (which is left unchanged)."""
    from_sq = move & 63
    to_sq = (move >> 6) & 63
    promotion = (move >> 12) & 7
    flag = move >> 15
    board = position.board
    piece = board[from_sq]
    kind = piece & 7

    if flag == FLAG_CASTLE:
        san = "O-O" if to_sq > from_sq else "O-O-O"
    else:
        capture = board[to_sq] != 0 or flag == FLAG_EN_PASSANT
        if kind == PAWN:
            san = FILE_NAMES[from_sq & 7] + "x" if capture else ""
            san += SQUARE_NAMES[to_sq]
            if promotion:
                san += "=" + _PIECE_LETTERS[promotion]
        else:
            san = _PIECE_LETTERS[kind]
            rivals = [
                m & 63
                for m in position.gen_legal()
                if m != move and (m >> 6) & 63 == to_sq and board[m & 63] == piece
            ]
            if rivals:
                same_file = any(s & 7 == from_sq & 7 for s in rivals)
                same_rank = any(s >> 3 == from_sq >> 3 for s in rivals)
                if not same_file:
                    san += FILE_NAMES[from_sq & 7]
                elif not same_rank:
                    san += RANK_NAMES[from_sq >> 3]
                else:
                    san += SQUARE_NAMES[from_sq]
            if capture:
                san += "x"
            san += SQUARE_NAMES[to_sq]

    position.make(move)
    try:
        if position.in_check():
            san += "+" if position.gen_legal() else "#"
    finally:
        position.unmake()
    return san
