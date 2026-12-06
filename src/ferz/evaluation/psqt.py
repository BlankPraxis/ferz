"""Material values and piece-square tables (pure data, no package imports besides constants).

``ferz.core.position`` maintains incrementally-updated sums of these tables, so this module must
stay free of imports from the rest of ``ferz`` except ``ferz.core.constants``.

Tables are written from White's point of view with **rank 8 at the top**, exactly as a board
diagram is read; ``_to_index_order`` flips them into a1=0 order. Black uses the vertically
mirrored square. The values were written for this project from general chess principles
(centralisation, development, king shelter in the middlegame, king activity in the endgame);
they are not copied from another engine.

All values are centipawns. ``PSQT_MG[piece][sq]`` / ``PSQT_EG[piece][sq]`` include the material
value and are signed: positive for White pieces, negative for Black pieces.
"""

from __future__ import annotations

from typing import Final

from ferz.core.constants import BISHOP, KING, KNIGHT, PAWN, PIECE_CODE_LIMIT, QUEEN, ROOK

# Material values (middlegame, endgame). Kings carry no material value.
MATERIAL_MG: Final = (0, 100, 320, 330, 500, 900, 0)
MATERIAL_EG: Final = (0, 120, 290, 320, 530, 940, 0)

# Game phase contribution per piece type; 24 = full opening material.
PHASE_WEIGHTS: Final = (0, 0, 1, 1, 2, 4, 0)
MAX_PHASE: Final = 24

# fmt: off
_PAWN_MG = (
      0,   0,   0,   0,   0,   0,   0,   0,
     25,  25,  25,  25,  25,  25,  25,  25,
     10,  10,  15,  20,  20,  15,  10,  10,
      2,   2,   8,  18,  18,   8,   2,   2,
      0,   0,   5,  15,  15,   5,   0,   0,
      2,  -2,  -4,   4,   4,  -4,  -2,   2,
      0,   4,   4, -12, -12,   4,   4,   0,
      0,   0,   0,   0,   0,   0,   0,   0,
)
_PAWN_EG = (
      0,   0,   0,   0,   0,   0,   0,   0,
     35,  35,  35,  35,  35,  35,  35,  35,
     22,  22,  22,  22,  22,  22,  22,  22,
     12,  12,  12,  12,  12,  12,  12,  12,
      6,   6,   6,   6,   6,   6,   6,   6,
      2,   2,   2,   2,   2,   2,   2,   2,
      0,   0,   0,   0,   0,   0,   0,   0,
      0,   0,   0,   0,   0,   0,   0,   0,
)
_KNIGHT_MG = (
    -50, -35, -25, -20, -20, -25, -35, -50,
    -35, -15,   0,   5,   5,   0, -15, -35,
    -20,   5,  12,  18,  18,  12,   5, -20,
    -15,   8,  18,  25,  25,  18,   8, -15,
    -15,   5,  15,  22,  22,  15,   5, -15,
    -20,   2,  10,  12,  12,  10,   2, -20,
    -30, -15,   0,   3,   3,   0, -15, -30,
    -50, -25, -25, -20, -20, -25, -25, -50,
)
_KNIGHT_EG = (
    -40, -25, -15, -10, -10, -15, -25, -40,
    -25, -10,   0,   5,   5,   0, -10, -25,
    -15,   0,  10,  15,  15,  10,   0, -15,
    -10,   5,  15,  20,  20,  15,   5, -10,
    -10,   5,  15,  20,  20,  15,   5, -10,
    -15,   0,  10,  15,  15,  10,   0, -15,
    -25, -10,   0,   5,   5,   0, -10, -25,
    -40, -25, -15, -10, -10, -15, -25, -40,
)
_BISHOP_MG = (
    -20, -10, -10, -10, -10, -10, -10, -20,
    -10,   0,   0,   0,   0,   0,   0, -10,
    -10,   0,   5,  10,  10,   5,   0, -10,
    -10,   5,   5,  10,  10,   5,   5, -10,
    -10,   0,  10,  10,  10,  10,   0, -10,
    -10,  10,  10,  10,  10,  10,  10, -10,
    -10,  12,   0,   5,   5,   0,  12, -10,
    -20, -10, -12, -10, -10, -12, -10, -20,
)
_BISHOP_EG = (
    -15, -10,  -8,  -5,  -5,  -8, -10, -15,
    -10,  -3,   0,   2,   2,   0,  -3, -10,
     -8,   0,   5,   6,   6,   5,   0,  -8,
     -5,   2,   6,  10,  10,   6,   2,  -5,
     -5,   2,   6,  10,  10,   6,   2,  -5,
     -8,   0,   5,   6,   6,   5,   0,  -8,
    -10,  -3,   0,   2,   2,   0,  -3, -10,
    -15, -10,  -8,  -5,  -5,  -8, -10, -15,
)
_ROOK_MG = (
      5,   5,   5,   5,   5,   5,   5,   5,
     15,  20,  20,  20,  20,  20,  20,  15,
     -5,   0,   0,   0,   0,   0,   0,  -5,
     -5,   0,   0,   0,   0,   0,   0,  -5,
     -5,   0,   0,   0,   0,   0,   0,  -5,
     -5,   0,   0,   0,   0,   0,   0,  -5,
     -8,  -3,   0,   0,   0,   0,  -3,  -8,
     -5,  -3,   2,   8,   8,   5,  -3,  -5,
)
_ROOK_EG = (
      5,   5,   5,   5,   5,   5,   5,   5,
     10,  10,  10,  10,  10,  10,  10,  10,
      0,   0,   0,   0,   0,   0,   0,   0,
      0,   0,   0,   0,   0,   0,   0,   0,
      0,   0,   0,   0,   0,   0,   0,   0,
      0,   0,   0,   0,   0,   0,   0,   0,
      0,   0,   0,   0,   0,   0,   0,   0,
      0,   0,   0,   0,   0,   0,   0,   0,
)
_QUEEN_MG = (
    -20, -10, -10,  -5,  -5, -10, -10, -20,
    -10,   0,   0,   0,   0,   0,   0, -10,
    -10,   0,   5,   5,   5,   5,   0, -10,
     -5,   0,   5,   5,   5,   5,   0,  -5,
     -5,   0,   5,   5,   5,   5,   0,  -5,
    -10,   2,   5,   5,   5,   5,   0, -10,
    -10,   0,   2,   0,   0,   0,   0, -10,
    -20, -10, -10,  -2,  -5, -10, -10, -20,
)
_QUEEN_EG = (
    -20, -10,  -8,  -5,  -5,  -8, -10, -20,
    -10,  -3,   0,   2,   2,   0,  -3, -10,
     -8,   0,   8,  10,  10,   8,   0,  -8,
     -5,   2,  10,  15,  15,  10,   2,  -5,
     -5,   2,  10,  15,  15,  10,   2,  -5,
     -8,   0,   8,  10,  10,   8,   0,  -8,
    -10,  -3,   0,   2,   2,   0,  -3, -10,
    -20, -10,  -8,  -5,  -5,  -8, -10, -20,
)
_KING_MG = (
    -40, -50, -50, -60, -60, -50, -50, -40,
    -40, -50, -50, -60, -60, -50, -50, -40,
    -40, -50, -50, -60, -60, -50, -50, -40,
    -40, -50, -50, -60, -60, -50, -50, -40,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -20, -30, -30, -40, -40, -30, -30, -20,
      5,   5, -10, -20, -20, -10,   5,   5,
     15,  30,  10, -10,   0,  -5,  30,  15,
)
_KING_EG = (
    -50, -35, -25, -20, -20, -25, -35, -50,
    -30, -15,  -5,   0,   0,  -5, -15, -30,
    -25,  -5,  15,  25,  25,  15,  -5, -25,
    -20,   0,  25,  35,  35,  25,   0, -20,
    -20,   0,  25,  35,  35,  25,   0, -20,
    -25,  -5,  15,  25,  25,  15,  -5, -25,
    -30, -15,  -5,   0,   0,  -5, -15, -30,
    -50, -35, -25, -20, -20, -25, -35, -50,
)
# fmt: on


def _to_index_order(table: tuple[int, ...]) -> list[int]:
    """Convert a diagram-ordered table (a8..h8 first) into a1=0 index order."""
    assert len(table) == 64
    return [table[(7 - (sq >> 3)) * 8 + (sq & 7)] for sq in range(64)]


PST_MG: Final = {
    PAWN: _to_index_order(_PAWN_MG),
    KNIGHT: _to_index_order(_KNIGHT_MG),
    BISHOP: _to_index_order(_BISHOP_MG),
    ROOK: _to_index_order(_ROOK_MG),
    QUEEN: _to_index_order(_QUEEN_MG),
    KING: _to_index_order(_KING_MG),
}
PST_EG: Final = {
    PAWN: _to_index_order(_PAWN_EG),
    KNIGHT: _to_index_order(_KNIGHT_EG),
    BISHOP: _to_index_order(_BISHOP_EG),
    ROOK: _to_index_order(_ROOK_EG),
    QUEEN: _to_index_order(_QUEEN_EG),
    KING: _to_index_order(_KING_EG),
}


def _combined(pst: dict[int, list[int]], material: tuple[int, ...]) -> list[list[int]]:
    out = [[0] * 64 for _ in range(PIECE_CODE_LIMIT)]
    for ptype, table in pst.items():
        for sq in range(64):
            out[ptype][sq] = material[ptype] + table[sq]
            out[ptype | 8][sq] = -(material[ptype] + table[sq ^ 56])
    return out


PSQT_MG: Final = _combined(PST_MG, MATERIAL_MG)
PSQT_EG: Final = _combined(PST_EG, MATERIAL_EG)
PHASE: Final = [PHASE_WEIGHTS[code & 7] if code & 7 <= 6 else 0 for code in range(PIECE_CODE_LIMIT)]
"""``PHASE[piece]``: phase weight indexed by piece code (colour-independent)."""
