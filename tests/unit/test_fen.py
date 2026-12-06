"""FEN parsing, serialization and position validation."""

from __future__ import annotations

import pytest

from ferz.core.constants import BLACK, CASTLE_ALL, E4, NO_SQUARE, STARTING_FEN, W_KING, WHITE
from ferz.core.fen import FenError, parse_fen
from ferz.core.position import InvalidPositionError, Position
from tests.perft.positions import PERFT_POSITIONS

ROUND_TRIP_FENS = [
    STARTING_FEN,
    "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1",
    "rnbqkbnr/ppp1pppp/8/8/3pP3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 3",
    "8/8/8/8/8/8/8/K6k w - - 99 120",
    "r3k2r/8/8/8/8/8/8/R3K2R w Kq - 12 40",
    *[fen for _, fen, _ in PERFT_POSITIONS],
]


@pytest.mark.parametrize("fen", ROUND_TRIP_FENS)
def test_round_trip(fen: str) -> None:
    assert Position(fen).fen() == fen


def test_starting_position_fields() -> None:
    pos = Position.starting()
    assert pos.side == WHITE
    assert pos.castling == CASTLE_ALL
    assert pos.ep_square == NO_SQUARE
    assert (pos.halfmove, pos.fullmove) == (0, 1)
    assert pos.piece_at(4) == W_KING
    assert pos.occupied.bit_count() == 32


def test_four_field_fen_defaults_counters() -> None:
    fields = parse_fen("8/8/8/8/4P3/8/8/K6k b - e3")
    assert (fields.halfmove, fields.fullmove) == (0, 1)
    assert fields.side == BLACK
    assert fields.ep_square == E4 - 8


@pytest.mark.parametrize(
    "fen",
    [
        "",
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP w KQkq - 0 1",  # 7 ranks
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0",  # 5 fields
        "rnbqkbnr/pppppppp/9/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",  # 9 squares
        "rnbqkbnr/pppppppp/44/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",  # consecutive digits
        "rnbqkbnr/ppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",  # 7 squares
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNX w KQkq - 0 1",  # bad piece
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR x KQkq - 0 1",  # bad side
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkx - 0 1",  # bad castling
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KKQ - 0 1",  # duplicate castling
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq e9 0 1",  # bad ep square
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq e3 0 1",  # ep rank vs side
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - -1 1",  # negative clock
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 0",  # fullmove 0
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - a 1",  # non-numeric
    ],
)
def test_malformed_fen_rejected(fen: str) -> None:
    with pytest.raises(FenError):
        Position(fen)


@pytest.mark.parametrize(
    ("fen", "fragment"),
    [
        ("8/8/8/8/8/8/8/K7 w - - 0 1", "black must have exactly one king"),
        ("k7/8/8/8/8/8/8/KK6 w - - 0 1", "white must have exactly one king"),
        ("k7/8/8/8/8/8/8/K6P w - - 0 1", "pawns on the first or last rank"),
        ("k6R/8/8/8/8/8/8/K7 w - - 0 1", "the side not to move is in check"),
        ("k7/8/8/8/8/8/8/K7 w K - 0 1", "white castling rights without a king on e1"),
        ("r3k3/8/8/8/8/8/8/4K3 b k - 0 1", "black kingside castling right without a rook on h8"),
        ("k7/8/8/8/8/8/8/K7 w - e6 0 1", "en-passant square e6 is inconsistent"),
        ("k7/pppppppp/p7/8/8/8/8/K7 w - - 0 1", "black has more than 8 pawns"),
    ],
)
def test_illegal_positions_rejected(fen: str, fragment: str) -> None:
    with pytest.raises(InvalidPositionError, match=fragment):
        Position(fen)
    # Syntax-only loading is still possible when validation is disabled (if kings exist).
    assert fragment in "; ".join(Position(fen, validate=False).validation_errors())


def test_fen_error_is_value_error() -> None:
    assert issubclass(FenError, ValueError)
    assert issubclass(InvalidPositionError, ValueError)
