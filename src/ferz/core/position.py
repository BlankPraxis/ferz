"""The chess position: board state, make/unmake, hashing and game-termination rules.

``Position`` exposes two API tiers:

* **Internal / fast** (used by search): ``gen_legal``, ``gen_noisy``, ``make``, ``unmake``,
  ``make_null``, ``unmake_null``, ``in_check``. Moves are ints, nothing is validated — callers
  must only ``make`` moves produced by the generator for the *current* position.
* **Public / safe**: ``legal_moves``, ``parse_uci``, ``push_uci``, ``push``, ``pop``, ``fen``,
  ``outcome`` and friends. Inputs are validated and errors raise ``ValueError`` subclasses.

See ``docs/ARCHITECTURE.md`` for field meanings and invariants.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

from ferz.core.attacks import PAWN_ATTACKS
from ferz.core.bitboard import DARK_SQUARES, FULL, LIGHT_SQUARES
from ferz.core.constants import (
    A1,
    A8,
    BISHOP,
    BLACK,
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
    EMPTY,
    F1,
    F8,
    G1,
    G8,
    H1,
    H8,
    KING,
    KNIGHT,
    NO_SQUARE,
    PAWN,
    PIECE_CODE_LIMIT,
    PIECE_SYMBOLS,
    PIECES,
    QUEEN,
    ROOK,
    SQUARE_NAMES,
    STARTING_FEN,
    UNICODE_PIECES,
    WHITE,
)
from ferz.core.fen import FenError, build_fen, parse_fen
from ferz.core.move import (
    FLAG_CASTLE,
    FLAG_DOUBLE_PUSH,
    FLAG_EN_PASSANT,
    NULL_MOVE,
    move_to_uci,
    parse_uci_squares,
)
from ferz.core.movegen import (
    attackers_to,
    en_passant_is_legal,
    generate_moves,
    square_attacked,
)
from ferz.core.san import move_to_san
from ferz.core.zobrist import CASTLING_KEYS, EP_KEYS, PIECE_KEYS, SIDE_KEY
from ferz.evaluation.psqt import PHASE, PSQT_EG, PSQT_MG


class InvalidPositionError(ValueError):
    """Raised when a position is syntactically valid but not a legal chess position."""


class IllegalMoveError(ValueError):
    """Raised when a move is malformed or not legal in the current position."""


class Termination(enum.Enum):
    CHECKMATE = "checkmate"
    STALEMATE = "stalemate"
    INSUFFICIENT_MATERIAL = "insufficient material"
    SEVENTYFIVE_MOVES = "seventy-five-move rule"
    FIVEFOLD_REPETITION = "fivefold repetition"
    FIFTY_MOVES = "fifty-move rule"
    THREEFOLD_REPETITION = "threefold repetition"


@dataclass(frozen=True, slots=True)
class Outcome:
    """How a game ended. ``winner`` is WHITE (0), BLACK (1) or ``None`` for a draw."""

    termination: Termination
    winner: int | None

    def result(self) -> str:
        """PGN-style result string."""
        if self.winner is None:
            return "1/2-1/2"
        return "1-0" if self.winner == WHITE else "0-1"


# Castling-rights mask per square: rights &= CASTLING_MASK[from] & CASTLING_MASK[to].
_CASTLING_MASK = [15] * 64
_CASTLING_MASK[E1] = 15 ^ (CASTLE_WK | CASTLE_WQ)
_CASTLING_MASK[H1] = 15 ^ CASTLE_WK
_CASTLING_MASK[A1] = 15 ^ CASTLE_WQ
_CASTLING_MASK[E8] = 15 ^ (CASTLE_BK | CASTLE_BQ)
_CASTLING_MASK[H8] = 15 ^ CASTLE_BK
_CASTLING_MASK[A8] = 15 ^ CASTLE_BQ

# King destination -> (rook from, rook to) for castling moves.
_CASTLE_ROOK = {G1: (H1, F1), C1: (A1, D1), G8: (H8, F8), C8: (A8, D8)}

_W_ROOK = ROOK
_B_ROOK = ROOK | 8

_UndoRecord = tuple[int, int, int, int, int, int, int, int, int, int]
# (move, captured, castling, ep_square, halfmove, hash, mg, eg, phase, ep_key)


class Position:
    """A chess position with reversible move making. See module docstring for API tiers."""

    __slots__ = (
        "_undo",
        "bb",
        "board",
        "castling",
        "eg",
        "ep_key",
        "ep_square",
        "fullmove",
        "halfmove",
        "hash",
        "history",
        "mg",
        "occ",
        "phase",
        "side",
    )

    board: list[int]
    bb: list[int]
    occ: list[int]
    side: int
    castling: int
    ep_square: int
    ep_key: int
    halfmove: int
    fullmove: int
    hash: int
    mg: int
    eg: int
    phase: int
    history: list[int]
    _undo: list[_UndoRecord]

    def __init__(self, fen: str = STARTING_FEN, *, validate: bool = True) -> None:
        """Create a position from FEN (the standard starting position by default).

        Raises ``FenError`` for malformed FEN and ``InvalidPositionError`` for illegal positions
        (unless ``validate`` is false — the engine then requires at least one king per side).
        """
        fields = parse_fen(fen)
        self.board = list(fields.board)
        self.side = fields.side
        self.castling = fields.castling
        self.ep_square = fields.ep_square
        self.halfmove = fields.halfmove
        self.fullmove = fields.fullmove
        self.history = []
        self._undo = []
        self._rebuild_derived_state()
        if validate:
            errors = self.validation_errors()
            if errors:
                raise InvalidPositionError("; ".join(errors))

    # ------------------------------------------------------------------ construction

    @classmethod
    def starting(cls) -> Position:
        return cls(STARTING_FEN)

    @classmethod
    def from_fen(cls, fen: str, *, validate: bool = True) -> Position:
        return cls(fen, validate=validate)

    def copy(self) -> Position:
        """Independent deep copy, including move history (so ``pop`` works on the copy)."""
        other = Position.__new__(Position)
        other.board = self.board[:]
        other.bb = self.bb[:]
        other.occ = self.occ[:]
        other.side = self.side
        other.castling = self.castling
        other.ep_square = self.ep_square
        other.ep_key = self.ep_key
        other.halfmove = self.halfmove
        other.fullmove = self.fullmove
        other.hash = self.hash
        other.mg = self.mg
        other.eg = self.eg
        other.phase = self.phase
        other.history = self.history[:]
        other._undo = self._undo[:]
        return other

    def _rebuild_derived_state(self) -> None:
        """Recompute bitboards, accumulators and hash from ``board`` and the scalar fields."""
        self.bb = [0] * PIECE_CODE_LIMIT
        self.occ = [0, 0]
        mg = eg = phase = 0
        for sq, piece in enumerate(self.board):
            if piece:
                self.bb[piece] |= 1 << sq
                self.occ[piece >> 3] |= 1 << sq
                mg += PSQT_MG[piece][sq]
                eg += PSQT_EG[piece][sq]
                phase += PHASE[piece]
        self.mg, self.eg, self.phase = mg, eg, phase
        self.ep_key = 0
        if self.bb[KING] and self.bb[KING | 8] and self._ep_capture_possible():
            self.ep_key = EP_KEYS[self.ep_square & 7]
        self.hash = self.compute_hash()

    def _ep_capture_possible(self) -> bool:
        """Is there a legal en-passant capture for the side to move?"""
        ep = self.ep_square
        if ep == NO_SQUARE:
            return False
        us = self.side
        if not self.bb[KING | us << 3]:
            return False
        captured_sq = ep - 8 if us == WHITE else ep + 8
        if self.board[captured_sq] != (PAWN | (us ^ 1) << 3) or self.board[ep] != EMPTY:
            return False
        candidates = PAWN_ATTACKS[us ^ 1][ep] & self.bb[PAWN | us << 3]
        while candidates:
            low = candidates & -candidates
            candidates ^= low
            if en_passant_is_legal(self, low.bit_length() - 1, ep):
                return True
        return False

    def compute_hash(self) -> int:
        """Zobrist key computed from scratch (for verification of the incremental key)."""
        h = 0
        for sq, piece in enumerate(self.board):
            if piece:
                h ^= PIECE_KEYS[piece][sq]
        if self.side == BLACK:
            h ^= SIDE_KEY
        h ^= CASTLING_KEYS[self.castling]
        if self._ep_capture_possible():
            h ^= EP_KEYS[self.ep_square & 7]
        return h

    # ------------------------------------------------------------------ validation

    def validation_errors(self) -> list[str]:
        """Return reasons why this is not a legal chess position (empty list if it is)."""
        errors: list[str] = []
        bb = self.bb
        for color, name in ((WHITE, "white"), (BLACK, "black")):
            kings = bb[KING | color << 3].bit_count()
            if kings != 1:
                errors.append(f"{name} must have exactly one king (found {kings})")
            if bb[PAWN | color << 3].bit_count() > 8:
                errors.append(f"{name} has more than 8 pawns")
            if self.occ[color].bit_count() > 16:
                errors.append(f"{name} has more than 16 pieces")
        if (bb[PAWN] | bb[PAWN | 8]) & 0xFF000000000000FF:
            errors.append("pawns on the first or last rank")
        if errors:
            return errors  # later checks need exactly one king per side
        them = self.side ^ 1
        their_king = bb[KING | them << 3].bit_length() - 1
        if square_attacked(bb, their_king, self.side, self.occ[0] | self.occ[1]):
            errors.append("the side not to move is in check")
        board = self.board
        rights = self.castling
        if rights & (CASTLE_WK | CASTLE_WQ) and board[E1] != KING:
            errors.append("white castling rights without a king on e1")
        if rights & CASTLE_WK and board[H1] != _W_ROOK:
            errors.append("white kingside castling right without a rook on h1")
        if rights & CASTLE_WQ and board[A1] != _W_ROOK:
            errors.append("white queenside castling right without a rook on a1")
        if rights & (CASTLE_BK | CASTLE_BQ) and board[E8] != (KING | 8):
            errors.append("black castling rights without a king on e8")
        if rights & CASTLE_BK and board[H8] != _B_ROOK:
            errors.append("black kingside castling right without a rook on h8")
        if rights & CASTLE_BQ and board[A8] != _B_ROOK:
            errors.append("black queenside castling right without a rook on a8")
        ep = self.ep_square
        if ep != NO_SQUARE:
            pushed = ep - 8 if self.side == WHITE else ep + 8
            origin = ep + 8 if self.side == WHITE else ep - 8
            if board[pushed] != (PAWN | them << 3) or board[ep] or board[origin]:
                errors.append(f"en-passant square {SQUARE_NAMES[ep]} is inconsistent")
        return errors

    def check_consistency(self) -> None:
        """Assert internal invariants (board/bitboards/accumulators/hash agree). For tests."""
        bb = [0] * PIECE_CODE_LIMIT
        occ = [0, 0]
        mg = eg = phase = 0
        for sq, piece in enumerate(self.board):
            if piece:
                assert piece in PIECES, f"bad piece code {piece} on {SQUARE_NAMES[sq]}"
                bb[piece] |= 1 << sq
                occ[piece >> 3] |= 1 << sq
                mg += PSQT_MG[piece][sq]
                eg += PSQT_EG[piece][sq]
                phase += PHASE[piece]
        assert bb == self.bb, "piece bitboards disagree with mailbox"
        assert occ == self.occ, "occupancy disagrees with mailbox"
        assert all(0 <= b <= FULL for b in self.bb + self.occ), "bitboard out of 64-bit range"
        assert (mg, eg, phase) == (self.mg, self.eg, self.phase), "eval accumulators drifted"
        assert self.hash == self.compute_hash(), "incremental hash differs from recomputation"
        expected_ep_key = EP_KEYS[self.ep_square & 7] if self._ep_capture_possible() else 0
        assert self.ep_key == expected_ep_key, "ep_key inconsistent"
        assert len(self.history) == len(self._undo), "history/undo length mismatch"

    # ------------------------------------------------------------------ queries

    def piece_at(self, sq: int) -> int:
        return self.board[sq]

    def king_square(self, color: int) -> int:
        return self.bb[KING | color << 3].bit_length() - 1

    @property
    def occupied(self) -> int:
        return self.occ[0] | self.occ[1]

    def in_check(self) -> bool:
        us = self.side
        king = self.bb[KING | us << 3].bit_length() - 1
        return square_attacked(self.bb, king, us ^ 1, self.occ[0] | self.occ[1])

    def is_check(self) -> bool:
        return self.in_check()

    def checkers(self) -> int:
        """Bitboard of enemy pieces giving check to the side to move."""
        us = self.side
        king = self.bb[KING | us << 3].bit_length() - 1
        return attackers_to(self.bb, king, us ^ 1, self.occ[0] | self.occ[1])

    def is_attacked(self, sq: int, by: int) -> bool:
        return square_attacked(self.bb, sq, by, self.occ[0] | self.occ[1])

    def is_capture(self, move: int) -> bool:
        return self.board[(move >> 6) & 63] != EMPTY or move >> 15 == FLAG_EN_PASSANT

    def gives_check(self, move: int) -> bool:
        """Does ``move`` (legal in this position) give check? Uses make/unmake."""
        self.make(move)
        check = self.in_check()
        self.unmake()
        return check

    # ------------------------------------------------------------------ move generation

    def gen_legal(self) -> list[int]:
        """All legal moves as encoded ints (internal tier)."""
        return generate_moves(self, False)

    def gen_noisy(self) -> list[int]:
        """Legal captures and queen promotions (internal tier; intended when not in check)."""
        return generate_moves(self, True)

    # ------------------------------------------------------------------ make / unmake

    def make(self, move: int) -> None:
        """Play a legal move (internal tier: ``move`` must come from ``gen_legal``)."""
        board = self.board
        bb = self.bb
        occ = self.occ
        us = self.side
        them = us ^ 1
        frm = move & 63
        to = (move >> 6) & 63
        flag = move >> 15
        piece = board[frm]
        captured = board[to]
        h = self.hash
        mg = self.mg
        eg = self.eg
        self._undo.append(
            (
                move,
                captured,
                self.castling,
                self.ep_square,
                self.halfmove,
                h,
                mg,
                eg,
                self.phase,
                self.ep_key,
            )
        )
        self.history.append(h)
        h ^= self.ep_key

        if captured:
            bit = 1 << to
            bb[captured] ^= bit
            occ[them] ^= bit
            h ^= PIECE_KEYS[captured][to]
            mg -= PSQT_MG[captured][to]
            eg -= PSQT_EG[captured][to]
            self.phase -= PHASE[captured]
            self.halfmove = 0
        elif piece & 7 == PAWN:
            self.halfmove = 0
        else:
            self.halfmove += 1

        move_bits = (1 << frm) | (1 << to)
        bb[piece] ^= move_bits
        occ[us] ^= move_bits
        board[frm] = EMPTY
        board[to] = piece
        keys = PIECE_KEYS[piece]
        h ^= keys[frm] ^ keys[to]
        table = PSQT_MG[piece]
        mg += table[to] - table[frm]
        table = PSQT_EG[piece]
        eg += table[to] - table[frm]

        self.ep_square = NO_SQUARE
        self.ep_key = 0
        if flag:
            if flag == FLAG_DOUBLE_PUSH:
                self.ep_square = (frm + to) >> 1
            elif flag == FLAG_CASTLE:
                rook_from, rook_to = _CASTLE_ROOK[to]
                rook = board[rook_from]
                rook_bits = (1 << rook_from) | (1 << rook_to)
                bb[rook] ^= rook_bits
                occ[us] ^= rook_bits
                board[rook_from] = EMPTY
                board[rook_to] = rook
                keys = PIECE_KEYS[rook]
                h ^= keys[rook_from] ^ keys[rook_to]
                table = PSQT_MG[rook]
                mg += table[rook_to] - table[rook_from]
                table = PSQT_EG[rook]
                eg += table[rook_to] - table[rook_from]
            else:  # en passant
                cap_sq = to - 8 if us == WHITE else to + 8
                cap_piece = PAWN | them << 3
                bit = 1 << cap_sq
                bb[cap_piece] ^= bit
                occ[them] ^= bit
                board[cap_sq] = EMPTY
                h ^= PIECE_KEYS[cap_piece][cap_sq]
                mg -= PSQT_MG[cap_piece][cap_sq]
                eg -= PSQT_EG[cap_piece][cap_sq]

        promotion = (move >> 12) & 7
        if promotion:
            new_piece = promotion | us << 3
            bit = 1 << to
            bb[piece] ^= bit
            bb[new_piece] ^= bit
            board[to] = new_piece
            h ^= PIECE_KEYS[piece][to] ^ PIECE_KEYS[new_piece][to]
            mg += PSQT_MG[new_piece][to] - PSQT_MG[piece][to]
            eg += PSQT_EG[new_piece][to] - PSQT_EG[piece][to]
            self.phase += PHASE[new_piece]

        rights = self.castling
        if rights:
            new_rights = rights & _CASTLING_MASK[frm] & _CASTLING_MASK[to]
            if new_rights != rights:
                h ^= CASTLING_KEYS[rights] ^ CASTLING_KEYS[new_rights]
                self.castling = new_rights

        if us == BLACK:
            self.fullmove += 1
        self.side = them
        h ^= SIDE_KEY
        self.mg = mg
        self.eg = eg
        self.hash = h

        # Hash the en-passant file only if the reply can legally capture en passant.
        if flag == FLAG_DOUBLE_PUSH:
            ep = self.ep_square
            candidates = PAWN_ATTACKS[us][ep] & bb[PAWN | them << 3]
            while candidates:
                low = candidates & -candidates
                candidates ^= low
                if en_passant_is_legal(self, low.bit_length() - 1, ep):
                    self.ep_key = EP_KEYS[ep & 7]
                    self.hash = h ^ self.ep_key
                    break

    def unmake(self) -> int:
        """Take back the last move made with ``make``; returns that move."""
        (
            move,
            captured,
            self.castling,
            self.ep_square,
            self.halfmove,
            self.hash,
            self.mg,
            self.eg,
            self.phase,
            self.ep_key,
        ) = self._undo.pop()
        self.history.pop()
        if move == NULL_MOVE:
            self.side ^= 1
            return move
        board = self.board
        bb = self.bb
        occ = self.occ
        them = self.side
        us = them ^ 1
        self.side = us
        if us == BLACK:
            self.fullmove -= 1
        frm = move & 63
        to = (move >> 6) & 63
        piece = board[to]
        from_bit = 1 << frm
        to_bit = 1 << to
        if (move >> 12) & 7:
            bb[piece] ^= to_bit
            piece = PAWN | us << 3
            bb[piece] ^= from_bit
        else:
            bb[piece] ^= from_bit | to_bit
        occ[us] ^= from_bit | to_bit
        board[frm] = piece
        board[to] = captured
        if captured:
            bb[captured] ^= to_bit
            occ[them] ^= to_bit
        flag = move >> 15
        if flag == FLAG_CASTLE:
            rook_from, rook_to = _CASTLE_ROOK[to]
            rook = board[rook_to]
            rook_bits = (1 << rook_from) | (1 << rook_to)
            bb[rook] ^= rook_bits
            occ[us] ^= rook_bits
            board[rook_to] = EMPTY
            board[rook_from] = rook
        elif flag == FLAG_EN_PASSANT:
            cap_sq = to - 8 if us == WHITE else to + 8
            cap_piece = PAWN | them << 3
            bit = 1 << cap_sq
            bb[cap_piece] ^= bit
            occ[them] ^= bit
            board[cap_sq] = cap_piece
        return move

    def make_null(self) -> None:
        """Pass the turn (for null-move pruning). Must not be used while in check.

        The halfmove clock is reset so that repetition detection never looks across a null move.
        """
        h = self.hash
        self._undo.append(
            (
                NULL_MOVE,
                EMPTY,
                self.castling,
                self.ep_square,
                self.halfmove,
                h,
                self.mg,
                self.eg,
                self.phase,
                self.ep_key,
            )
        )
        self.history.append(h)
        self.hash = h ^ self.ep_key ^ SIDE_KEY
        self.ep_square = NO_SQUARE
        self.ep_key = 0
        self.halfmove = 0
        self.side ^= 1

    def unmake_null(self) -> None:
        self.unmake()

    # ------------------------------------------------------------------ repetition / draws

    def repetition_count(self) -> int:
        """How many times the current position has occurred, including now.

        Only positions since the last irreversible move (pawn move or capture) are compared,
        stepping two plies at a time so that the side to move matches.
        """
        history = self.history
        n = len(history)
        limit = min(self.halfmove, n)
        key = self.hash
        count = 1
        i = 4
        while i <= limit:
            if history[n - i] == key:
                count += 1
            i += 2
        return count

    def is_repetition(self) -> bool:
        """Has the current position occurred before (twofold)? Used by search."""
        history = self.history
        n = len(history)
        limit = min(self.halfmove, n)
        key = self.hash
        i = 4
        while i <= limit:
            if history[n - i] == key:
                return True
            i += 2
        return False

    def has_insufficient_material(self, color: int) -> bool:
        """Can ``color`` never deliver checkmate, whatever the opponent does?

        True for a bare king, king + single knight (when the opponent has nothing but king and
        queens that could block), and king + bishops when every bishop on the board stands on
        squares of one colour and there are no pawns or knights.
        """
        bb = self.bb
        ours = self.occ[color]
        o = color << 3
        if bb[PAWN | o] | bb[ROOK | o] | bb[QUEEN | o]:
            return False
        if bb[KNIGHT | o]:
            theirs = self.occ[color ^ 1]
            t = (color ^ 1) << 3
            return ours.bit_count() <= 2 and not (theirs & ~(bb[KING | t] | bb[QUEEN | t]))
        if bb[BISHOP | o]:
            bishops = bb[BISHOP] | bb[BISHOP | 8]
            same_colour = not bishops & DARK_SQUARES or not bishops & LIGHT_SQUARES
            pawns_or_knights = bb[PAWN] | bb[PAWN | 8] | bb[KNIGHT] | bb[KNIGHT | 8]
            return same_colour and not pawns_or_knights
        return True

    def is_insufficient_material(self) -> bool:
        """Dead position by material: neither side can possibly checkmate."""
        return self.has_insufficient_material(WHITE) and self.has_insufficient_material(BLACK)

    def is_checkmate(self) -> bool:
        return self.in_check() and not self.gen_legal()

    def is_stalemate(self) -> bool:
        return not self.in_check() and not self.gen_legal()

    def is_seventyfive_moves(self) -> bool:
        """Automatic draw: 75 moves by each side without capture or pawn move (mate excepted)."""
        return self.halfmove >= 150 and bool(self.gen_legal())

    def is_fivefold_repetition(self) -> bool:
        return self.repetition_count() >= 5

    def can_claim_fifty_moves(self) -> bool:
        return self.halfmove >= 100 and bool(self.gen_legal())

    def can_claim_threefold_repetition(self) -> bool:
        """The current position has occurred at least three times."""
        return self.repetition_count() >= 3

    def can_claim_draw(self) -> bool:
        return self.can_claim_fifty_moves() or self.can_claim_threefold_repetition()

    def outcome(self, *, claim_draw: bool = False) -> Outcome | None:
        """Return the game outcome, or ``None`` if the game is not over.

        Automatic endings (checkmate, stalemate, dead position by insufficient material,
        75-move rule, fivefold repetition) are always reported. Claimable draws (50-move rule,
        threefold repetition) are only reported with ``claim_draw=True``. Checkmate takes
        precedence over every draw rule.
        """
        moves = self.gen_legal()
        if not moves:
            if self.in_check():
                return Outcome(Termination.CHECKMATE, self.side ^ 1)
            return Outcome(Termination.STALEMATE, None)
        if self.is_insufficient_material():
            return Outcome(Termination.INSUFFICIENT_MATERIAL, None)
        if self.halfmove >= 150:
            return Outcome(Termination.SEVENTYFIVE_MOVES, None)
        repetitions = self.repetition_count()
        if repetitions >= 5:
            return Outcome(Termination.FIVEFOLD_REPETITION, None)
        if claim_draw:
            if self.halfmove >= 100:
                return Outcome(Termination.FIFTY_MOVES, None)
            if repetitions >= 3:
                return Outcome(Termination.THREEFOLD_REPETITION, None)
        return None

    def is_game_over(self, *, claim_draw: bool = False) -> bool:
        return self.outcome(claim_draw=claim_draw) is not None

    # ------------------------------------------------------------------ public move API

    def legal_moves(self) -> list[str]:
        """Legal moves in UCI notation."""
        return [move_to_uci(m) for m in self.gen_legal()]

    def parse_uci(self, text: str) -> int:
        """Convert UCI text to an encoded legal move; raise ``IllegalMoveError`` otherwise."""
        try:
            from_sq, to_sq, promotion = parse_uci_squares(text.strip())
        except ValueError as exc:
            raise IllegalMoveError(str(exc)) from exc
        for move in self.gen_legal():
            if move & 63 == from_sq and (move >> 6) & 63 == to_sq and (move >> 12) & 7 == promotion:
                return move
        raise IllegalMoveError(f"illegal move {text!r} in position {self.fen()}")

    def is_legal_uci(self, text: str) -> bool:
        try:
            self.parse_uci(text)
        except IllegalMoveError:
            return False
        return True

    def san(self, move: str | int) -> str:
        """Standard Algebraic Notation of a legal move given in UCI text or as an encoded int."""
        encoded = self.parse_uci(move) if isinstance(move, str) else move
        if isinstance(move, int) and move not in self.gen_legal():
            raise IllegalMoveError(f"illegal move {move_to_uci(move)!r} in {self.fen()}")
        return move_to_san(self, encoded)

    def push(self, move: int) -> None:
        """Play an encoded move after checking that it is legal."""
        if move not in self.gen_legal():
            raise IllegalMoveError(f"illegal move {move_to_uci(move)!r} in {self.fen()}")
        self.make(move)

    def push_uci(self, text: str) -> int:
        """Play a move given in UCI notation; returns the encoded move."""
        move = self.parse_uci(text)
        self.make(move)
        return move

    def pop(self) -> int:
        """Take back the last move; raises ``IndexError`` if there is none."""
        if not self._undo:
            raise IndexError("no move to take back")
        return self.unmake()

    @property
    def move_stack(self) -> list[int]:
        """Moves played since the position was created (oldest first)."""
        return [record[0] for record in self._undo]

    # ------------------------------------------------------------------ rendering

    def fen(self) -> str:
        return build_fen(
            self.board, self.side, self.castling, self.ep_square, self.halfmove, self.fullmove
        )

    def to_text(self, *, unicode: bool = False, flip: bool = False) -> str:
        """Board diagram with coordinates. ``flip`` shows Black at the bottom."""
        ranks = range(8) if flip else range(7, -1, -1)
        files = range(7, -1, -1) if flip else range(8)
        lines = []
        for rank in ranks:
            cells = []
            for file in files:
                piece = self.board[rank * 8 + file]
                if piece == EMPTY:
                    cells.append("·" if unicode else ".")
                else:
                    cells.append(UNICODE_PIECES[piece] if unicode else PIECE_SYMBOLS[piece])
            lines.append(f"{rank + 1} " + " ".join(cells))
        lines.append("  " + " ".join("abcdefgh"[f] for f in files))
        return "\n".join(lines)

    def __str__(self) -> str:
        return self.to_text()

    def __repr__(self) -> str:
        return f"Position({self.fen()!r})"


__all__ = [
    "FenError",
    "IllegalMoveError",
    "InvalidPositionError",
    "Outcome",
    "Position",
    "Termination",
]
