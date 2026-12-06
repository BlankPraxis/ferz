"""Integer move encoding.

Layout of a move ``int``::

    bits  0-5   from square
    bits  6-11  to square
    bits 12-14  promotion piece type (0 = none, KNIGHT..QUEEN otherwise)
    bits 15-16  flag: FLAG_NORMAL, FLAG_DOUBLE_PUSH, FLAG_CASTLE, FLAG_EN_PASSANT

Captures are not encoded: the captured piece is read from the board (or implied by the en-passant
flag). Castling is encoded as the king's move (e1g1, e1c1, e8g8, e8c8), matching UCI.
``NULL_MOVE`` (0) is never a legal move because from == to.
"""

from __future__ import annotations

from typing import Final

from ferz.core.constants import FILE_NAMES, PIECE_TYPE_SYMBOLS, RANK_NAMES, SQUARE_NAMES

FLAG_NORMAL: Final = 0
FLAG_DOUBLE_PUSH: Final = 1
FLAG_CASTLE: Final = 2
FLAG_EN_PASSANT: Final = 3

NULL_MOVE: Final = 0

_PROMOTION_FROM_SYMBOL: Final = {"n": 2, "b": 3, "r": 4, "q": 5}


def encode_move(from_sq: int, to_sq: int, promotion: int = 0, flag: int = FLAG_NORMAL) -> int:
    return from_sq | (to_sq << 6) | (promotion << 12) | (flag << 15)


def move_from(move: int) -> int:
    return move & 63


def move_to(move: int) -> int:
    return (move >> 6) & 63


def move_promotion(move: int) -> int:
    return (move >> 12) & 7


def move_flag(move: int) -> int:
    return move >> 15


def move_to_uci(move: int) -> str:
    """UCI coordinate notation, e.g. ``"e2e4"`` or ``"e7e8q"``; ``"0000"`` for the null move."""
    if move == NULL_MOVE:
        return "0000"
    text = SQUARE_NAMES[move & 63] + SQUARE_NAMES[(move >> 6) & 63]
    promotion = (move >> 12) & 7
    if promotion:
        text += PIECE_TYPE_SYMBOLS[promotion]
    return text


def parse_uci_squares(text: str) -> tuple[int, int, int]:
    """Syntactically parse UCI notation into ``(from, to, promotion_type)``.

    Does not check legality; use ``Position.parse_uci`` for that. Raises ``ValueError``.
    """
    if len(text) not in (4, 5):
        raise ValueError(f"invalid UCI move: {text!r}")
    f1, r1, f2, r2 = text[0], text[1], text[2], text[3]
    if f1 not in FILE_NAMES or f2 not in FILE_NAMES or r1 not in RANK_NAMES or r2 not in RANK_NAMES:
        raise ValueError(f"invalid UCI move: {text!r}")
    from_sq = FILE_NAMES.index(f1) + 8 * RANK_NAMES.index(r1)
    to_sq = FILE_NAMES.index(f2) + 8 * RANK_NAMES.index(r2)
    promotion = 0
    if len(text) == 5:
        if text[4] not in _PROMOTION_FROM_SYMBOL:
            raise ValueError(f"invalid promotion piece in UCI move: {text!r}")
        promotion = _PROMOTION_FROM_SYMBOL[text[4]]
    if from_sq == to_sq:
        raise ValueError(f"invalid UCI move (from == to): {text!r}")
    return from_sq, to_sq, promotion
