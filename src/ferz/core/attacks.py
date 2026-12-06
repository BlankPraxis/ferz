"""Precomputed attack tables.

Leaper attacks (pawn, knight, king) are plain per-square lists.

Slider attacks use per-square dictionaries keyed by the *relevant* occupancy (the blockers that
can actually affect the result, edge squares excluded):

* bishops: ``BISHOP_TABLE[sq][occ & BISHOP_MASK[sq]]`` (5,248 entries in total);
* rooks: the rank and the file are looked up separately and OR-ed together
  (``ROOK_RANK_TABLE`` / ``ROOK_FILE_TABLE``, at most 64 entries per square each), which keeps
  table construction fast compared with a full 102,400-entry rook table.

Attack sets include the first blocker in each direction regardless of its colour; callers mask
out their own pieces. See ``docs/DECISIONS.md`` (D4) for the rationale.
"""

from __future__ import annotations

from typing import Final

from ferz.core.bitboard import BISHOP_DIRECTIONS, ROOK_DIRECTIONS


def _leaper_table(deltas: tuple[tuple[int, int], ...]) -> list[int]:
    table = []
    for sq in range(64):
        f, r = sq & 7, sq >> 3
        bb = 0
        for df, dr in deltas:
            nf, nr = f + df, r + dr
            if 0 <= nf < 8 and 0 <= nr < 8:
                bb |= 1 << (nr * 8 + nf)
        table.append(bb)
    return table


KNIGHT_ATTACKS: Final = _leaper_table(
    ((1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2))
)
KING_ATTACKS: Final = _leaper_table(
    ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1))
)
PAWN_ATTACKS: Final = (
    _leaper_table(((-1, 1), (1, 1))),  # squares a white pawn on sq attacks
    _leaper_table(((-1, -1), (1, -1))),  # squares a black pawn on sq attacks
)
"""``PAWN_ATTACKS[color][sq]``. Note the inverse use: square ``sq`` is attacked by a white pawn
standing on any square of ``PAWN_ATTACKS[BLACK][sq]``."""


def slider_attacks_slow(sq: int, occupied: int, directions: tuple[tuple[int, int], ...]) -> int:
    """Reference ray-walking slider attack generation (used to build tables and in tests)."""
    attacks = 0
    for df, dr in directions:
        f, r = (sq & 7) + df, (sq >> 3) + dr
        while 0 <= f < 8 and 0 <= r < 8:
            bit = 1 << (r * 8 + f)
            attacks |= bit
            if occupied & bit:
                break
            f += df
            r += dr
    return attacks


def _relevant_mask(sq: int, directions: tuple[tuple[int, int], ...]) -> int:
    """Squares along the rays from ``sq`` excluding the final (edge) square of each ray."""
    mask = 0
    for df, dr in directions:
        f, r = (sq & 7) + df, (sq >> 3) + dr
        while 0 <= f + df < 8 and 0 <= r + dr < 8:
            mask |= 1 << (r * 8 + f)
            f += df
            r += dr
    return mask


def _subsets(mask: int) -> list[int]:
    """All subsets of ``mask`` (Carry-Rippler enumeration)."""
    out = []
    subset = 0
    while True:
        out.append(subset)
        subset = (subset - mask) & mask
        if subset == 0:
            return out


def _build_table(
    directions: tuple[tuple[int, int], ...],
) -> tuple[list[int], list[dict[int, int]]]:
    masks = []
    tables = []
    for sq in range(64):
        mask = _relevant_mask(sq, directions)
        masks.append(mask)
        tables.append({occ: slider_attacks_slow(sq, occ, directions) for occ in _subsets(mask)})
    return masks, tables


_BISHOP = _build_table(BISHOP_DIRECTIONS)
_ROOK_RANK = _build_table(((1, 0), (-1, 0)))
_ROOK_FILE = _build_table(((0, 1), (0, -1)))
BISHOP_MASK: Final = _BISHOP[0]
BISHOP_TABLE: Final = _BISHOP[1]
ROOK_RANK_MASK: Final = _ROOK_RANK[0]
ROOK_RANK_TABLE: Final = _ROOK_RANK[1]
ROOK_FILE_MASK: Final = _ROOK_FILE[0]
ROOK_FILE_TABLE: Final = _ROOK_FILE[1]

# Attacks on an empty board, used to find potential pinners / x-ray attackers cheaply.
BISHOP_RAYS: Final = [BISHOP_TABLE[sq][0] for sq in range(64)]
ROOK_RAYS: Final = [ROOK_RANK_TABLE[sq][0] | ROOK_FILE_TABLE[sq][0] for sq in range(64)]

assert all(ROOK_RAYS[sq] == slider_attacks_slow(sq, 0, ROOK_DIRECTIONS) for sq in range(64)), (
    "rook table construction is inconsistent"
)


def bishop_attacks(sq: int, occupied: int) -> int:
    return BISHOP_TABLE[sq][occupied & BISHOP_MASK[sq]]


def rook_attacks(sq: int, occupied: int) -> int:
    return (
        ROOK_RANK_TABLE[sq][occupied & ROOK_RANK_MASK[sq]]
        | ROOK_FILE_TABLE[sq][occupied & ROOK_FILE_MASK[sq]]
    )


def queen_attacks(sq: int, occupied: int) -> int:
    return bishop_attacks(sq, occupied) | rook_attacks(sq, occupied)
