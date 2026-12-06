"""Transposition table, SEE, time allocation, evaluation and the alpha-beta core."""

from __future__ import annotations

import random

import pytest

from ferz.core.position import Position
from ferz.evaluation.evaluator import evaluate
from ferz.evaluation.psqt import MATERIAL_MG
from ferz.search.limits import SearchLimits, TimeBudget, allocate_time
from ferz.search.ordering import see_ge, see_value
from ferz.search.search import (
    BASELINE_CONFIG,
    MATE,
    MATE_BOUND,
    Searcher,
    mate_in_moves,
)
from ferz.search.transposition import (
    BOUND_EXACT,
    BOUND_LOWER,
    BOUND_UPPER,
    TranspositionTable,
    score_from_tt,
    score_to_tt,
    tt_bound,
    tt_depth,
    tt_move,
    tt_score,
)
from tests.helpers import minimax

# ------------------------------------------------------------------ transposition table


class TestTranspositionTable:
    def test_store_and_probe_round_trip(self) -> None:
        tt = TranspositionTable(1)
        key = 0xDEADBEEFCAFEBABE
        tt.store(key, 7, BOUND_LOWER, -1234, 0x1ABCD)
        data = tt.probe(key)
        assert data is not None
        assert (tt_move(data), tt_bound(data), tt_depth(data), tt_score(data)) == (
            0x1ABCD,
            BOUND_LOWER,
            7,
            -1234,
        )
        assert tt.probe(key ^ (1 << 63)) is None  # same slot, different key

    def test_size_is_bounded_power_of_two(self) -> None:
        tt = TranspositionTable(1)
        assert tt.size & (tt.size - 1) == 0
        assert tt.size * 96 <= 1024 * 1024
        for i in range(tt.size * 3):
            tt.store(random.Random(i).getrandbits(64), 1, BOUND_EXACT, 0, 1)
        assert len(tt._keys) == tt.size
        with pytest.raises(ValueError):
            TranspositionTable(0)

    def test_replacement_prefers_depth_within_a_search(self) -> None:
        tt = TranspositionTable(1)
        a = 5
        b = a + tt.size  # same index, different key
        tt.store(a, 10, BOUND_LOWER, 50, 11)
        tt.store(b, 2, BOUND_LOWER, 60, 12)  # shallower: rejected
        assert tt.probe(a) is not None and tt.probe(b) is None
        tt.store(b, 2, BOUND_EXACT, 60, 12)  # exact bound: accepted
        assert tt.probe(b) is not None
        tt.new_search()
        tt.store(a, 1, BOUND_UPPER, 0, 13)  # old generation: replaced
        assert tt.probe(a) is not None

    def test_same_key_keeps_move_when_new_store_has_none(self) -> None:
        tt = TranspositionTable(1)
        tt.store(99, 3, BOUND_LOWER, 10, 777)
        tt.store(99, 4, BOUND_UPPER, 5, 0)
        data = tt.probe(99)
        assert data is not None and tt_move(data) == 777 and tt_depth(data) == 4

    def test_mate_scores_are_ply_adjusted(self) -> None:
        score = MATE - 7  # mate in 7 plies from the root, found at ply 3
        stored = score_to_tt(score, 3, MATE_BOUND)
        assert stored == MATE - 4  # mate in 4 plies from this node
        assert score_from_tt(stored, 5, MATE_BOUND) == MATE - 9  # same node reached at ply 5
        assert score_from_tt(score_to_tt(-score, 3, MATE_BOUND), 3, MATE_BOUND) == -score
        assert score_to_tt(150, 9, MATE_BOUND) == 150

    def test_clear_and_hashfull(self) -> None:
        tt = TranspositionTable(1)
        for i in range(2000):
            tt.store(i, 1, BOUND_EXACT, 0, 1)
        assert tt.hashfull() > 900
        tt.clear()
        assert tt.hashfull() == 0


# ------------------------------------------------------------------ SEE


@pytest.mark.parametrize(
    ("fen", "uci", "expected"),
    [
        ("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1", "e4d5", 100),  # free pawn
        ("4k3/8/2p5/3p4/4P3/8/8/4K3 w - - 0 1", "e4d5", 0),  # pawn trade
        ("4k3/8/2p5/3n4/4P3/8/8/4K3 w - - 0 1", "e4d5", 220),  # PxN, pxP
        ("4k3/8/2p5/3p4/8/8/8/3QK3 w - - 0 1", "d1d5", -800),  # QxP defended by pawn
        ("3rk3/3r4/8/3p4/8/8/3R4/3RK3 w - - 0 1", "d2d5", -400),  # x-ray: black recaptures last
        ("3rk3/8/8/3p4/8/8/3R4/3RK3 w - - 0 1", "d2d5", 100),  # x-ray: white recaptures last
        ("4k3/8/8/3p4/8/8/8/3RK3 w - - 0 1", "e1d2", 0),  # quiet move
    ],
)
def test_see_values(fen: str, uci: str, expected: int) -> None:
    pos = Position(fen)
    move = pos.parse_uci(uci)
    assert see_value(pos, move) == expected
    assert see_ge(pos, move, expected)
    assert not see_ge(pos, move, expected + 1)


def test_see_king_cannot_recapture_defended_piece() -> None:
    # Rxe7: the black king can only recapture if the rook is not defended.
    pos = Position("8/4p3/3k4/8/8/8/4R3/4R1K1 w - - 0 1")
    assert see_value(pos, pos.parse_uci("e2e7")) == 100


# ------------------------------------------------------------------ time allocation


class TestTimeAllocation:
    def test_movetime(self) -> None:
        budget = allocate_time(SearchLimits(movetime=1000), 0, move_overhead_ms=50)
        assert budget == TimeBudget(0.95, 0.95)

    def test_infinite_and_depth_only(self) -> None:
        assert allocate_time(SearchLimits(infinite=True), 0) == TimeBudget(None, None)
        assert allocate_time(SearchLimits(depth=3), 1) == TimeBudget(None, None)

    def test_clock_uses_own_side(self) -> None:
        limits = SearchLimits(wtime=60_000, btime=1_000, winc=1000, binc=0)
        white = allocate_time(limits, 0, move_overhead_ms=0)
        black = allocate_time(limits, 1, move_overhead_ms=0)
        assert white.soft is not None and black.soft is not None
        assert white.hard is not None and black.hard is not None
        assert white.soft > black.soft
        assert white.soft < white.hard <= 60 * 0.4
        assert black.hard <= 1.0 * 0.4

    def test_movestogo_one_uses_most_time(self) -> None:
        budget = allocate_time(SearchLimits(wtime=10_000, movestogo=1), 0, move_overhead_ms=0)
        assert budget.hard == pytest.approx(8.0)

    def test_combined_movetime_and_clock_takes_the_minimum(self) -> None:
        budget = allocate_time(SearchLimits(movetime=50_000, wtime=10_000), 0, move_overhead_ms=0)
        assert budget.hard is not None and budget.hard <= 4.0

    def test_negative_clock_is_tolerated(self) -> None:
        budget = allocate_time(SearchLimits(wtime=-50), 0)
        assert budget.hard is not None and budget.hard > 0

    @pytest.mark.parametrize("kwargs", [{"depth": 0}, {"nodes": -1}, {"movetime": 0}, {"winc": -1}])
    def test_invalid_limits(self, kwargs: dict[str, int]) -> None:
        with pytest.raises(ValueError):
            SearchLimits(**kwargs)  # type: ignore[arg-type]


# ------------------------------------------------------------------ evaluation


MIRROR_PAIRS = [
    "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4",
    "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
    "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
    "4k3/8/8/8/8/8/R7/4K3 w - - 0 1",
]


def _mirror(fen: str) -> str:
    """Swap colours and flip the board vertically."""
    placement, side, castling, ep, half, full = fen.split()
    rows = placement.split("/")[::-1]
    placement = "/".join(row.swapcase() for row in rows)
    side = "b" if side == "w" else "w"
    castling = castling.swapcase() if castling != "-" else "-"
    castling = "".join(sorted(castling, key="KQkq".index)) if castling != "-" else "-"
    if ep != "-":
        ep = ep[0] + ("6" if ep[1] == "3" else "3")
    return f"{placement} {side} {castling} {ep} {half} {full}"


@pytest.mark.parametrize("fen", MIRROR_PAIRS)
def test_evaluation_is_colour_symmetric(fen: str) -> None:
    assert evaluate(Position(fen)) == evaluate(Position(_mirror(fen)))


def test_evaluation_orientation_and_material() -> None:
    start = Position()
    assert abs(evaluate(start)) <= 20
    white_up_queen = Position("rnb1kbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1")
    black_to_move = Position("rnb1kbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR b KQkq - 0 1")
    assert evaluate(white_up_queen) > MATERIAL_MG[5] - 200
    assert evaluate(black_to_move) < -(MATERIAL_MG[5] - 200)


def test_evaluation_prefers_sensible_features() -> None:
    passed = Position("4k3/8/8/3P4/8/8/8/4K3 w - - 0 1")
    blocked = Position("4k3/3p4/8/3P4/8/8/8/4K3 w - - 0 1")
    assert evaluate(passed) > evaluate(blocked)
    # A lone minor piece cannot win: scaled close to zero.
    assert abs(evaluate(Position("4k3/8/8/8/8/8/8/2B1K3 w - - 0 1"))) < 80
    # K+R v K is clearly winning and the lone king is better in the corner for the attacker.
    corner = evaluate(Position("k7/8/8/8/8/8/8/1R2K3 w - - 0 1"))
    center = evaluate(Position("8/8/8/3k4/8/8/8/1R2K3 w - - 0 1"))
    assert corner > center > 400


# ------------------------------------------------------------------ alpha-beta core


CORE_POSITIONS = [
    "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4",
    "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
    "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
    "6k1/5ppp/8/8/8/8/5PPP/3R2K1 b - - 0 1",
]


@pytest.mark.parametrize("fen", CORE_POSITIONS)
@pytest.mark.parametrize("depth", [1, 2, 3])
def test_baseline_alpha_beta_equals_minimax(fen: str, depth: int) -> None:
    if depth == 3 and fen.startswith("r3k2r"):
        pytest.skip("too slow for the exhaustive oracle")
    pos = Position(fen)
    searcher = Searcher(config=BASELINE_CONFIG)
    result = searcher.run(pos, SearchLimits(depth=depth))
    assert result.score == minimax(pos.copy(), depth, evaluate)
    assert pos.fen() == fen


def test_mate_in_moves_conversion() -> None:
    assert mate_in_moves(MATE - 1) == 1
    assert mate_in_moves(MATE - 3) == 2
    assert mate_in_moves(-(MATE - 2)) == -1
    assert mate_in_moves(-(MATE - 4)) == -2
    assert mate_in_moves(-MATE) == 0
    assert mate_in_moves(250) is None


# ------------------------------------------------------------------ move ordering


def test_move_ordering_priorities() -> None:
    # Nxb5 wins an undefended rook; Nxd5 and Qxd5 lose material to exd5.
    pos = Position("4k3/8/4p3/1r1p4/8/2N5/8/3QK1B1 w - - 0 1")
    searcher = Searcher()
    searcher.pos = pos
    tt_move = pos.parse_uci("e1f2")
    killer = pos.parse_uci("g1h2")
    searcher.killers[0] = [killer, 0]
    ordered = searcher._order(pos.gen_legal(), 0, tt_move)
    assert sorted(ordered) == sorted(pos.gen_legal())
    assert ordered[0] == tt_move
    assert ordered[1] == pos.parse_uci("c3b5")  # winning capture
    assert ordered[2] == killer  # killer before other quiet moves
    # Losing captures last, the cheaper attacker first (MVV-LVA within the bad captures).
    assert ordered[-2:] == [pos.parse_uci("c3d5"), pos.parse_uci("d1d5")]


def test_history_heuristic_orders_quiet_moves() -> None:
    pos = Position()
    searcher = Searcher()
    searcher.pos = pos
    good = pos.parse_uci("b1c3")
    searcher._update_quiet_stats(good, 0, 6, [pos.parse_uci("a2a3")])
    ordered = searcher._order(pos.gen_legal(), 1, 0)  # ply 1: no killer for this ply
    assert ordered[0] == good
    assert ordered[-1] == pos.parse_uci("a2a3")  # penalised by the cutoff


def test_engine_config_can_be_changed_between_searches() -> None:
    from ferz import Engine, Position, SearchConfig, SearchLimits
    from ferz.search.search import BASELINE_CONFIG

    position = Position("r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4")
    limits = SearchLimits(depth=3)
    reference = Engine(hash_mb=1, config=BASELINE_CONFIG).search(position, limits)
    engine = Engine(hash_mb=1)
    assert engine.config == SearchConfig()
    default = engine.search(position, limits)
    engine.set_config(BASELINE_CONFIG)
    engine.new_game()
    assert engine.config == BASELINE_CONFIG
    switched = engine.search(position, limits)
    # Same node count as an engine built with that configuration: the switch is complete.
    assert switched.nodes == reference.nodes != default.nodes
    assert switched.best_move == reference.best_move
