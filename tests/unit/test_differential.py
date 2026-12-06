"""Randomized differential tests against python-chess and a naive reference generator.

Games are played with deterministic seeds. Moves are chosen with a bias towards captures and
promotions so that games reach sparse endgames, promotions and draw rules.
"""

from __future__ import annotations

import random

import chess
import pytest

from ferz.core.move import move_to_uci
from ferz.core.position import Position, Termination
from tests.perft.positions import PERFT_POSITIONS
from tests.reference import reference_legal_moves

_TERMINATION_MAP = {
    chess.Termination.CHECKMATE: Termination.CHECKMATE,
    chess.Termination.STALEMATE: Termination.STALEMATE,
    chess.Termination.INSUFFICIENT_MATERIAL: Termination.INSUFFICIENT_MATERIAL,
    chess.Termination.SEVENTYFIVE_MOVES: Termination.SEVENTYFIVE_MOVES,
    chess.Termination.FIVEFOLD_REPETITION: Termination.FIVEFOLD_REPETITION,
}

START_FENS = [chess.STARTING_FEN] + [fen for _, fen, _ in PERFT_POSITIONS]


def _pick(rng: random.Random, board: chess.Board) -> chess.Move:
    moves = list(board.legal_moves)
    noisy = [m for m in moves if board.is_capture(m) or m.promotion]
    if noisy and rng.random() < 0.5:
        return rng.choice(noisy)
    return rng.choice(moves)


def _compare(pos: Position, board: chess.Board) -> None:
    ours = sorted(pos.legal_moves())
    theirs = sorted(m.uci() for m in board.legal_moves)
    assert ours == theirs, board.fen()
    assert pos.fen() == board.fen(en_passant="fen")
    assert pos.in_check() == board.is_check()
    assert pos.is_insufficient_material() == board.is_insufficient_material(), board.fen()
    assert pos.repetition_count() >= 3 or not board.is_repetition(3)
    assert pos.is_fivefold_repetition() == board.is_fivefold_repetition()
    ours_outcome = pos.outcome()
    theirs_outcome = board.outcome()
    if theirs_outcome is None:
        assert ours_outcome is None, board.fen()
    else:
        assert ours_outcome is not None, board.fen()
        assert ours_outcome.termination == _TERMINATION_MAP[theirs_outcome.termination]
        expected_winner = None if theirs_outcome.winner is None else int(not theirs_outcome.winner)
        assert ours_outcome.winner == expected_winner


@pytest.mark.parametrize("seed", range(40))
def test_random_games_match_python_chess(seed: int) -> None:
    rng = random.Random(seed)
    fen = START_FENS[seed % len(START_FENS)]
    pos = Position(fen)
    board = chess.Board(fen)
    for _ply in range(300):
        _compare(pos, board)
        if board.is_game_over():
            break
        move = _pick(rng, board)
        pos.push_uci(move.uci())
        board.push(move)
    pos.check_consistency()
    # Unwind the whole game and check we return to the starting FEN.
    while pos.move_stack:
        pos.pop()
        board.pop()
        assert pos.fen() == board.fen(en_passant="fen")
    pos.check_consistency()


@pytest.mark.parametrize("seed", range(15))
def test_random_games_match_naive_generator(seed: int) -> None:
    rng = random.Random(1000 + seed)
    pos = Position(START_FENS[seed % len(START_FENS)])
    for _ply in range(120):
        fast = sorted(pos.gen_legal())
        slow = sorted(reference_legal_moves(pos))
        assert fast == slow, (pos.fen(), [move_to_uci(m) for m in set(fast) ^ set(slow)])
        if not fast:
            break
        pos.make(rng.choice(fast))
        pos.check_consistency()


def test_repetition_counts_match_python_chess() -> None:
    pos = Position()
    board = chess.Board()
    shuffle = ["g1f3", "g8f6", "f3g1", "f6g8"] * 5
    for uci in shuffle:
        pos.push_uci(uci)
        board.push_uci(uci)
        for count in (2, 3, 4, 5):
            assert (pos.repetition_count() >= count) == board.is_repetition(count), (uci, count)
