"""A deliberately naive legal move generator used as a test oracle.

It shares nothing with ``ferz.core.movegen`` except the (separately tested) attack tables and
``Position.make``/``unmake``: it generates pseudo-legal moves piece by piece and filters out
moves that leave the king attacked by making them. Slow, simple, independent.
"""

from __future__ import annotations

from ferz.core import attacks
from ferz.core.constants import (
    BISHOP,
    CASTLE_BK,
    CASTLE_BQ,
    CASTLE_WK,
    CASTLE_WQ,
    EMPTY,
    KING,
    KNIGHT,
    PAWN,
    QUEEN,
    ROOK,
    WHITE,
)
from ferz.core.move import FLAG_CASTLE, FLAG_DOUBLE_PUSH, FLAG_EN_PASSANT, encode_move
from ferz.core.position import Position


def _attacked(pos: Position, sq: int, by: int) -> bool:
    occ = pos.occupied
    for target in range(64):
        piece = pos.board[target]
        if piece == EMPTY or piece >> 3 != by:
            continue
        kind = piece & 7
        if kind == PAWN:
            att = attacks.PAWN_ATTACKS[by][target]
        elif kind == KNIGHT:
            att = attacks.KNIGHT_ATTACKS[target]
        elif kind == KING:
            att = attacks.KING_ATTACKS[target]
        elif kind == BISHOP:
            att = attacks.bishop_attacks(target, occ)
        elif kind == ROOK:
            att = attacks.rook_attacks(target, occ)
        else:
            att = attacks.queen_attacks(target, occ)
        if att >> sq & 1:
            return True
    return False


def pseudo_legal_moves(pos: Position) -> list[int]:
    us = pos.side
    moves: list[int] = []
    occ = pos.occupied
    own = pos.occ[us]
    enemy = pos.occ[us ^ 1]
    forward = 8 if us == WHITE else -8
    start_rank = 1 if us == WHITE else 6
    last_rank = 7 if us == WHITE else 0
    for sq in range(64):
        piece = pos.board[sq]
        if piece == EMPTY or piece >> 3 != us:
            continue
        kind = piece & 7
        if kind == PAWN:
            targets = []
            one = sq + forward
            if pos.board[one] == EMPTY:
                targets.append(one)
                two = one + forward
                if sq >> 3 == start_rank and pos.board[two] == EMPTY:
                    moves.append(encode_move(sq, two, 0, FLAG_DOUBLE_PUSH))
            for cap in range(64):
                if attacks.PAWN_ATTACKS[us][sq] >> cap & 1:
                    if enemy >> cap & 1:
                        targets.append(cap)
                    elif cap == pos.ep_square:
                        moves.append(encode_move(sq, cap, 0, FLAG_EN_PASSANT))
            for to in targets:
                if to >> 3 == last_rank:
                    moves.extend(
                        encode_move(sq, to, promo) for promo in (QUEEN, ROOK, BISHOP, KNIGHT)
                    )
                else:
                    moves.append(encode_move(sq, to))
            continue
        if kind == KNIGHT:
            att = attacks.KNIGHT_ATTACKS[sq]
        elif kind == KING:
            att = attacks.KING_ATTACKS[sq]
        elif kind == BISHOP:
            att = attacks.bishop_attacks(sq, occ)
        elif kind == ROOK:
            att = attacks.rook_attacks(sq, occ)
        else:
            att = attacks.queen_attacks(sq, occ)
        moves.extend(encode_move(sq, to) for to in range(64) if att >> to & 1 and not own >> to & 1)

    # Castling: path empty, king not in check, transit/destination not attacked.
    them = us ^ 1
    base = 0 if us == WHITE else 56
    k_right, q_right = (CASTLE_WK, CASTLE_WQ) if us == WHITE else (CASTLE_BK, CASTLE_BQ)
    if pos.board[base + 4] == KING | us << 3 and not _attacked(pos, base + 4, them):
        if (
            pos.castling & k_right
            and pos.board[base + 7] == ROOK | us << 3
            and pos.board[base + 5] == EMPTY
            and pos.board[base + 6] == EMPTY
            and not _attacked(pos, base + 5, them)
            and not _attacked(pos, base + 6, them)
        ):
            moves.append(encode_move(base + 4, base + 6, 0, FLAG_CASTLE))
        if (
            pos.castling & q_right
            and pos.board[base] == ROOK | us << 3
            and all(pos.board[base + f] == EMPTY for f in (1, 2, 3))
            and not _attacked(pos, base + 3, them)
            and not _attacked(pos, base + 2, them)
        ):
            moves.append(encode_move(base + 4, base + 2, 0, FLAG_CASTLE))
    return moves


def reference_legal_moves(pos: Position) -> list[int]:
    legal = []
    us = pos.side
    for move in pseudo_legal_moves(pos):
        pos.make(move)
        if not _attacked(pos, pos.king_square(us), us ^ 1):
            legal.append(move)
        pos.unmake()
    return legal
