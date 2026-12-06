"""GameSession: the pure-Python game record behind the desktop application."""

from __future__ import annotations

import pytest

from ferz import BLACK, WHITE, IllegalMoveError, Position
from ferz.analysis import Score
from ferz.gui.session import EndReason, GameSession


def test_new_session_defaults() -> None:
    session = GameSession()
    assert session.position.fen() == Position().fen()
    assert session.human_color == WHITE and session.engine_color == BLACK
    assert session.is_active and session.is_human_turn and not session.is_engine_turn
    assert session.ply == 0 and session.plies_to_undo() == 0


def test_game_ids_are_unique() -> None:
    assert GameSession().game_id != GameSession().game_id


def test_play_records_san_and_metadata() -> None:
    session = GameSession()
    first = session.play("e2e4")
    second = session.play("e7e5")
    third = session.play("g1f3")
    assert [r.san for r in session.records] == ["e4", "e5", "Nf3"]
    assert (first.ply, first.color, first.move_number) == (1, WHITE, 1)
    assert (second.ply, second.color, second.move_number) == (2, BLACK, 1)
    assert (third.ply, third.move_number) == (3, 2)
    assert session.last_move_squares(3) == (third.from_square, third.to_square)
    assert session.last_move_squares(0) is None


def test_illegal_moves_leave_the_session_unchanged() -> None:
    session = GameSession()
    with pytest.raises(IllegalMoveError):
        session.play("e2e5")
    assert session.ply == 0 and session.position.fen() == Position().fen()


def test_position_at_replays_history_without_touching_the_live_position() -> None:
    session = GameSession()
    for move in ["g1f3", "g8f6", "f3g1", "f6g8", "g1f3", "g8f6", "f3g1"]:
        session.play(move)
    live_fen = session.position.fen()
    at_four = session.position_at(4)
    assert at_four.fen() == Position().fen().replace(" 0 1", " 4 3")
    assert at_four.repetition_count() == 2  # history preserved, not just the FEN
    at_four.push_uci("e2e4")  # independent copy
    assert session.position.fen() == live_fen
    assert session.position_at(0).fen() == Position().fen()
    assert session.position_at(session.ply).fen() == live_fen
    with pytest.raises(IndexError):
        session.position_at(8)


def test_checkmate_ends_the_game_and_blocks_further_moves() -> None:
    session = GameSession()
    for move in ["f2f3", "e7e5", "g2g4", "d8h4"]:
        session.play(move)
    assert session.result is not None
    assert session.result.reason is EndReason.CHECKMATE and session.result.winner == BLACK
    assert session.result.score == "0-1" and session.result.headline == "Black wins"
    assert not session.is_active and not session.is_human_turn
    with pytest.raises(IllegalMoveError):
        session.play("a2a3")


def test_undo_returns_to_the_humans_last_decision() -> None:
    session = GameSession(human_color=WHITE)
    session.play("e2e4")  # human
    assert session.plies_to_undo() == 1  # engine still thinking: take back the human move
    session.play("e7e5")  # engine
    assert session.plies_to_undo() == 2
    session.undo(2)
    assert session.ply == 0 and session.is_human_turn


def test_undo_as_black_keeps_the_engines_first_move() -> None:
    session = GameSession(human_color=BLACK)
    session.play("d2d4")  # engine
    assert session.plies_to_undo() == 0  # nothing of the human's to take back
    session.play("d7d5")
    session.play("c2c4")
    assert session.plies_to_undo() == 2
    session.undo(2)
    assert [r.uci for r in session.records] == ["d2d4"] and session.is_human_turn


def test_undo_reopens_a_finished_game() -> None:
    session = GameSession(human_color=BLACK)
    for move in ["f2f3", "e7e5", "g2g4", "d8h4"]:
        session.play(move)
    assert not session.is_active
    session.undo(session.plies_to_undo())
    assert session.is_active and session.result is None and session.is_human_turn
    with pytest.raises(ValueError):
        session.undo(99)


def test_resignation_and_timeouts() -> None:
    session = GameSession()
    session.resign(WHITE)
    assert session.result is not None
    assert (session.result.winner, session.result.reason) == (BLACK, EndReason.RESIGNATION)
    session.resign(BLACK)  # ignored: already over
    assert session.result.winner == BLACK

    timed = GameSession()
    timed.flag(BLACK)
    assert timed.result is not None and timed.result.winner == WHITE
    assert timed.result.reason is EndReason.TIMEOUT

    # White flags, but Black has only a king: Black cannot win, so it is a draw.
    bare = GameSession("4k3/8/8/8/8/8/4P3/4K3 w - - 0 1")
    bare.flag(WHITE)
    assert bare.result is not None and bare.result.winner is None
    assert bare.result.reason is EndReason.TIMEOUT_VS_INSUFFICIENT


def test_claimable_draws_are_not_automatic() -> None:
    session = GameSession()
    shuffle = ["g1f3", "g8f6", "f3g1", "f6g8"] * 2
    for move in shuffle:
        session.play(move)
    assert session.is_active  # threefold is claimable, not automatic
    assert session.can_claim_draw()
    assert session.claim_draw()
    assert session.result is not None
    assert session.result.reason is EndReason.THREEFOLD_REPETITION
    assert session.result.score == "½-½"
    assert not session.claim_draw()


def test_claim_refused_without_grounds() -> None:
    session = GameSession()
    assert not session.can_claim_draw() and not session.claim_draw() and session.is_active


def test_terminal_start_position() -> None:
    stalemate = GameSession("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    assert stalemate.result is not None and stalemate.result.reason is EndReason.STALEMATE
    dead = GameSession("4k3/8/8/8/8/8/8/4K3 w - - 0 1")
    assert dead.result is not None and dead.result.reason is EndReason.INSUFFICIENT_MATERIAL


def test_fifty_move_claim_and_seventy_five_move_rule() -> None:
    fifty = GameSession("4k3/8/8/8/8/8/R7/4K3 w - - 99 80")
    fifty.play("a2a3")
    assert fifty.is_active and fifty.claim_draw()
    assert fifty.result is not None and fifty.result.reason is EndReason.FIFTY_MOVES
    automatic = GameSession("4k3/8/8/8/8/8/R7/4K3 w - - 149 120")
    automatic.play("a2a3")
    assert automatic.result is not None
    assert automatic.result.reason is EndReason.SEVENTYFIVE_MOVES


def test_owns_detects_taken_back_and_replaced_moves() -> None:
    session = GameSession()
    first = session.play("e2e4")
    reply = session.play("e7e5")
    assert session.owns(first) and session.owns(reply)
    session.undo(1)
    assert session.owns(first) and not session.owns(reply)
    replacement = session.play("e7e5")  # same move, new record: old results must not apply
    assert session.owns(replacement) and not session.owns(reply)
    other = GameSession()
    assert not other.owns(first)


def test_evaluations_keep_the_deepest_and_are_truncated_by_undo() -> None:
    session = GameSession()
    session.play("e2e4")
    session.play("e7e5")
    assert session.record_evaluation(1, Score(30), 4)
    assert not session.record_evaluation(1, Score(90), 3)  # shallower: ignored
    assert session.record_evaluation(1, Score(25), 6)
    assert session.evaluations[1].score == Score(25)
    assert session.record_evaluation(2, Score(0, 3), 5)
    assert not session.record_evaluation(3, Score(0), 9)  # no such position yet
    session.undo(1)
    assert 2 not in session.evaluations and session.evaluations[1].depth == 6
