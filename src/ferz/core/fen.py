"""Forsyth-Edwards Notation parsing and serialization (syntax level).

``parse_fen`` performs *syntactic* validation only: field count, rank structure, piece letters,
side, castling letters, en-passant square shape and counters. Whether the resulting position is
legal chess (one king each, side not to move not in check, ...) is checked separately by
``Position.validation_errors``.

Accepted input: the standard six fields. For compatibility with EPD-style input, the two move
counters may be omitted, in which case they default to ``0 1``.

En passant: the field is stored verbatim and written back verbatim, so a FEN round-trips
exactly. (The Zobrist key ignores the field unless an en-passant capture is legal; see
``docs/DECISIONS.md`` D7.)
"""

from __future__ import annotations

from dataclasses import dataclass

from ferz.core.constants import (
    BLACK,
    CASTLE_BK,
    CASTLE_BQ,
    CASTLE_WK,
    CASTLE_WQ,
    EMPTY,
    NO_SQUARE,
    PIECE_FROM_SYMBOL,
    PIECE_SYMBOLS,
    SQUARE_NAMES,
    WHITE,
)


class FenError(ValueError):
    """Raised for syntactically malformed FEN strings."""


@dataclass(frozen=True, slots=True)
class FenFields:
    board: tuple[int, ...]  # 64 piece codes, a1=0
    side: int
    castling: int
    ep_square: int
    halfmove: int
    fullmove: int


_CASTLING_LETTERS = {"K": CASTLE_WK, "Q": CASTLE_WQ, "k": CASTLE_BK, "q": CASTLE_BQ}


def parse_fen(fen: str) -> FenFields:
    fields = fen.split()
    if len(fields) == 4:
        fields += ["0", "1"]
    if len(fields) != 6:
        raise FenError(f"FEN must have 6 space-separated fields, got {len(fields)}: {fen!r}")
    placement, side_text, castling_text, ep_text, half_text, full_text = fields

    board = [EMPTY] * 64
    ranks = placement.split("/")
    if len(ranks) != 8:
        raise FenError(f"piece placement must have 8 ranks, got {len(ranks)}")
    for i, rank_text in enumerate(ranks):
        rank = 7 - i
        file = 0
        previous_digit = False
        for ch in rank_text:
            if ch.isdigit():
                if previous_digit:
                    raise FenError(f"consecutive digits in rank {rank + 1}: {rank_text!r}")
                if ch not in "12345678":
                    raise FenError(f"invalid empty-square count {ch!r} in rank {rank + 1}")
                file += int(ch)
                previous_digit = True
            elif ch in PIECE_FROM_SYMBOL:
                if file >= 8:
                    raise FenError(f"rank {rank + 1} has more than 8 squares: {rank_text!r}")
                board[rank * 8 + file] = PIECE_FROM_SYMBOL[ch]
                file += 1
                previous_digit = False
            else:
                raise FenError(f"invalid character {ch!r} in piece placement")
        if file != 8:
            raise FenError(f"rank {rank + 1} does not describe 8 squares: {rank_text!r}")

    if side_text == "w":
        side = WHITE
    elif side_text == "b":
        side = BLACK
    else:
        raise FenError(f"side to move must be 'w' or 'b', got {side_text!r}")

    castling = 0
    if castling_text != "-":
        for ch in castling_text:
            if ch not in _CASTLING_LETTERS:
                raise FenError(f"invalid castling character {ch!r}")
            if castling & _CASTLING_LETTERS[ch]:
                raise FenError(f"duplicate castling character {ch!r}")
            castling |= _CASTLING_LETTERS[ch]

    ep_square = NO_SQUARE
    if ep_text != "-":
        if ep_text not in SQUARE_NAMES:
            raise FenError(f"invalid en-passant square {ep_text!r}")
        ep_square = SQUARE_NAMES.index(ep_text)
        expected_rank = 5 if side == WHITE else 2
        if ep_square >> 3 != expected_rank:
            raise FenError(
                f"en-passant square {ep_text!r} is impossible with "
                f"{'white' if side == WHITE else 'black'} to move"
            )

    try:
        halfmove = int(half_text)
        fullmove = int(full_text)
    except ValueError as exc:
        raise FenError(f"move counters must be integers: {half_text!r} {full_text!r}") from exc
    if not half_text.isdigit() or halfmove < 0:
        raise FenError(f"halfmove clock must be a non-negative integer, got {half_text!r}")
    if not full_text.isdigit() or fullmove < 1:
        raise FenError(f"fullmove number must be a positive integer, got {full_text!r}")

    return FenFields(tuple(board), side, castling, ep_square, halfmove, fullmove)


def placement_to_fen(board: list[int] | tuple[int, ...]) -> str:
    rows = []
    for rank in range(7, -1, -1):
        row = ""
        empty = 0
        for file in range(8):
            piece = board[rank * 8 + file]
            if piece == EMPTY:
                empty += 1
            else:
                if empty:
                    row += str(empty)
                    empty = 0
                row += PIECE_SYMBOLS[piece]
        if empty:
            row += str(empty)
        rows.append(row)
    return "/".join(rows)


def castling_to_fen(castling: int) -> str:
    text = "".join(ch for ch, bit in _CASTLING_LETTERS.items() if castling & bit)
    return text or "-"


def build_fen(
    board: list[int] | tuple[int, ...],
    side: int,
    castling: int,
    ep_square: int,
    halfmove: int,
    fullmove: int,
) -> str:
    ep_text = SQUARE_NAMES[ep_square] if ep_square != NO_SQUARE else "-"
    side_text = "w" if side == WHITE else "b"
    return (
        f"{placement_to_fen(board)} {side_text} {castling_to_fen(castling)} "
        f"{ep_text} {halfmove} {fullmove}"
    )
