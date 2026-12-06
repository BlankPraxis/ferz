"""Self-play match harness for measuring strength differences between engine variants.

Each opening is played twice with colours reversed. Games end by the rules (including claimable
draws), by adjudication (both sides report |score| >= 1000 for 4 consecutive plies, or the
position is a draw by insufficient material) or after a ply limit (draw).

Usage:
    python benchmarks/match.py default material-pst --movetime 100 --processes 14
    python benchmarks/match.py default no-null --nodes 3000

Results are reported as W/D/L from the first variant's point of view with an Elo estimate and
a 95 % confidence interval (normal approximation over game scores).
"""

from __future__ import annotations

import argparse
import dataclasses
import math
import multiprocessing
import time
from collections.abc import Callable

from _common import environment
from ferz.core.position import Position
from ferz.evaluation.evaluator import evaluate, evaluate_material_pst
from ferz.search.limits import SearchLimits, TimeBudget
from ferz.search.search import SearchConfig, Searcher
from ferz.search.transposition import TranspositionTable

# Balanced openings (UCI moves), 4-8 plies each.
OPENINGS: list[str] = [
    "e2e4 e7e5 g1f3 b8c6 f1b5 a7a6",  # Ruy Lopez
    "e2e4 e7e5 g1f3 b8c6 f1c4 f8c5",  # Italian
    "e2e4 c7c5 g1f3 d7d6 d2d4 c5d4",  # Sicilian
    "e2e4 c7c5 b1c3 b8c6 g2g3 g7g6",  # Closed Sicilian
    "e2e4 e7e6 d2d4 d7d5 b1c3 g8f6",  # French
    "e2e4 c7c6 d2d4 d7d5 e4e5 c8f5",  # Caro-Kann advance
    "e2e4 d7d6 d2d4 g8f6 b1c3 g7g6",  # Pirc
    "e2e4 d7d5 e4d5 d8d5 b1c3 d5a5",  # Scandinavian
    "d2d4 d7d5 c2c4 e7e6 b1c3 g8f6",  # QGD
    "d2d4 d7d5 c2c4 c7c6 g1f3 g8f6",  # Slav
    "d2d4 g8f6 c2c4 g7g6 b1c3 f8g7",  # King's Indian
    "d2d4 g8f6 c2c4 e7e6 b1c3 f8b4",  # Nimzo-Indian
    "d2d4 g8f6 c2c4 c7c5 d4d5 e7e6",  # Benoni
    "d2d4 f7f5 g2g3 g8f6 f1g2 e7e6",  # Dutch
    "c2c4 e7e5 b1c3 g8f6 g1f3 b8c6",  # English
    "g1f3 d7d5 g2g3 g8f6 f1g2 e7e6",  # Reti
    "e2e4 e7e5 f2f4 e5f4 g1f3 g7g5",  # King's Gambit
    "d2d4 d7d5 c1f4 g8f6 e2e3 c7c5",  # London
    "e2e4 e7e5 g1f3 g8f6 f3e5 d7d6",  # Petroff
    "c2c4 c7c5 g1f3 g8f6 b1c3 b8c6",  # Symmetrical English
]


@dataclasses.dataclass(frozen=True)
class Variant:
    config: SearchConfig = dataclasses.field(default_factory=SearchConfig)
    evaluator: Callable[[Position], int] = evaluate


VARIANTS: dict[str, Variant] = {
    "default": Variant(),
    "material-pst": Variant(evaluator=evaluate_material_pst),
    "no-null": Variant(SearchConfig(null_move=False)),
    "no-lmr": Variant(SearchConfig(late_move_reductions=False)),
    "no-futility": Variant(SearchConfig(futility=False, late_move_pruning=False)),
    "no-aspiration": Variant(SearchConfig(aspiration=False)),
}

ADJUDICATE_SCORE = 1000
MAX_PLIES = 240


def play_game(args: tuple[str, str, str, int | None, int | None]) -> float:
    """Play one game; returns the score for ``white_name`` (1, 0.5 or 0)."""
    white_name, black_name, opening, movetime, nodes = args
    searchers = {
        0: Searcher(
            TranspositionTable(16), VARIANTS[white_name].config, VARIANTS[white_name].evaluator
        ),
        1: Searcher(
            TranspositionTable(16), VARIANTS[black_name].config, VARIANTS[black_name].evaluator
        ),
    }
    pos = Position()
    for move in opening.split():
        pos.push_uci(move)
    limits = SearchLimits(movetime=movetime, nodes=nodes)
    budget = TimeBudget(movetime / 1000, movetime / 1000) if movetime else None
    decisive_streak = 0
    last_white_score = 0
    for _ in range(MAX_PLIES):
        outcome = pos.outcome(claim_draw=True)
        if outcome is not None:
            if outcome.winner is None:
                return 0.5
            return 1.0 if outcome.winner == 0 else 0.0
        result = searchers[pos.side].run(pos, limits, budget)
        assert result.best_move is not None
        white_score = result.score if pos.side == 0 else -result.score
        if abs(white_score) >= ADJUDICATE_SCORE and (white_score > 0) == (last_white_score > 0):
            decisive_streak += 1
        else:
            decisive_streak = 1 if abs(white_score) >= ADJUDICATE_SCORE else 0
        last_white_score = white_score
        if decisive_streak >= 4:
            return 1.0 if white_score > 0 else 0.0
        pos.push_uci(result.best_move)
    return 0.5


def elo(score: float) -> float:
    score = min(max(score, 1e-6), 1 - 1e-6)
    return -400 * math.log10(1 / score - 1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", choices=sorted(VARIANTS))
    parser.add_argument("second", choices=sorted(VARIANTS))
    parser.add_argument("--movetime", type=int, help="ms per move")
    parser.add_argument("--nodes", type=int, help="nodes per move")
    parser.add_argument("--rounds", type=int, default=1, help="passes over the opening list")
    parser.add_argument(
        "--processes", type=int, default=max(1, (multiprocessing.cpu_count() or 2) - 2)
    )
    args = parser.parse_args()
    if not args.movetime and not args.nodes:
        parser.error("give --movetime or --nodes")

    jobs = []
    for _ in range(args.rounds):
        for opening in OPENINGS:
            jobs.append((args.first, args.second, opening, args.movetime, args.nodes))
            jobs.append((args.second, args.first, opening, args.movetime, args.nodes))
    print(environment())
    limit = f"{args.movetime} ms/move" if args.movetime else f"{args.nodes} nodes/move"
    print(f"{args.first} vs {args.second}: {len(jobs)} games, {limit}, {args.processes} processes")
    start = time.perf_counter()
    with multiprocessing.Pool(args.processes) as pool:
        white_scores = pool.map(play_game, jobs)
    first_scores = [
        s if job[0] == args.first else 1 - s for job, s in zip(jobs, white_scores, strict=True)
    ]
    wins = sum(1 for s in first_scores if s == 1.0)
    draws = sum(1 for s in first_scores if s == 0.5)
    losses = len(first_scores) - wins - draws
    n = len(first_scores)
    mean = sum(first_scores) / n
    variance = sum((s - mean) ** 2 for s in first_scores) / max(n - 1, 1)
    margin = 1.96 * math.sqrt(variance / n)
    print(f"Result for {args.first}: +{wins} ={draws} -{losses}  score {mean:.3f}")
    print(
        f"Elo difference: {elo(mean):+.0f} "
        f"(95% CI {elo(mean - margin):+.0f} .. {elo(mean + margin):+.0f})"
    )
    print(f"Elapsed: {time.perf_counter() - start:.0f} s")


if __name__ == "__main__":
    main()
