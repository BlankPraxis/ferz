"""Fundamental chess constants: colours, piece codes, squares and castling rights.

Square indexing is little-endian rank-file: a1=0, b1=1, ..., h1=7, a2=8, ..., h8=63.
A piece code packs the piece type and colour: ``piece = piece_type | (color << 3)``,
so white pieces are 1..6 and black pieces are 9..14; 0 means "empty square".
"""

from __future__ import annotations

from typing import Final

WHITE: Final = 0
BLACK: Final = 1
COLOR_NAMES: Final = ("white", "black")

# Piece types.
NO_PIECE_TYPE: Final = 0
PAWN: Final = 1
KNIGHT: Final = 2
BISHOP: Final = 3
ROOK: Final = 4
QUEEN: Final = 5
KING: Final = 6
PIECE_TYPES: Final = (PAWN, KNIGHT, BISHOP, ROOK, QUEEN, KING)

# Piece codes.
EMPTY: Final = 0
W_PAWN: Final = PAWN
W_KNIGHT: Final = KNIGHT
W_BISHOP: Final = BISHOP
W_ROOK: Final = ROOK
W_QUEEN: Final = QUEEN
W_KING: Final = KING
B_PAWN: Final = PAWN | 8
B_KNIGHT: Final = KNIGHT | 8
B_BISHOP: Final = BISHOP | 8
B_ROOK: Final = ROOK | 8
B_QUEEN: Final = QUEEN | 8
B_KING: Final = KING | 8
PIECES: Final = (
    W_PAWN, W_KNIGHT, W_BISHOP, W_ROOK, W_QUEEN, W_KING,
    B_PAWN, B_KNIGHT, B_BISHOP, B_ROOK, B_QUEEN, B_KING,
)  # fmt: skip
PIECE_CODE_LIMIT: Final = 15  # size of arrays indexed by piece code

PIECE_SYMBOLS: Final = ".PNBRQK..pnbrqk"  # index by piece code
PIECE_FROM_SYMBOL: Final = {c: i for i, c in enumerate(PIECE_SYMBOLS) if c != "."}
PIECE_TYPE_SYMBOLS: Final = ".pnbrqk"  # index by piece type (lower case)
UNICODE_PIECES: Final = {
    W_PAWN: "♙", W_KNIGHT: "♘", W_BISHOP: "♗", W_ROOK: "♖", W_QUEEN: "♕", W_KING: "♔",
    B_PAWN: "♟", B_KNIGHT: "♞", B_BISHOP: "♝", B_ROOK: "♜", B_QUEEN: "♛", B_KING: "♚",
}  # fmt: skip


def make_piece(color: int, piece_type: int) -> int:
    """Return the piece code for ``piece_type`` of ``color``."""
    return piece_type | (color << 3)


def piece_color(piece: int) -> int:
    """Return the colour of a (non-empty) piece code."""
    return piece >> 3


def piece_type(piece: int) -> int:
    """Return the piece type of a piece code (0 for empty)."""
    return piece & 7


# Squares.
NO_SQUARE: Final = -1
FILE_NAMES: Final = "abcdefgh"
RANK_NAMES: Final = "12345678"
SQUARE_NAMES: Final = tuple(f + r for r in RANK_NAMES for f in FILE_NAMES)
(
    A1, B1, C1, D1, E1, F1, G1, H1,
    A2, B2, C2, D2, E2, F2, G2, H2,
    A3, B3, C3, D3, E3, F3, G3, H3,
    A4, B4, C4, D4, E4, F4, G4, H4,
    A5, B5, C5, D5, E5, F5, G5, H5,
    A6, B6, C6, D6, E6, F6, G6, H6,
    A7, B7, C7, D7, E7, F7, G7, H7,
    A8, B8, C8, D8, E8, F8, G8, H8,
) = range(64)  # fmt: skip


def square(file: int, rank: int) -> int:
    """Return the square index for 0-based ``file`` and ``rank``."""
    return rank * 8 + file


def square_file(sq: int) -> int:
    return sq & 7


def square_rank(sq: int) -> int:
    return sq >> 3


def square_name(sq: int) -> str:
    return SQUARE_NAMES[sq]


def parse_square(name: str) -> int:
    """Parse an algebraic square name such as ``"e4"``; raise ``ValueError`` if malformed."""
    if len(name) != 2 or name[0] not in FILE_NAMES or name[1] not in RANK_NAMES:
        raise ValueError(f"invalid square name: {name!r}")
    return square(FILE_NAMES.index(name[0]), RANK_NAMES.index(name[1]))


def mirror_square(sq: int) -> int:
    """Flip a square vertically (a1 <-> a8)."""
    return sq ^ 56


# Castling rights bitmask.
CASTLE_WK: Final = 1
CASTLE_WQ: Final = 2
CASTLE_BK: Final = 4
CASTLE_BQ: Final = 8
CASTLE_ALL: Final = 15

STARTING_FEN: Final = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
