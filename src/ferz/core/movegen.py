"""Legal move generation.

``generate_moves`` produces only legal moves, without make/unmake filtering:

1. Compute the pieces giving check (``checkers``). With two checkers only king moves are legal.
2. With one checker, non-king moves must land on the checker or on a square between the checker
   and the king (``target`` mask).
3. Compute absolutely pinned pieces: for each enemy slider that would see our king on an empty
   board, if exactly one piece stands between them and it is ours, that piece is pinned and may
   only move along ``LINE[king][piece]``.
4. King moves are verified with an attack test using the occupancy *without* the king, so the
   king cannot step backwards along a checking ray.
5. En passant is verified by an explicit attack test on the occupancy after the capture, which
   handles the horizontal-discovery case (both pawns leaving the king's rank) and all evasions.
6. Castling requires: rights, rook present, empty path, king not in check, and the transit and
   destination squares not attacked.

The code is written for CPython speed: module globals are aliased to locals, and set-bit
iteration is inlined (``low = bb & -bb``). Correctness is verified by perft and differential
tests against python-chess and a naive make/unmake generator (see ``tests/``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ferz.core.attacks import (
    BISHOP_MASK,
    BISHOP_RAYS,
    BISHOP_TABLE,
    KING_ATTACKS,
    KNIGHT_ATTACKS,
    PAWN_ATTACKS,
    ROOK_FILE_MASK,
    ROOK_FILE_TABLE,
    ROOK_RANK_MASK,
    ROOK_RANK_TABLE,
    ROOK_RAYS,
)
from ferz.core.bitboard import BETWEEN, FULL, LINE, NOT_FILE_A, NOT_FILE_H, RANK_1, RANK_3, RANK_6
from ferz.core.bitboard import RANK_8 as _RANK_8
from ferz.core.constants import (
    A1,
    A8,
    B1,
    B8,
    BISHOP,
    C1,
    C8,
    CASTLE_BK,
    CASTLE_BQ,
    CASTLE_WK,
    CASTLE_WQ,
    D1,
    D8,
    E1,
    E8,
    F1,
    F8,
    G1,
    G8,
    H1,
    H8,
    KING,
    KNIGHT,
    PAWN,
    QUEEN,
    ROOK,
    WHITE,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from ferz.core.position import Position

_PROMO_RANKS = RANK_1 | _RANK_8
_FLAG_DOUBLE = 1 << 15
_FLAG_CASTLE = 2 << 15
_FLAG_EP = 3 << 15
_Q = QUEEN << 12
_R = ROOK << 12
_B = BISHOP << 12
_N = KNIGHT << 12

_W_KS_EMPTY = (1 << F1) | (1 << G1)
_W_QS_EMPTY = (1 << B1) | (1 << C1) | (1 << D1)
_B_KS_EMPTY = (1 << F8) | (1 << G8)
_B_QS_EMPTY = (1 << B8) | (1 << C8) | (1 << D8)
_W_ROOK = ROOK
_B_ROOK = ROOK | 8
_W_KING = KING
_B_KING = KING | 8


def square_attacked(bb: list[int], sq: int, by: int, occupied: int) -> bool:
    """Is ``sq`` attacked by any piece of colour ``by`` given the ``occupied`` bitboard?"""
    o = by << 3
    return bool(
        KNIGHT_ATTACKS[sq] & bb[KNIGHT | o]
        or PAWN_ATTACKS[by ^ 1][sq] & bb[PAWN | o]
        or KING_ATTACKS[sq] & bb[KING | o]
        or BISHOP_TABLE[sq][occupied & BISHOP_MASK[sq]] & (bb[BISHOP | o] | bb[QUEEN | o])
        or (
            ROOK_RANK_TABLE[sq][occupied & ROOK_RANK_MASK[sq]]
            | ROOK_FILE_TABLE[sq][occupied & ROOK_FILE_MASK[sq]]
        )
        & (bb[ROOK | o] | bb[QUEEN | o])
    )


def attackers_to(bb: list[int], sq: int, by: int, occupied: int) -> int:
    """Bitboard of pieces of colour ``by`` attacking ``sq`` given ``occupied``."""
    o = by << 3
    return (
        (KNIGHT_ATTACKS[sq] & bb[KNIGHT | o])
        | (PAWN_ATTACKS[by ^ 1][sq] & bb[PAWN | o])
        | (KING_ATTACKS[sq] & bb[KING | o])
        | (BISHOP_TABLE[sq][occupied & BISHOP_MASK[sq]] & (bb[BISHOP | o] | bb[QUEEN | o]))
        | (
            (
                ROOK_RANK_TABLE[sq][occupied & ROOK_RANK_MASK[sq]]
                | ROOK_FILE_TABLE[sq][occupied & ROOK_FILE_MASK[sq]]
            )
            & (bb[ROOK | o] | bb[QUEEN | o])
        )
    )


def all_attackers_to(bb: list[int], sq: int, occupied: int) -> int:
    """Bitboard of pieces of both colours attacking ``sq`` given ``occupied``."""
    return (
        (KNIGHT_ATTACKS[sq] & (bb[KNIGHT] | bb[KNIGHT | 8]))
        | (PAWN_ATTACKS[1][sq] & bb[PAWN])
        | (PAWN_ATTACKS[0][sq] & bb[PAWN | 8])
        | (KING_ATTACKS[sq] & (bb[KING] | bb[KING | 8]))
        | (
            BISHOP_TABLE[sq][occupied & BISHOP_MASK[sq]]
            & (bb[BISHOP] | bb[QUEEN] | bb[BISHOP | 8] | bb[QUEEN | 8])
        )
        | (
            (
                ROOK_RANK_TABLE[sq][occupied & ROOK_RANK_MASK[sq]]
                | ROOK_FILE_TABLE[sq][occupied & ROOK_FILE_MASK[sq]]
            )
            & (bb[ROOK] | bb[QUEEN] | bb[ROOK | 8] | bb[QUEEN | 8])
        )
    )


def en_passant_is_legal(pos: Position, from_sq: int, ep_sq: int) -> bool:
    """Would the side to move's pawn on ``from_sq`` capturing en passant on ``ep_sq`` be legal?

    Assumes the capture is pseudo-legal (our pawn attacks ``ep_sq`` and an enemy pawn stands
    behind it). Works by removing both pawns, placing ours on ``ep_sq`` and testing the king.
    """
    us = pos.side
    them = us ^ 1
    bb = pos.bb
    captured_sq = ep_sq - 8 if us == WHITE else ep_sq + 8
    occupied = ((pos.occ[0] | pos.occ[1]) ^ (1 << from_sq) ^ (1 << captured_sq)) | (1 << ep_sq)
    king_sq = bb[KING | us << 3].bit_length() - 1
    o = them << 3
    return not (
        KNIGHT_ATTACKS[king_sq] & bb[KNIGHT | o]
        or PAWN_ATTACKS[us][king_sq] & bb[PAWN | o] & ~(1 << captured_sq)
        or BISHOP_TABLE[king_sq][occupied & BISHOP_MASK[king_sq]] & (bb[BISHOP | o] | bb[QUEEN | o])
        or (
            ROOK_RANK_TABLE[king_sq][occupied & ROOK_RANK_MASK[king_sq]]
            | ROOK_FILE_TABLE[king_sq][occupied & ROOK_FILE_MASK[king_sq]]
        )
        & (bb[ROOK | o] | bb[QUEEN | o])
    )


def _pawn_moves(
    add: Callable[[int], None],
    bits: int,
    delta: int,
    flag: int,
    pinned: int,
    king_line: list[int],
    noisy_only: bool,
) -> None:
    """Emit pawn moves for destination set ``bits`` where ``from = to + delta``."""
    while bits:
        low = bits & -bits
        to = low.bit_length() - 1
        bits ^= low
        frm = to + delta
        if pinned >> frm & 1 and not king_line[frm] >> to & 1:
            continue
        if low & _PROMO_RANKS:
            base = frm | to << 6
            add(base | _Q)
            if not noisy_only:
                add(base | _N)
                add(base | _R)
                add(base | _B)
        else:
            add(frm | to << 6 | flag)


def generate_moves(pos: Position, noisy_only: bool = False) -> list[int]:
    """Generate legal moves.

    With ``noisy_only`` only captures (including en passant) and queen promotions are generated;
    under-promotions and castling are omitted. This is meant for quiescence search when the side
    to move is *not* in check.
    """
    us = pos.side
    them = us ^ 1
    bb = pos.bb
    occ_us = pos.occ[us]
    occ_them = pos.occ[them]
    occupied = occ_us | occ_them
    ub = us << 3
    tb = them << 3
    king_sq = bb[KING | ub].bit_length() - 1
    moves: list[int] = []
    append = moves.append

    bishop_table = BISHOP_TABLE
    bishop_mask = BISHOP_MASK
    rank_table = ROOK_RANK_TABLE
    rank_mask = ROOK_RANK_MASK
    file_table = ROOK_FILE_TABLE
    file_mask = ROOK_FILE_MASK

    e_pawns = bb[PAWN | tb]
    e_knights = bb[KNIGHT | tb]
    e_king = bb[KING | tb]
    e_diag = bb[BISHOP | tb] | bb[QUEEN | tb]
    e_orth = bb[ROOK | tb] | bb[QUEEN | tb]
    their_pawn_att = PAWN_ATTACKS[us]  # squares from which an enemy pawn attacks a square

    checkers = (
        (KNIGHT_ATTACKS[king_sq] & e_knights)
        | (their_pawn_att[king_sq] & e_pawns)
        | (bishop_table[king_sq][occupied & bishop_mask[king_sq]] & e_diag)
        | (
            (
                rank_table[king_sq][occupied & rank_mask[king_sq]]
                | file_table[king_sq][occupied & file_mask[king_sq]]
            )
            & e_orth
        )
    )

    # King moves (the king is removed from the occupancy so it cannot hide behind itself).
    king_targets = KING_ATTACKS[king_sq] & ~occ_us
    if noisy_only:
        king_targets &= occ_them
    if king_targets:
        occ_no_king = occupied ^ (1 << king_sq)
        while king_targets:
            low = king_targets & -king_targets
            to = low.bit_length() - 1
            king_targets ^= low
            if (
                KNIGHT_ATTACKS[to] & e_knights
                or their_pawn_att[to] & e_pawns
                or KING_ATTACKS[to] & e_king
                or bishop_table[to][occ_no_king & bishop_mask[to]] & e_diag
                or (
                    rank_table[to][occ_no_king & rank_mask[to]]
                    | file_table[to][occ_no_king & file_mask[to]]
                )
                & e_orth
            ):
                continue
            append(king_sq | to << 6)

    if checkers & (checkers - 1):
        return moves  # double check: only the king may move

    if checkers:
        target = BETWEEN[king_sq][checkers.bit_length() - 1] | checkers
    else:
        target = FULL ^ occ_us

    # Pinned pieces.
    pinned = 0
    snipers = (ROOK_RAYS[king_sq] & e_orth) | (BISHOP_RAYS[king_sq] & e_diag)
    between_k = BETWEEN[king_sq]
    while snipers:
        low = snipers & -snipers
        snipers ^= low
        blockers = between_k[low.bit_length() - 1] & occupied
        if blockers and not blockers & (blockers - 1) and blockers & occ_us:
            pinned |= blockers
    king_line = LINE[king_sq]

    piece_target = target & occ_them if noisy_only else target

    # Knights (a pinned knight can never move).
    pieces = bb[KNIGHT | ub] & ~pinned
    while pieces:
        low = pieces & -pieces
        frm = low.bit_length() - 1
        pieces ^= low
        dests = KNIGHT_ATTACKS[frm] & piece_target
        while dests:
            d = dests & -dests
            dests ^= d
            append(frm | (d.bit_length() - 1) << 6)

    queens = bb[QUEEN | ub]
    # Diagonal movers.
    pieces = bb[BISHOP | ub] | queens
    while pieces:
        low = pieces & -pieces
        frm = low.bit_length() - 1
        pieces ^= low
        dests = bishop_table[frm][occupied & bishop_mask[frm]] & piece_target
        if pinned & low:
            dests &= king_line[frm]
        while dests:
            d = dests & -dests
            dests ^= d
            append(frm | (d.bit_length() - 1) << 6)

    # Orthogonal movers.
    pieces = bb[ROOK | ub] | queens
    while pieces:
        low = pieces & -pieces
        frm = low.bit_length() - 1
        pieces ^= low
        dests = (
            rank_table[frm][occupied & rank_mask[frm]] | file_table[frm][occupied & file_mask[frm]]
        ) & piece_target
        if pinned & low:
            dests &= king_line[frm]
        while dests:
            d = dests & -dests
            dests ^= d
            append(frm | (d.bit_length() - 1) << 6)

    # Pawns.
    pawns = bb[PAWN | ub]
    if pawns:
        empty = FULL ^ occupied
        if us == WHITE:
            single = (pawns << 8) & empty
            double = ((single & RANK_3) << 8) & empty
            cap_west = ((pawns & NOT_FILE_A) << 7) & occ_them
            cap_east = ((pawns & NOT_FILE_H) << 9) & occ_them
            d_single, d_double, d_west, d_east = -8, -16, -7, -9
        else:
            single = (pawns >> 8) & empty
            double = ((single & RANK_6) >> 8) & empty
            cap_west = ((pawns & NOT_FILE_A) >> 9) & occ_them
            cap_east = ((pawns & NOT_FILE_H) >> 7) & occ_them
            d_single, d_double, d_west, d_east = 8, 16, 9, 7
        if noisy_only:
            single &= _PROMO_RANKS
            double = 0
        _pawn_moves(append, single & target, d_single, 0, pinned, king_line, noisy_only)
        if double:
            _pawn_moves(append, double & target, d_double, _FLAG_DOUBLE, pinned, king_line, False)
        _pawn_moves(append, cap_west & target, d_west, 0, pinned, king_line, noisy_only)
        _pawn_moves(append, cap_east & target, d_east, 0, pinned, king_line, noisy_only)

        ep = pos.ep_square
        if ep >= 0:
            candidates = PAWN_ATTACKS[them][ep] & pawns
            while candidates:
                low = candidates & -candidates
                candidates ^= low
                frm = low.bit_length() - 1
                if en_passant_is_legal(pos, frm, ep):
                    append(frm | ep << 6 | _FLAG_EP)

    # Castling.
    rights = pos.castling
    if rights and not checkers and not noisy_only:
        board = pos.board
        if us == WHITE:
            if board[E1] == _W_KING:
                if (
                    rights & CASTLE_WK
                    and not occupied & _W_KS_EMPTY
                    and board[H1] == _W_ROOK
                    and not square_attacked(bb, F1, them, occupied)
                    and not square_attacked(bb, G1, them, occupied)
                ):
                    append(E1 | G1 << 6 | _FLAG_CASTLE)
                if (
                    rights & CASTLE_WQ
                    and not occupied & _W_QS_EMPTY
                    and board[A1] == _W_ROOK
                    and not square_attacked(bb, D1, them, occupied)
                    and not square_attacked(bb, C1, them, occupied)
                ):
                    append(E1 | C1 << 6 | _FLAG_CASTLE)
        elif board[E8] == _B_KING:
            if (
                rights & CASTLE_BK
                and not occupied & _B_KS_EMPTY
                and board[H8] == _B_ROOK
                and not square_attacked(bb, F8, them, occupied)
                and not square_attacked(bb, G8, them, occupied)
            ):
                append(E8 | G8 << 6 | _FLAG_CASTLE)
            if (
                rights & CASTLE_BQ
                and not occupied & _B_QS_EMPTY
                and board[A8] == _B_ROOK
                and not square_attacked(bb, D8, them, occupied)
                and not square_attacked(bb, C8, them, occupied)
            ):
                append(E8 | C8 << 6 | _FLAG_CASTLE)

    return moves
