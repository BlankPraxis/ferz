"""Position: make/unmake, special moves, hashing, draw rules and the public API."""

from __future__ import annotations

import random

import pytest

from ferz.core.constants import (
    B_PAWN,
    BLACK,
    CASTLE_BK,
    CASTLE_BQ,
    CASTLE_WK,
    EMPTY,
    NO_SQUARE,
    W_KNIGHT,
    W_QUEEN,
    W_ROOK,
    WHITE,
    parse_square,
)
from ferz.core.position import IllegalMoveError, Outcome, Position, Termination


def _snapshot(pos: Position) -> tuple[object, ...]:
    return (
        pos.board[:],
        pos.bb[:],
        pos.occ[:],
        pos.side,
        pos.castling,
        pos.ep_square,
        pos.ep_key,
        pos.halfmove,
        pos.fullmove,
        pos.hash,
        pos.mg,
        pos.eg,
        pos.phase,
        pos.history[:],
    )


KIWIPETE = "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"


class TestMakeUnmake:
    @pytest.mark.parametrize(
        "fen",
        [
            "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
            KIWIPETE,
            "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
            "rnbqkbnr/ppp1p1pp/8/3pPp2/8/8/PPPP1PPP/RNBQKBNR w KQkq f6 0 3",
        ],
    )
    def test_every_move_round_trips_exactly(self, fen: str) -> None:
        pos = Position(fen)
        before = _snapshot(pos)
        for move in pos.gen_legal():
            pos.make(move)
            pos.check_consistency()
            for reply in pos.gen_legal():
                pos.make(reply)
                pos.check_consistency()
                pos.unmake()
            pos.unmake()
            assert _snapshot(pos) == before

    def test_random_walk_invariants(self) -> None:
        rng = random.Random(7)
        pos = Position()
        snapshots = [_snapshot(pos)]
        for _ in range(400):
            moves = pos.gen_legal()
            if not moves:
                break
            pos.make(rng.choice(moves))
            pos.check_consistency()
            snapshots.append(_snapshot(pos))
        while pos.move_stack:
            snapshots.pop()
            pos.unmake()
            assert _snapshot(pos) == snapshots[-1]

    def test_null_move_round_trip(self) -> None:
        pos = Position("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1")
        before = _snapshot(pos)
        pos.make_null()
        assert pos.side == WHITE
        assert pos.ep_square == NO_SQUARE
        assert pos.hash == pos.compute_hash()
        pos.unmake_null()
        assert _snapshot(pos) == before


class TestSpecialMoves:
    def test_castling_moves_rook_and_clears_rights(self) -> None:
        pos = Position(KIWIPETE)
        pos.push_uci("e1g1")
        assert pos.piece_at(parse_square("f1")) == W_ROOK
        assert pos.piece_at(parse_square("h1")) == EMPTY
        assert pos.castling == CASTLE_BK | CASTLE_BQ
        pos.push_uci("e8c8")
        assert pos.piece_at(parse_square("d8")) == W_ROOK | 8
        assert pos.castling == 0

    def test_rook_move_and_rook_capture_clear_rights(self) -> None:
        pos = Position("r2bk2r/8/8/8/8/8/8/R2BK2R w KQkq - 0 1")
        pos.push_uci("a1a8")  # captures the a8 rook: both queenside rights go
        assert pos.castling == CASTLE_WK | CASTLE_BK
        pos.push_uci("h8h1")  # captures the h1 rook: both kingside rights go
        assert pos.castling == 0

    def test_castling_illegal_through_attack_or_check(self) -> None:
        # Black rook on f8 covers f1: no kingside castling; queenside still fine.
        pos = Position("5r2/8/2k5/8/8/8/8/R3K2R w KQ - 0 1")
        assert "e1g1" not in pos.legal_moves()
        assert "e1c1" in pos.legal_moves()
        # In check: no castling at all.
        pos = Position("4r3/8/2k5/8/8/8/8/R3K2R w KQ - 0 1")
        assert not {"e1g1", "e1c1"} & set(pos.legal_moves())
        # b1 attacked does not prevent queenside castling.
        pos = Position("1r6/8/2k5/8/8/8/8/R3K2R w KQ - 0 1")
        assert "e1c1" in pos.legal_moves()

    def test_en_passant_capture(self) -> None:
        pos = Position("rnbqkbnr/ppp1p1pp/8/3pPp2/8/8/PPPP1PPP/RNBQKBNR w KQkq f6 0 3")
        assert {"e5f6", "e5d6"} <= set(pos.legal_moves()) or "e5f6" in pos.legal_moves()
        pos.push_uci("e5f6")
        assert pos.piece_at(parse_square("f5")) == EMPTY
        assert pos.piece_at(parse_square("f6")) == 1
        pos.pop()
        assert pos.piece_at(parse_square("f5")) == B_PAWN

    def test_en_passant_exposing_king_is_illegal(self) -> None:
        # Capturing exd6 e.p. would remove both pawns from the 5th rank and expose the king.
        pos = Position("8/8/8/K2pP2r/8/8/8/7k w - d6 0 1")
        assert "e5d6" not in pos.legal_moves()
        assert pos.ep_key == 0  # illegal ep is not hashed

    def test_promotions_and_underpromotions(self) -> None:
        pos = Position("1n5k/P7/8/8/8/8/8/K7 w - - 0 1")
        moves = set(pos.legal_moves())
        assert {"a7a8q", "a7a8r", "a7a8b", "a7a8n", "a7b8q", "a7b8n"} <= moves
        pos.push_uci("a7b8n")
        assert pos.piece_at(parse_square("b8")) == W_KNIGHT
        pos.pop()
        pos.push_uci("a7a8q")
        assert pos.piece_at(parse_square("a8")) == W_QUEEN
        pos.check_consistency()

    def test_pinned_piece_moves_only_along_pin(self) -> None:
        pos = Position("4k3/4r3/8/8/8/8/4R3/4K3 w - - 0 1")
        rook_moves = {m for m in pos.legal_moves() if m.startswith("e2")}
        assert rook_moves == {"e2e3", "e2e4", "e2e5", "e2e6", "e2e7"}

    def test_double_check_allows_only_king_moves(self) -> None:
        pos = Position("4k3/8/8/8/1b5R/8/8/r3K3 w - - 0 1")  # bishop b4 + rook a1 check
        assert pos.checkers().bit_count() == 2
        assert all(m.startswith("e1") for m in pos.legal_moves())

    def test_king_cannot_retreat_along_checking_ray(self) -> None:
        pos = Position("4k3/8/8/8/8/8/8/r3K3 w - - 0 1")
        assert "e1f1" not in pos.legal_moves()


class TestHashing:
    def test_transpositions_hash_equally(self) -> None:
        a = Position()
        for uci in ("g1f3", "g8f6", "b1c3", "b8c6"):
            a.push_uci(uci)
        b = Position()
        for uci in ("b1c3", "b8c6", "g1f3", "g8f6"):
            b.push_uci(uci)
        assert a.hash == b.hash
        assert a.hash == Position(a.fen()).hash

    def test_side_castling_and_ep_change_the_key(self) -> None:
        base = Position("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
        assert base.hash != Position("r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 0 1").hash
        assert base.hash != Position("r3k2r/8/8/8/8/8/8/R3K2R w Kkq - 0 1").hash

    def test_ep_hashed_only_when_capture_is_legal(self) -> None:
        # After e2e4 no black pawn can capture: same key as the FEN without ep square.
        pos = Position()
        pos.push_uci("e2e4")
        assert pos.ep_square == parse_square("e3")
        assert pos.hash == Position(pos.fen().replace(" e3 ", " - ")).hash
        # With a black pawn on d4 the capture is legal and the key differs.
        pos = Position("4k3/8/8/8/3p4/8/4P3/4K3 w - - 0 1")
        pos.push_uci("e2e4")
        assert pos.ep_key != 0
        assert pos.hash != Position(pos.fen().replace(" e3 ", " - ")).hash
        assert pos.hash == pos.compute_hash()

    def test_hash_restored_after_unmake(self) -> None:
        pos = Position(KIWIPETE)
        original = pos.hash
        for move in pos.gen_legal():
            pos.make(move)
            assert pos.hash == pos.compute_hash()
            pos.unmake()
            assert pos.hash == original


class TestGameRules:
    def test_checkmate(self) -> None:
        pos = Position()
        for uci in ("f2f3", "e7e5", "g2g4", "d8h4"):
            pos.push_uci(uci)
        assert pos.is_checkmate()
        assert pos.outcome() == Outcome(Termination.CHECKMATE, BLACK)
        assert pos.outcome() is not None and pos.outcome().result() == "0-1"  # type: ignore[union-attr]
        assert pos.legal_moves() == []

    def test_stalemate(self) -> None:
        pos = Position("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
        assert pos.is_stalemate()
        assert not pos.is_checkmate()
        outcome = pos.outcome()
        assert outcome == Outcome(Termination.STALEMATE, None)
        assert outcome is not None and outcome.result() == "1/2-1/2"

    @pytest.mark.parametrize(
        ("fen", "dead"),
        [
            ("8/8/8/8/8/8/8/K6k w - - 0 1", True),
            ("8/8/8/8/8/8/8/KN5k w - - 0 1", True),
            ("8/8/8/8/8/8/8/KB5k w - - 0 1", True),
            ("8/8/8/8/8/8/1b6/KB5k w - - 0 1", False),  # opposite-coloured bishops
            ("8/8/8/8/8/8/2b5/KB5k w - - 0 1", True),  # same-coloured bishops
            ("8/8/8/8/8/8/8/KNN4k w - - 0 1", False),  # KNN v K can mate with help
            ("8/8/8/8/8/8/8/KN4nk w - - 0 1", False),  # KN v KN is not dead
            ("8/8/8/8/8/8/8/KB4nk w - - 0 1", False),
            ("8/8/8/8/8/8/1P6/K6k w - - 0 1", False),
            ("8/8/8/8/8/8/1R6/K6k w - - 0 1", False),
        ],
    )
    def test_insufficient_material(self, fen: str, dead: bool) -> None:
        assert Position(fen).is_insufficient_material() == dead

    def test_fifty_and_seventyfive_move_rules(self) -> None:
        pos = Position("8/8/8/8/8/8/R7/K6k w - - 99 80")
        assert not pos.can_claim_fifty_moves()
        pos.push_uci("a2b2")
        assert pos.can_claim_fifty_moves()
        assert pos.outcome() is None
        assert pos.outcome(claim_draw=True) == Outcome(Termination.FIFTY_MOVES, None)
        pos = Position("8/8/8/8/8/8/R7/K6k w - - 150 120")
        assert pos.is_seventyfive_moves()
        assert pos.outcome() == Outcome(Termination.SEVENTYFIVE_MOVES, None)

    def test_checkmate_takes_precedence_over_75_move_rule(self) -> None:
        pos = Position("7k/6Q1/6K1/8/8/8/8/8 b - - 150 120")
        assert pos.is_checkmate()
        assert not pos.is_seventyfive_moves()
        assert pos.outcome() == Outcome(Termination.CHECKMATE, WHITE)

    def test_threefold_and_fivefold_repetition(self) -> None:
        pos = Position()
        cycle = ["g1f3", "g8f6", "f3g1", "f6g8"]
        for uci in cycle * 2:
            pos.push_uci(uci)
        assert pos.repetition_count() == 3
        assert pos.can_claim_threefold_repetition()
        assert pos.outcome() is None
        assert pos.outcome(claim_draw=True) == Outcome(Termination.THREEFOLD_REPETITION, None)
        for uci in cycle * 2:
            pos.push_uci(uci)
        assert pos.is_fivefold_repetition()
        assert pos.outcome() == Outcome(Termination.FIVEFOLD_REPETITION, None)

    def test_repetition_requires_same_castling_rights(self) -> None:
        pos = Position("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
        start = pos.hash
        for uci in ("e1f1", "e8f8", "f1e1", "f8e8"):
            pos.push_uci(uci)
        assert pos.hash != start  # castling rights are gone
        assert pos.repetition_count() == 1

    def test_is_repetition_for_search(self) -> None:
        pos = Position()
        for uci in ("g1f3", "g8f6", "f3g1"):
            pos.push_uci(uci)
        assert not pos.is_repetition()
        pos.push_uci("f6g8")
        assert pos.is_repetition()


class TestPublicApi:
    def test_push_pop_and_move_stack(self) -> None:
        pos = Position.starting()
        move = pos.push_uci("e2e4")
        assert pos.move_stack == [move]
        assert pos.pop() == move
        with pytest.raises(IndexError):
            pos.pop()

    @pytest.mark.parametrize("text", ["e2e5", "e7e5", "xx", "e1g1", "a2a1q", ""])
    def test_illegal_uci_rejected(self, text: str) -> None:
        pos = Position()
        with pytest.raises(IllegalMoveError):
            pos.push_uci(text)
        assert not pos.is_legal_uci(text)
        assert pos.fen() == Position().fen()

    def test_push_rejects_illegal_encoded_move(self) -> None:
        pos = Position()
        with pytest.raises(IllegalMoveError):
            pos.push(0)

    def test_copy_is_independent(self) -> None:
        pos = Position()
        pos.push_uci("e2e4")
        clone = pos.copy()
        clone.push_uci("e7e5")
        assert pos.fen() != clone.fen()
        clone.pop()
        clone.pop()
        assert clone.fen() == Position().fen()
        assert pos.move_stack and len(pos.move_stack) == 1

    def test_text_rendering(self) -> None:
        pos = Position()
        text = pos.to_text()
        assert text.splitlines()[0] == "8 r n b q k b n r"
        assert text.splitlines()[-1] == "  a b c d e f g h"
        assert "♔" in pos.to_text(unicode=True)
        assert pos.to_text(flip=True).splitlines()[0].startswith("1 R N B K Q")
        assert repr(pos).startswith("Position('rnbqkbnr")
        assert str(pos) == text

    def test_gives_check_and_is_capture(self) -> None:
        pos = Position("4k3/8/8/8/8/8/3n4/R3K3 w - - 0 1")
        assert pos.gives_check(pos.parse_uci("a1a8"))
        assert pos.is_capture(pos.parse_uci("e1d2"))
        assert not pos.is_capture(pos.parse_uci("a1a2"))
