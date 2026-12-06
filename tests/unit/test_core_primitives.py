"""Squares, bitboards, attack tables and move encoding."""

from __future__ import annotations

import random

import pytest

from ferz.core import attacks, bitboard
from ferz.core.bitboard import BETWEEN, FULL, LINE
from ferz.core.constants import (
    A1,
    A8,
    B2,
    C3,
    D4,
    E1,
    E4,
    G1,
    H1,
    H8,
    KNIGHT,
    QUEEN,
    SQUARE_NAMES,
    mirror_square,
    parse_square,
    square,
    square_file,
    square_name,
    square_rank,
)
from ferz.core.move import (
    FLAG_CASTLE,
    FLAG_DOUBLE_PUSH,
    FLAG_EN_PASSANT,
    NULL_MOVE,
    encode_move,
    move_flag,
    move_from,
    move_promotion,
    move_to,
    move_to_uci,
    parse_uci_squares,
)


class TestSquares:
    def test_indexing_convention(self) -> None:
        assert (A1, H1, A8, H8) == (0, 7, 56, 63)
        assert square(4, 3) == E4 == parse_square("e4")
        assert square_file(E4) == 4 and square_rank(E4) == 3
        assert square_name(H8) == "h8"
        assert len(SQUARE_NAMES) == 64 and len(set(SQUARE_NAMES)) == 64

    def test_mirror(self) -> None:
        assert mirror_square(A1) == A8
        assert mirror_square(E4) == parse_square("e5")

    @pytest.mark.parametrize("bad", ["", "e", "i1", "a9", "e44", "E4"])
    def test_parse_square_rejects(self, bad: str) -> None:
        with pytest.raises(ValueError):
            parse_square(bad)


class TestBitboards:
    def test_masks_are_64_bit(self) -> None:
        for mask in (*bitboard.FILES, *bitboard.RANKS, bitboard.LIGHT_SQUARES, FULL):
            assert 0 <= mask <= FULL
        assert bitboard.LIGHT_SQUARES | bitboard.DARK_SQUARES == FULL
        assert bitboard.LIGHT_SQUARES & bitboard.DARK_SQUARES == 0
        assert bitboard.DARK_SQUARES & (1 << A1)  # a1 is a dark square

    def test_bit_helpers(self) -> None:
        bb = (1 << 3) | (1 << 40) | (1 << 63)
        assert bitboard.popcount(bb) == 3
        assert bitboard.lsb(bb) == 3
        assert bitboard.msb(bb) == 63
        assert list(bitboard.iter_squares(bb)) == [3, 40, 63]
        assert list(bitboard.iter_squares(0)) == []

    def test_to_string(self) -> None:
        text = bitboard.to_string(1 << A8)
        assert text.splitlines()[0].startswith("1 .")
        assert len(text.splitlines()) == 8

    def test_between_and_line(self) -> None:
        assert BETWEEN[A1][H8] == sum(1 << sq for sq in (9, 18, 27, 36, 45, 54))
        assert BETWEEN[E1][G1] == 1 << parse_square("f1")
        assert BETWEEN[A1][B2] == 0
        assert BETWEEN[A1][parse_square("b3")] == 0  # not aligned
        assert LINE[C3][D4] & (1 << A1) and LINE[C3][D4] & (1 << H8)
        assert LINE[A1][parse_square("b3")] == 0
        for a in range(64):
            for b in range(64):
                assert BETWEEN[a][b] == BETWEEN[b][a]
                assert LINE[a][b] == LINE[b][a]


class TestAttackTables:
    def test_leaper_counts(self) -> None:
        assert attacks.KNIGHT_ATTACKS[A1].bit_count() == 2
        assert attacks.KNIGHT_ATTACKS[D4].bit_count() == 8
        assert attacks.KING_ATTACKS[A1].bit_count() == 3
        assert attacks.KING_ATTACKS[E4].bit_count() == 8
        # White pawn on e4 attacks d5 and f5; black pawn attacks d3 and f3.
        assert attacks.PAWN_ATTACKS[0][E4] == (1 << parse_square("d5")) | (1 << parse_square("f5"))
        assert attacks.PAWN_ATTACKS[1][E4] == (1 << parse_square("d3")) | (1 << parse_square("f3"))
        assert attacks.PAWN_ATTACKS[0][A8] == 0  # no wrap-around off the board

    def test_sliders_match_reference_on_random_occupancies(self) -> None:
        rng = random.Random(1234)
        for _ in range(3000):
            sq = rng.randrange(64)
            occ = rng.getrandbits(64) & rng.getrandbits(64)
            assert attacks.bishop_attacks(sq, occ) == attacks.slider_attacks_slow(
                sq, occ, bitboard.BISHOP_DIRECTIONS
            )
            assert attacks.rook_attacks(sq, occ) == attacks.slider_attacks_slow(
                sq, occ, bitboard.ROOK_DIRECTIONS
            )
            assert attacks.queen_attacks(sq, occ) == attacks.slider_attacks_slow(
                sq, occ, bitboard.ROOK_DIRECTIONS + bitboard.BISHOP_DIRECTIONS
            )

    def test_blocker_is_included(self) -> None:
        occ = 1 << parse_square("a4")
        rook = attacks.rook_attacks(A1, occ)
        assert rook >> parse_square("a4") & 1
        assert not rook >> parse_square("a5") & 1


class TestMoveEncoding:
    def test_round_trip_fields(self) -> None:
        move = encode_move(parse_square("e7"), parse_square("e8"), QUEEN)
        assert move_from(move) == parse_square("e7")
        assert move_to(move) == parse_square("e8")
        assert move_promotion(move) == QUEEN
        assert move_flag(move) == 0
        assert move_to_uci(move) == "e7e8q"
        for flag in (FLAG_DOUBLE_PUSH, FLAG_CASTLE, FLAG_EN_PASSANT):
            assert move_flag(encode_move(1, 2, 0, flag)) == flag

    def test_uci_text(self) -> None:
        assert move_to_uci(encode_move(E1, G1, 0, FLAG_CASTLE)) == "e1g1"
        assert move_to_uci(encode_move(G1, parse_square("f3"))) == "g1f3"
        assert move_to_uci(encode_move(B2, A1, KNIGHT)) == "b2a1n"
        assert move_to_uci(NULL_MOVE) == "0000"

    def test_parse_uci_squares(self) -> None:
        assert parse_uci_squares("e2e4") == (parse_square("e2"), E4, 0)
        assert parse_uci_squares("a7a8r") == (parse_square("a7"), A8, 4)

    @pytest.mark.parametrize("bad", ["", "e2", "e2e4qq", "e2e9", "i2i4", "e7e8k", "e2e2", "0000"])
    def test_parse_uci_rejects(self, bad: str) -> None:
        with pytest.raises(ValueError):
            parse_uci_squares(bad)
