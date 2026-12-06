"""Static evaluation.

``evaluate(pos)`` returns centipawns from the point of view of the side to move.

Terms (weights live in ``ferz.evaluation.weights``; PSTs in ``ferz.evaluation.psqt``):

* material + piece-square tables, tapered between middlegame and endgame by the game phase
  (maintained incrementally by ``Position``);
* pawn structure (passed, isolated, doubled, connected pawns), cached per pawn configuration;
* piece mobility, bishop pair, rooks on open / semi-open files;
* king safety: pawn shield and enemy attacks on the king zone (middlegame);
* endgame knowledge: drawish material scaling and a "mop-up" term that drives a lone king to the
  edge when the stronger side has mating material;
* a small side-to-move bonus (tempo).
"""

from __future__ import annotations

from ferz.core.attacks import (
    BISHOP_MASK,
    BISHOP_TABLE,
    KING_ATTACKS,
    KNIGHT_ATTACKS,
    PAWN_ATTACKS,
    ROOK_FILE_MASK,
    ROOK_FILE_TABLE,
    ROOK_RANK_MASK,
    ROOK_RANK_TABLE,
)
from ferz.core.bitboard import FILES, FULL, NOT_FILE_A, NOT_FILE_H
from ferz.core.constants import BISHOP, BLACK, KING, KNIGHT, PAWN, QUEEN, ROOK, WHITE
from ferz.core.position import Position
from ferz.evaluation import weights as w
from ferz.evaluation.psqt import MATERIAL_MG, MAX_PHASE

# ---------------------------------------------------------------------------------- geometry

_ADJACENT_FILES = [
    (FILES[f - 1] if f > 0 else 0) | (FILES[f + 1] if f < 7 else 0) for f in range(8)
]


def _forward_spans() -> tuple[list[list[int]], list[list[int]]]:
    """``FRONT[color][sq]``: squares ahead of sq on its file;
    ``PASSED_MASK[color][sq]``: squares ahead on its file and the adjacent files."""
    front: list[list[int]] = [[0] * 64, [0] * 64]
    passed: list[list[int]] = [[0] * 64, [0] * 64]
    for sq in range(64):
        f, r = sq & 7, sq >> 3
        for color, ranks in ((WHITE, range(r + 1, 8)), (BLACK, range(r - 1, -1, -1))):
            span = 0
            for rr in ranks:
                span |= 1 << (rr * 8 + f)
            front[color][sq] = span
            wide = span
            for df in (-1, 1):
                if 0 <= f + df < 8:
                    for rr in ranks:
                        wide |= 1 << (rr * 8 + f + df)
            passed[color][sq] = wide
    return front, passed


_SPANS = _forward_spans()
FRONT_SPAN = _SPANS[0]
PASSED_MASK = _SPANS[1]

# Squares in front of a castled king that make up its pawn shield (two ranks deep).
_SHIELD: list[list[int]] = [[0] * 64, [0] * 64]
for _sq in range(64):
    _f, _r = _sq & 7, _sq >> 3
    for _color, _dr in ((WHITE, 1), (BLACK, -1)):
        _mask = 0
        for _df in (-1, 0, 1):
            for _step in (1, 2):
                _nf, _nr = _f + _df, _r + _dr * _step
                if 0 <= _nf < 8 and 0 <= _nr < 8:
                    _mask |= 1 << (_nr * 8 + _nf)
        _SHIELD[_color][_sq] = _mask

_KING_ZONE = [KING_ATTACKS[sq] | (1 << sq) for sq in range(64)]
_CENTER_DISTANCE = [
    max(3 - (sq & 7), (sq & 7) - 4) + max(3 - (sq >> 3), (sq >> 3) - 4) for sq in range(64)
]

# ---------------------------------------------------------------------------- pawn structure

_PAWN_CACHE: dict[tuple[int, int], tuple[int, int, int, int]] = {}
_PAWN_CACHE_LIMIT = 1 << 16


def _pawn_structure(white_pawns: int, black_pawns: int) -> tuple[int, int, int, int]:
    """Return ``(mg, eg, white_passed, black_passed)``; scores are White-relative.

    Passed-pawn bitboards are returned so the caller can add terms that depend on other pieces.
    """
    key = (white_pawns, black_pawns)
    cached = _PAWN_CACHE.get(key)
    if cached is not None:
        return cached
    mg = eg = 0
    passed_bb = [0, 0]
    for color, ours, theirs, sign in (
        (WHITE, white_pawns, black_pawns, 1),
        (BLACK, black_pawns, white_pawns, -1),
    ):
        front = FRONT_SPAN[color]
        passed_mask = PASSED_MASK[color]
        support = PAWN_ATTACKS[color ^ 1]  # squares from which our pawns defend sq
        cmg = ceg = 0
        pawns = ours
        while pawns:
            low = pawns & -pawns
            pawns ^= low
            sq = low.bit_length() - 1
            f = sq & 7
            rank = sq >> 3 if color == WHITE else 7 - (sq >> 3)  # relative rank 1..6
            if not ours & _ADJACENT_FILES[f]:
                cmg -= w.ISOLATED_MG
                ceg -= w.ISOLATED_EG
            if front[sq] & ours:
                cmg -= w.DOUBLED_MG
                ceg -= w.DOUBLED_EG
            if support[sq] & ours or (ours & _ADJACENT_FILES[f] & (0xFF << (sq & 56))):
                cmg += w.CONNECTED_MG[rank]
                ceg += w.CONNECTED_EG[rank]
            if not passed_mask[sq] & theirs and not front[sq] & ours:
                cmg += w.PASSED_MG[rank]
                ceg += w.PASSED_EG[rank]
                passed_bb[color] |= low
        mg += sign * cmg
        eg += sign * ceg
    result = (mg, eg, passed_bb[WHITE], passed_bb[BLACK])
    if len(_PAWN_CACHE) >= _PAWN_CACHE_LIMIT:
        _PAWN_CACHE.clear()
    _PAWN_CACHE[key] = result
    return result


# ------------------------------------------------------------------------------- evaluation


def evaluate(pos: Position) -> int:
    """Static evaluation in centipawns, relative to the side to move."""
    bb = pos.bb
    occ = pos.occ
    occupied = occ[0] | occ[1]
    phase = pos.phase if pos.phase < MAX_PHASE else MAX_PHASE
    mg = pos.mg
    eg = pos.eg

    wp = bb[PAWN]
    bp = bb[PAWN | 8]
    pmg, peg, w_passed, b_passed = _pawn_structure(wp, bp)
    mg += pmg
    eg += peg

    # Pawn attack spans for mobility (squares attacked by enemy pawns are not counted).
    w_pawn_att = ((wp & NOT_FILE_A) << 7 | (wp & NOT_FILE_H) << 9) & FULL
    b_pawn_att = (bp & NOT_FILE_A) >> 9 | (bp & NOT_FILE_H) >> 7

    bishop_table = BISHOP_TABLE
    bishop_mask = BISHOP_MASK
    rank_table = ROOK_RANK_TABLE
    rank_mask = ROOK_RANK_MASK
    file_table = ROOK_FILE_TABLE
    file_mask = ROOK_FILE_MASK
    all_pawns = wp | bp

    for color in (WHITE, BLACK):
        o = color << 3
        sign = 1 if color == WHITE else -1
        own = occ[color]
        their_pawn_att = b_pawn_att if color == WHITE else w_pawn_att
        safe = FULL ^ (own | their_pawn_att)
        their_king_sq = bb[KING | (o ^ 8)].bit_length() - 1
        zone = _KING_ZONE[their_king_sq]
        cmg = ceg = 0
        attackers = attack_weight = 0
        own_pawns = bb[PAWN | o]

        pieces = bb[KNIGHT | o]
        while pieces:
            low = pieces & -pieces
            pieces ^= low
            sq = low.bit_length() - 1
            att = KNIGHT_ATTACKS[sq]
            n = (att & safe).bit_count()
            cmg += w.KNIGHT_MOBILITY_MG[n]
            ceg += w.KNIGHT_MOBILITY_EG[n]
            if att & zone:
                attackers += 1
                attack_weight += w.KING_ATTACK_WEIGHT[KNIGHT] * (att & zone).bit_count()

        pieces = bb[BISHOP | o]
        if pieces & (pieces - 1):
            cmg += w.BISHOP_PAIR_MG
            ceg += w.BISHOP_PAIR_EG
        while pieces:
            low = pieces & -pieces
            pieces ^= low
            sq = low.bit_length() - 1
            att = bishop_table[sq][occupied & bishop_mask[sq]]
            n = (att & safe).bit_count()
            cmg += w.BISHOP_MOBILITY_MG[n]
            ceg += w.BISHOP_MOBILITY_EG[n]
            if att & zone:
                attackers += 1
                attack_weight += w.KING_ATTACK_WEIGHT[BISHOP] * (att & zone).bit_count()

        pieces = bb[ROOK | o]
        while pieces:
            low = pieces & -pieces
            pieces ^= low
            sq = low.bit_length() - 1
            att = (
                rank_table[sq][occupied & rank_mask[sq]] | file_table[sq][occupied & file_mask[sq]]
            )
            n = (att & safe).bit_count()
            cmg += w.ROOK_MOBILITY_MG[n]
            ceg += w.ROOK_MOBILITY_EG[n]
            file_bb = FILES[sq & 7]
            if not file_bb & all_pawns:
                cmg += w.ROOK_OPEN_FILE_MG
                ceg += w.ROOK_OPEN_FILE_EG
            elif not file_bb & own_pawns:
                cmg += w.ROOK_SEMI_OPEN_FILE_MG
                ceg += w.ROOK_SEMI_OPEN_FILE_EG
            if att & zone:
                attackers += 1
                attack_weight += w.KING_ATTACK_WEIGHT[ROOK] * (att & zone).bit_count()

        pieces = bb[QUEEN | o]
        while pieces:
            low = pieces & -pieces
            pieces ^= low
            sq = low.bit_length() - 1
            att = (
                bishop_table[sq][occupied & bishop_mask[sq]]
                | rank_table[sq][occupied & rank_mask[sq]]
                | file_table[sq][occupied & file_mask[sq]]
            )
            n = (att & safe).bit_count()
            cmg += w.QUEEN_MOBILITY_MG[n]
            ceg += w.QUEEN_MOBILITY_EG[n]
            if att & zone:
                attackers += 1
                attack_weight += w.KING_ATTACK_WEIGHT[QUEEN] * (att & zone).bit_count()

        # Attack on the enemy king: only meaningful with at least two attackers.
        if attackers >= 2:
            cmg += attack_weight * w.KING_ATTACKERS_SCALE[min(attackers, 7)] // 100

        # Own king shelter: count own pawns in the shield squares.
        king_sq = bb[KING | o].bit_length() - 1
        shield = (_SHIELD[color][king_sq] & own_pawns).bit_count()
        cmg += w.KING_SHIELD_MG[min(shield, 3)]

        # Passed pawns: bonus when the path to promotion is free.
        passed = w_passed if color == WHITE else b_passed
        front = FRONT_SPAN[color]
        while passed:
            low = passed & -passed
            passed ^= low
            sq = low.bit_length() - 1
            if not front[sq] & occupied:
                rank = sq >> 3 if color == WHITE else 7 - (sq >> 3)
                ceg += w.PASSED_FREE_PATH_EG[rank]

        mg += sign * cmg
        eg += sign * ceg

    score = _div(mg * phase + eg * (MAX_PHASE - phase), MAX_PHASE)
    score = _endgame_adjust(pos, score)
    return (score if pos.side == WHITE else -score) + w.TEMPO


def _div(value: int, divisor: int) -> int:
    """Integer division rounding toward zero, so White and Black are treated symmetrically."""
    return value // divisor if value >= 0 else -(-value // divisor)


def _non_pawn_material(bb: list[int], color: int) -> int:
    o = color << 3
    return (
        bb[KNIGHT | o].bit_count() * MATERIAL_MG[KNIGHT]
        + bb[BISHOP | o].bit_count() * MATERIAL_MG[BISHOP]
        + bb[ROOK | o].bit_count() * MATERIAL_MG[ROOK]
        + bb[QUEEN | o].bit_count() * MATERIAL_MG[QUEEN]
    )


def _endgame_adjust(pos: Position, score: int) -> int:
    """Scale down unwinnable material edges and add mop-up guidance (White-relative score)."""
    bb = pos.bb
    if score == 0:
        return 0
    strong = WHITE if score > 0 else BLACK
    weak = strong ^ 1
    so = strong << 3
    if bb[PAWN | so]:
        return score
    strong_npm = _non_pawn_material(bb, strong)
    weak_npm = _non_pawn_material(bb, weak)
    # Without pawns, an advantage of at most a minor piece is usually not enough to win
    # (e.g. K+B v K, K+R v K+B, K+N+N v K).
    if strong_npm - weak_npm <= MATERIAL_MG[BISHOP] or (
        strong_npm == 2 * MATERIAL_MG[KNIGHT] and not bb[BISHOP | so] and not weak_npm
    ):
        return _div(score, 8)
    # Mop-up: a lone (or nearly lone) defending king should be driven to the edge and the
    # attacking king brought closer, so mates like K+R v K are found at low depth.
    if weak_npm == 0 and not bb[PAWN | weak << 3]:
        weak_king = bb[KING | weak << 3].bit_length() - 1
        strong_king = bb[KING | so].bit_length() - 1
        distance = abs((weak_king & 7) - (strong_king & 7)) + abs(
            (weak_king >> 3) - (strong_king >> 3)
        )
        bonus = w.MOPUP_CENTER * _CENTER_DISTANCE[weak_king] + w.MOPUP_PROXIMITY * (14 - distance)
        return score + bonus if strong == WHITE else score - bonus
    return score


def evaluate_material_pst(pos: Position) -> int:
    """Cheap evaluation: incremental material + piece-square tables only (side to move).

    Used as a baseline in strength comparisons and available to library users who want a fast,
    simple evaluator.
    """
    phase = pos.phase if pos.phase < MAX_PHASE else MAX_PHASE
    score = _div(pos.mg * phase + pos.eg * (MAX_PHASE - phase), MAX_PHASE)
    return (score if pos.side == WHITE else -score) + w.TEMPO
