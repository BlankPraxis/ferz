"""Standard Algebraic Notation: hand-picked cases and a differential test against python-chess."""

from __future__ import annotations

import random

import chess
import pytest

from ferz import IllegalMoveError, Position
from tests.perft.positions import PERFT_POSITIONS


@pytest.mark.parametrize(
    ("fen", "uci", "san"),
    [
        (chess.STARTING_FEN, "e2e4", "e4"),
        (chess.STARTING_FEN, "g1f3", "Nf3"),
        # Knights on b1 and f3 can both reach d2: file disambiguation.
        ("4k3/8/8/8/8/5N2/8/1N2K3 w - - 0 1", "b1d2", "Nbd2"),
        # Rooks on e1 and e3 share the file: rank disambiguation.
        ("7k/8/8/8/8/4R3/8/K3R3 w - - 0 1", "e1e2", "R1e2"),
        # Queens on e4, h4 and e1 all reach h1: e4 shares a file with e1 and a rank with h4.
        ("2k5/8/8/8/4Q2Q/8/K7/4Q3 w - - 0 1", "e4h1", "Qe4h1"),
        ("rnbqkbnr/ppppp2p/5p2/6p1/4P3/2N5/PPPP1PPP/R1BQKBNR w KQkq - 0 3", "d1h5", "Qh5#"),
        ("rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2", "d1h5", "Qh5"),
        ("rnbqkbnr/ppp2ppp/8/3pp3/4P3/5Q2/PPPP1PPP/RNB1KBNR w KQkq - 0 3", "f3f7", "Qxf7+"),
        ("r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4", "h5f7", "Qxf7#"),
        ("rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq d6 0 2", "e4d5", "exd5"),
        ("r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3", "a7a6", "a6"),
        ("r1bqkbnr/1ppp1ppp/p1n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 0 4", "b5c6", "Bxc6"),
        ("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1", "e1g1", "O-O"),
        ("r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 0 1", "e8c8", "O-O-O"),
        ("r3k3/8/8/8/8/8/8/3K4 b q - 0 1", "e8c8", "O-O-O+"),  # rook d8 checks d1
        ("6k1/4P3/8/8/8/8/8/4K3 w - - 0 1", "e7e8q", "e8=Q+"),
        ("4k3/2P5/8/8/8/8/8/4K3 w - - 0 1", "c7c8n", "c8=N"),
        ("1n2k3/2P5/8/8/8/8/8/4K3 w - - 0 1", "c7b8r", "cxb8=R+"),
        ("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1", "e5d6", "exd6"),  # en passant
        # A pinned knight is not a rival: knights on c3 and g5 both reach e4, but the bishop
        # on e5 pins the c3 knight against the king on a1, so no disambiguation is needed.
        ("4k3/8/8/4b1N1/8/2N5/8/K7 w - - 0 1", "g5e4", "Ne4"),
    ],
)
def test_san_examples(fen: str, uci: str, san: str) -> None:
    position = Position(fen)
    assert position.san(uci) == san
    assert chess.Board(fen).san(chess.Move.from_uci(uci)) == san  # the oracle agrees
    assert position.fen() == fen  # position unchanged


def test_san_rejects_illegal_moves() -> None:
    position = Position()
    with pytest.raises(IllegalMoveError):
        position.san("e2e5")
    with pytest.raises(IllegalMoveError):
        position.san(12345)


@pytest.mark.parametrize("seed", range(8))
def test_san_matches_python_chess_on_random_games(seed: int) -> None:
    """Every legal move of every position along random games, from varied start positions."""
    rng = random.Random(seed)
    fens = [chess.STARTING_FEN] + [fen for _, fen, _ in PERFT_POSITIONS]
    checked = 0
    for _ in range(4):
        fen = rng.choice(fens)
        position = Position(fen)
        board = chess.Board(fen)
        for _ply in range(60):
            if board.is_game_over():
                break
            for move in board.legal_moves:
                assert position.san(move.uci()) == board.san(move), (board.fen(), move.uci())
                checked += 1
            moves = list(board.legal_moves)
            noisy = [m for m in moves if board.is_capture(m) or m.promotion]
            move = rng.choice(noisy) if noisy and rng.random() < 0.5 else rng.choice(moves)
            board.push(move)
            position.push_uci(move.uci())
    assert checked > 500
