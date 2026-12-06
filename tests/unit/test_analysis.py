"""Move-quality analysis: score perspective, mate handling, thresholds, and real searches."""

from __future__ import annotations

import threading

import pytest

from ferz import BLACK, WHITE, Engine, Position, SearchLimits
from ferz.analysis import (
    DEFAULT_THRESHOLDS,
    Classification,
    Score,
    Thresholds,
    analyse_move,
    classify,
)

C = Classification


def mirror_fen(fen: str) -> str:
    """Colour-flipped position: ranks reversed, piece colours and side to move swapped."""
    board, side, castling, ep, half, full = fen.split()
    rows = [row.swapcase() for row in reversed(board.split("/"))]
    castling = "-" if castling == "-" else "".join(sorted(castling.swapcase()))
    ep = "-" if ep == "-" else ep[0] + ("6" if ep[1] == "3" else "3")
    return " ".join(["/".join(rows), "b" if side == "w" else "w", castling, ep, half, full])


def mirror_uci(move: str) -> str:
    flip = {str(r): str(9 - r) for r in range(1, 9)}
    return move[0] + flip[move[1]] + move[2] + flip[move[3]] + move[4:]


def analyse(fen: str, move: str, depth: int = 4):  # type: ignore[no-untyped-def]
    return analyse_move(Engine(hash_mb=4), Position(fen), move, depth)


# ------------------------------------------------------------------------------- Score


def test_score_from_results_of_both_kinds() -> None:
    engine = Engine(hash_mb=4)
    mate = engine.search(Position("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"), SearchLimits(depth=3))
    assert Score.from_result(mate) == Score(0, 1)
    mated = engine.search(Position("3R2k1/5ppp/8/8/8/8/5PPP/6K1 b - - 0 1"), SearchLimits(depth=3))
    assert mated.best_move is None or Score.from_result(mated).mate is not None
    ordinary = engine.search(Position(), SearchLimits(depth=2))
    assert Score.from_result(ordinary) == Score(ordinary.score, None)


def test_before_move_negates_and_shifts_mate_distance() -> None:
    assert Score(35).before_move() == Score(-35)
    # Side to move is mated in 2 after our move: we (the mover) mate in 3 counting our move.
    assert Score(0, -2).before_move() == Score(0, 3)
    # Side to move mates in 2 after our move: we are mated in 2.
    assert Score(0, 2).before_move() == Score(0, -2)


@pytest.mark.parametrize("score", [Score(-120), Score(0, 3), Score(0, -1), Score(0, -4), Score(7)])
def test_after_move_inverts_before_move(score: Score) -> None:
    assert score.after_move() is not None
    assert score.after_move().before_move() == score  # type: ignore[union-attr]


def test_after_a_mating_move_there_is_no_position_score() -> None:
    assert Score(0, 1).after_move() is None


def test_ordering_prefers_faster_mates_and_later_defeats() -> None:
    ordered = [
        Score(0, -1),
        Score(0, -5),
        Score(-900),
        Score(0),
        Score(900),
        Score(0, 6),
        Score(0, 1),
    ]
    assert sorted(ordered, key=Score.key) == ordered


def test_white_relative_conversion_and_formatting() -> None:
    assert Score(35).for_white(WHITE).format() == "+0.35"
    assert Score(35).for_white(BLACK).format() == "-0.35"
    assert Score(-120).format() == "-1.20" and Score(0).format() == "0.00"
    assert Score(0, 3).for_white(WHITE).format() == "M3"
    assert Score(0, 3).for_white(BLACK).format() == "-M3"
    assert Score(0, -2).format() == "-M2"
    with pytest.raises(ValueError):
        Score(0, 0)


# --------------------------------------------------------------------------- thresholds


@pytest.mark.parametrize(
    ("cpl", "expected"),
    [
        (0, C.EXCELLENT), (20, C.EXCELLENT), (21, C.GOOD), (60, C.GOOD), (61, C.INACCURACY),
        (120, C.INACCURACY), (121, C.MISTAKE), (250, C.MISTAKE), (251, C.BLUNDER),
        (5000, C.BLUNDER),
    ],
)  # fmt: skip
def test_cpl_boundaries(cpl: int, expected: Classification) -> None:
    assert DEFAULT_THRESHOLDS.for_cpl(cpl) is expected
    assert classify(Score(cpl), Score(0))[:2] == (expected, min(cpl, 1000))  # clamped


def test_thresholds_are_validated_and_configurable() -> None:
    with pytest.raises(ValueError):
        Thresholds(excellent=30, good=30)
    with pytest.raises(ValueError):
        Thresholds(clamp=200)
    strict = Thresholds(excellent=5, good=10, inaccuracy=20, mistake=40)
    assert classify(Score(50), Score(0), strict)[0] is C.BLUNDER


def test_clamping_keeps_decided_positions_from_looking_like_blunders() -> None:
    assert classify(Score(1500), Score(900)) == (
        C.INACCURACY,
        100,
        "100 centipawns worse than the best move",
    )
    assert classify(Score(-1400), Score(-2000))[:2] == (C.EXCELLENT, 0)


# ----------------------------------------------------------------------------- mates


@pytest.mark.parametrize(
    ("best", "played", "expected"),
    [
        # The mover had a forced mate.
        (Score(0, 2), Score(0, 2), C.BEST),  # equally fast mate
        (Score(0, 2), Score(0, 4), C.EXCELLENT),  # still mates, a little slower
        (Score(0, 2), Score(0, 6), C.GOOD),
        (Score(0, 2), Score(800), C.INACCURACY),  # missed the mate, still winning
        (Score(0, 2), Score(300), C.MISTAKE),
        (Score(0, 2), Score(50), C.BLUNDER),
        (Score(0, 2), Score(0, -3), C.BLUNDER),  # had a mate, allowed one instead
        # The mover was being mated whatever they played.
        (Score(0, -3), Score(0, -3), C.BEST),  # delays as long as possible
        (Score(0, -3), Score(0, -1), C.INACCURACY),  # hastens the mate
        (Score(0, -3), Score(-700), C.BEST),  # shallower search no longer sees the mate
        # Allowing the opponent a forced mate.
        (Score(40), Score(0, -2), C.BLUNDER),
        (Score(-1500), Score(0, -2), C.MISTAKE),  # already lost
        # The played-move search found a mate the root search missed.
        (Score(200), Score(0, 3), C.BEST),
    ],
)
def test_mate_rules(best: Score, played: Score, expected: Classification) -> None:
    classification, cpl, _reason = classify(best, played)
    assert classification is expected
    assert cpl is None  # no subtraction with mate scores


# ------------------------------------------------------------------- real searches

BACK_RANK = "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"  # Rd8# for White
BACK_RANK_GUARD = "r5k1/5ppp/8/8/8/8/5PPP/2R3K1 w - - 0 1"  # Rc1 guards the back rank


@pytest.mark.parametrize("colour", [WHITE, BLACK])
def test_finding_and_missing_mate_in_one(colour: int) -> None:
    fen, mate, quiet = BACK_RANK, "d1d8", "h2h3"
    if colour == BLACK:
        fen, mate, quiet = mirror_fen(fen), mirror_uci(mate), mirror_uci(quiet)
    found = analyse(fen, mate)
    assert found is not None and found.mover == colour
    assert found.classification is C.BEST and found.is_engine_choice
    assert found.best == Score(0, 1) and found.move_san == ("Rd8#" if colour == WHITE else "Rd1#")
    assert found.best_for_white().format() == ("M1" if colour == WHITE else "-M1")
    missed = analyse(fen, quiet)
    assert missed is not None
    assert missed.reason.startswith("missed a forced mate") and missed.cpl is None
    assert missed.classification in (C.INACCURACY, C.MISTAKE)
    assert missed.played.mate is None and missed.played.cp > 300  # still a rook up


@pytest.mark.parametrize("colour", [WHITE, BLACK])
def test_allowing_a_back_rank_mate_is_a_blunder(colour: int) -> None:
    fen, move = BACK_RANK_GUARD, "c1c2"
    if colour == BLACK:
        fen, move = mirror_fen(fen), mirror_uci(move)
    a = analyse(fen, move)
    assert a is not None and a.classification is C.BLUNDER
    assert a.played == Score(0, -2) and a.reason == "allows a forced mate"


def test_both_colours_are_classified_identically_on_mirrored_positions() -> None:
    fen = "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"
    position = Position(fen)
    for move in position.legal_moves():
        white = analyse(fen, move, depth=3)
        black = analyse(mirror_fen(fen), mirror_uci(move), depth=3)
        assert white is not None and black is not None
        assert (white.classification, white.cpl, white.best, white.played) == (
            black.classification,
            black.cpl,
            black.best,
            black.played,
        ), move
        assert white.played_for_white() == black.played_for_white().negated()


def test_the_engine_move_is_best_and_reuses_a_supplied_root_search() -> None:
    position = Position()
    engine = Engine(hash_mb=4)
    root = engine.search(position, SearchLimits(depth=3))
    assert root.best_move is not None
    a = analyse_move(engine, position, root.best_move, 3, root=root)
    assert a is not None and a.classification is C.BEST and a.cpl == 0
    assert a.root == Score(root.score) and a.best == a.played == a.root


def test_checkmating_and_stalemating_moves_need_no_child_search() -> None:
    # White to move with a forced mate; Qc7 stalemates instead.
    fen = "k7/8/1K6/8/8/8/8/2Q5 w - - 0 1"
    position = Position(fen)
    stalemate = "c1c7"
    probe = position.copy()
    probe.push_uci(stalemate)
    assert probe.is_stalemate()
    a = analyse(fen, stalemate)
    assert a is not None and a.played == Score(0)
    assert (
        a.classification is C.BLUNDER and a.reason == "missed a forced mate and threw the win away"
    )


def test_played_move_scoring_above_the_engine_move_is_verified() -> None:
    """Whatever the searches say, a non-engine move is only Best after the re-check."""
    fen = "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"
    for move in Position(fen).legal_moves():
        a = analyse(fen, move, depth=3)
        assert a is not None
        if a.classification is C.BEST and not a.is_engine_choice:
            assert a.reason == "as good as the engine's move (verified)"
            assert a.played.key() >= a.best.key()
        if a.cpl is not None:
            assert a.cpl == max(
                0, max(-1000, min(1000, a.best.cp)) - max(-1000, min(1000, a.played.cp))
            )


def test_stopping_returns_none_and_bad_input_is_rejected() -> None:
    stop = threading.Event()
    stop.set()
    assert analyse_move(Engine(hash_mb=4), Position(), "e2e4", 4, stop_event=stop) is None
    with pytest.raises(ValueError):
        analyse_move(Engine(hash_mb=4), Position(), "e2e5", 4)
    with pytest.raises(ValueError):
        analyse_move(Engine(hash_mb=4), Position(), "e2e4", 1)


def test_analysis_does_not_modify_the_position() -> None:
    position = Position(BACK_RANK)
    before = position.fen()
    analyse_move(Engine(hash_mb=4), position, "h2h3", 3)
    assert position.fen() == before
