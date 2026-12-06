"""Bitboard helpers and geometric lookup tables.

A bitboard is a Python ``int`` whose bit *n* is set when square *n* is in the set. Python ints are
unbounded, so any operation that could set bits above 63 (left shifts, bitwise NOT) must be masked
with :data:`FULL`. All tables in this module are computed once at import time.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Final

FULL: Final = (1 << 64) - 1
EMPTY_BB: Final = 0

FILE_A: Final = 0x0101010101010101
FILE_B: Final = FILE_A << 1
FILE_G: Final = FILE_A << 6
FILE_H: Final = FILE_A << 7
FILES: Final = tuple(FILE_A << f for f in range(8))

RANK_1: Final = 0xFF
RANK_2: Final = RANK_1 << 8
RANK_3: Final = RANK_1 << 16
RANK_4: Final = RANK_1 << 24
RANK_5: Final = RANK_1 << 32
RANK_6: Final = RANK_1 << 40
RANK_7: Final = RANK_1 << 48
RANK_8: Final = RANK_1 << 56
RANKS: Final = tuple(RANK_1 << (8 * r) for r in range(8))

LIGHT_SQUARES: Final = 0x55AA55AA55AA55AA
DARK_SQUARES: Final = 0xAA55AA55AA55AA55

NOT_FILE_A: Final = FULL ^ FILE_A
NOT_FILE_H: Final = FULL ^ FILE_H

SQUARE_BB: Final = tuple(1 << sq for sq in range(64))


def popcount(bb: int) -> int:
    """Number of set bits."""
    return bb.bit_count()


def lsb(bb: int) -> int:
    """Index of the least significant set bit. ``bb`` must be non-zero."""
    return (bb & -bb).bit_length() - 1


def msb(bb: int) -> int:
    """Index of the most significant set bit. ``bb`` must be non-zero."""
    return bb.bit_length() - 1


def iter_squares(bb: int) -> Iterator[int]:
    """Yield the indices of set bits from low to high.

    Hot loops inline this pattern instead of calling the generator.
    """
    while bb:
        low = bb & -bb
        yield low.bit_length() - 1
        bb ^= low


def to_string(bb: int) -> str:
    """Render a bitboard as an 8x8 grid (rank 8 at the top) for debugging."""
    rows = []
    for rank in range(7, -1, -1):
        rows.append(" ".join("1" if bb >> (rank * 8 + f) & 1 else "." for f in range(8)))
    return "\n".join(rows)


# Direction vectors as (file delta, rank delta).
ROOK_DIRECTIONS: Final = ((1, 0), (-1, 0), (0, 1), (0, -1))
BISHOP_DIRECTIONS: Final = ((1, 1), (1, -1), (-1, 1), (-1, -1))


def _ray(sq: int, df: int, dr: int) -> list[int]:
    """Squares from ``sq`` (exclusive) to the board edge in direction (df, dr)."""
    f, r = sq & 7, sq >> 3
    out = []
    f += df
    r += dr
    while 0 <= f < 8 and 0 <= r < 8:
        out.append(r * 8 + f)
        f += df
        r += dr
    return out


def _build_between_and_line() -> tuple[list[list[int]], list[list[int]]]:
    between = [[0] * 64 for _ in range(64)]
    line = [[0] * 64 for _ in range(64)]
    for a in range(64):
        for df, dr in ROOK_DIRECTIONS + BISHOP_DIRECTIONS:
            ray = _ray(a, df, dr)
            back = _ray(a, -df, -dr)
            full_line = (1 << a) | sum(1 << s for s in ray) | sum(1 << s for s in back)
            acc = 0
            for b in ray:
                between[a][b] = acc
                line[a][b] = full_line
                acc |= 1 << b
    return between, line


_BETWEEN_LINE = _build_between_and_line()
BETWEEN: Final = _BETWEEN_LINE[0]
LINE: Final = _BETWEEN_LINE[1]
"""``BETWEEN[a][b]``: squares strictly between aligned squares a and b (else 0).
``LINE[a][b]``: the full line through aligned squares a and b, including both (else 0)."""
