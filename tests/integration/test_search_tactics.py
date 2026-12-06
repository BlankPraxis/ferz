"""Tactical and behavioural tests of the full search (all features enabled)."""

from __future__ import annotations

import threading
import time

import pytest

from ferz import Engine, Position, SearchInfo, SearchLimits
from ferz.core.move import move_to_uci
from tests.helpers import forces_mate


@pytest.fixture
def engine() -> Engine:
    return Engine(hash_mb=8)


MATES = [
    # (fen, mate in N moves)
    ("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1", 1),  # back rank
    ("r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4", 1),  # scholar's
    ("r2qkb1r/pp2nppp/3p4/2pNN1B1/2BnP3/3P4/PPP2PPP/R2bK2R w KQkq - 1 1", 2),  # Nf6+ gxf6 Bxf7#
    ("7k/8/5KQ1/8/8/8/8/8 w - - 0 1", 1),
    ("5R2/8/8/8/1K6/8/8/k7 w - - 0 1", 2),  # K+R v K
    ("8/8/7Q/8/8/6K1/8/5k2 w - - 0 1", 2),  # K+Q v K
]


@pytest.mark.parametrize(("fen", "mate_in"), MATES)
def test_finds_forced_mates(engine: Engine, fen: str, mate_in: int) -> None:
    pos = Position(fen)
    assert forces_mate(pos.copy(), mate_in), "fixture must be a forced mate"
    assert not forces_mate(pos.copy(), mate_in - 1), "fixture must not have a shorter mate"
    result = engine.search(pos, SearchLimits(depth=2 * mate_in + 1))
    assert result.mate == mate_in
    assert result.best_move is not None
    after = pos.copy()
    after.push_uci(result.best_move)
    if mate_in == 1:
        assert after.is_checkmate()
    else:
        # The chosen move must keep the forced mate (any mating move is acceptable).
        replies = after.gen_legal()
        assert replies
        for reply in replies:
            after.make(reply)
            assert forces_mate(after, mate_in - 1), move_to_uci(reply)
            after.unmake()


def test_reports_being_mated(engine: Engine) -> None:
    # Black's only move is Kb8, answered by Qh8#: the score must be "mated in 1".
    pos = Position("k7/8/1K6/8/8/8/8/7Q b - - 0 1")
    assert pos.legal_moves() == ["a8b8"]
    result = engine.search(pos, SearchLimits(depth=3))
    assert result.mate == -1
    assert result.principal_variation[:2] == ["a8b8", "h1h8"]


def test_avoids_back_rank_mate(engine: Engine) -> None:
    pos = Position("6k1/5ppp/8/8/8/8/5PPP/3R2K1 b - - 0 1")
    result = engine.search(pos, SearchLimits(depth=4))
    assert result.best_move is not None
    pos.push_uci(result.best_move)
    assert not forces_mate(pos, 1)


@pytest.mark.parametrize(
    ("fen", "expected"),
    [
        ("4k3/8/8/3q4/8/8/8/3QK3 w - - 0 1", {"d1d5"}),  # capture hanging queen
        ("r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1", {"b5c7"}),  # knight fork
        ("8/P7/8/8/8/8/k7/7K w - - 0 1", {"a7a8q"}),  # promote
        ("4k3/8/8/8/1b6/8/3P4/4K1N1 b - - 0 1", {"b4d2"}),  # win a pawn with check
    ],
)
def test_simple_tactics(engine: Engine, fen: str, expected: set[str]) -> None:
    result = engine.search(Position(fen), SearchLimits(depth=4))
    assert result.best_move in expected


def test_does_not_grab_poisoned_pawn(engine: Engine) -> None:
    # Qxd5?? loses the queen to the c6 pawn.
    result = engine.search(Position("4k3/8/2p5/3p4/8/8/8/3QK3 w - - 0 1"), SearchLimits(depth=4))
    assert result.best_move != "d1d5"


def test_mates_with_king_and_queen(engine: Engine) -> None:
    pos = Position("8/8/8/4k3/8/8/8/3QK3 w - - 0 1")
    for _ in range(40):
        if pos.is_game_over():
            break
        result = engine.search(pos, SearchLimits(depth=4))
        assert result.best_move is not None
        pos.push_uci(result.best_move)
    assert pos.is_checkmate()


def test_search_result_fields_and_pv(engine: Engine) -> None:
    pos = Position("r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4")
    fen = pos.fen()
    infos: list[SearchInfo] = []
    result = engine.search(pos, SearchLimits(depth=4), on_info=infos.append)
    assert pos.fen() == fen  # caller's position untouched
    assert result.depth == 4
    assert [i.depth for i in infos] == [1, 2, 3, 4]
    assert result.best_move == result.principal_variation[0]
    assert result.nodes > 0 and result.nps >= 0 and result.time > 0
    check = pos.copy()
    for move in result.principal_variation:
        check.push_uci(move)  # raises if any PV move is illegal


def test_no_legal_moves(engine: Engine) -> None:
    mated = engine.search(Position("7k/6Q1/6K1/8/8/8/8/8 b - - 0 1"))
    assert mated.best_move is None and mated.mate == 0
    stalemate = engine.search(Position("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"))
    assert stalemate.best_move is None and stalemate.score == 0


def test_node_limit(engine: Engine) -> None:
    result = engine.search(Position(), SearchLimits(nodes=3000))
    assert result.best_move is not None
    assert result.nodes <= 3000 + 1


def test_movetime_is_respected(engine: Engine) -> None:
    start = time.perf_counter()
    result = engine.search(Position(), SearchLimits(movetime=300))
    elapsed = time.perf_counter() - start
    assert result.best_move is not None
    assert elapsed < 0.6


def test_clock_limits_produce_a_move_quickly(engine: Engine) -> None:
    start = time.perf_counter()
    result = engine.search(Position(), SearchLimits(wtime=2000, btime=2000))
    assert result.best_move is not None
    assert time.perf_counter() - start < 0.9  # at most 40 % of the remaining time


def test_stop_event_aborts_infinite_search(engine: Engine) -> None:
    stop = threading.Event()
    timer = threading.Timer(0.3, stop.set)
    timer.start()
    start = time.perf_counter()
    result = engine.search(Position(), SearchLimits(infinite=True), stop_event=stop)
    assert time.perf_counter() - start < 1.0
    assert result.stopped
    assert result.best_move in Position().legal_moves()


def test_immediate_stop_still_returns_legal_move(engine: Engine) -> None:
    stop = threading.Event()
    stop.set()
    result = engine.search(Position(), SearchLimits(infinite=True), stop_event=stop)
    assert result.best_move in Position().legal_moves()


def test_mate_limit_stops_early(engine: Engine) -> None:
    result = engine.search(Position("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"), SearchLimits(mate=1))
    assert result.mate == 1


def test_hash_and_new_game(engine: Engine) -> None:
    engine.set_hash_size(2)
    assert engine.hash_mb == 2
    engine.search(Position(), SearchLimits(depth=3))
    engine.new_game()
    engine.clear_hash()
    assert engine.search(Position(), SearchLimits(depth=2)).best_move is not None
    with pytest.raises(ValueError):
        Engine(move_overhead_ms=-1)


def test_self_play_game_runs_to_a_legal_conclusion() -> None:
    """Engine vs itself from the start: every move legal, game state always consistent."""
    engine = Engine(hash_mb=4)
    pos = Position()
    for _ in range(300):
        if pos.outcome(claim_draw=True) is not None:
            break
        result = engine.search(pos, SearchLimits(nodes=150))
        assert result.best_move is not None and result.best_move in pos.legal_moves()
        pos.push_uci(result.best_move)
    pos.check_consistency()
    assert len(pos.move_stack) > 10
