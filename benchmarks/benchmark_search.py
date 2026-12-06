"""Search benchmarks.

* ``ablation``: cumulative feature ablation at a fixed depth (nodes and time per configuration).
* ``fixed-time``: depth reached and nodes/s with the full engine under a fixed time per position.

Usage:
    python benchmarks/benchmark_search.py ablation --depth 4
    python benchmarks/benchmark_search.py fixed-time --movetime 2000
"""

from __future__ import annotations

import argparse
import dataclasses
import time

from _common import BENCH_POSITIONS, environment
from ferz.core.position import Position
from ferz.search.limits import SearchLimits, TimeBudget
from ferz.search.search import BASELINE_CONFIG, SearchConfig, Searcher
from ferz.search.transposition import TranspositionTable

# Each step enables more features on top of the previous one.
ABLATION_STEPS: list[tuple[str, dict[str, bool]]] = [
    ("alpha-beta + MVV-LVA", {}),
    ("+ quiescence", {"quiescence": True}),
    ("+ killers/history", {"killers": True, "history": True}),
    ("+ transposition table", {"transposition_table": True}),
    ("+ PVS + aspiration", {"pvs": True, "aspiration": True}),
    ("+ check extension", {"check_extension": True}),
    ("+ null move", {"null_move": True}),
    ("+ LMR", {"late_move_reductions": True}),
    ("+ futility/RFP + LMP", {"futility": True, "late_move_pruning": True}),
    ("+ SEE pruning in qsearch", {"see_pruning": True}),
]


def ablation(depth: int) -> None:
    print(f"Cumulative ablation, fixed depth {depth}, {len(BENCH_POSITIONS)} positions")
    print(f"{'configuration':<28}{'nodes':>12}{'time (s)':>10}{'nps':>9}  best moves")
    config = BASELINE_CONFIG
    for label, changes in ABLATION_STEPS:
        config = dataclasses.replace(config, **changes)
        total_nodes = 0
        total_time = 0.0
        moves = []
        for _, fen in BENCH_POSITIONS:
            searcher = Searcher(TranspositionTable(16), config)
            result = searcher.run(Position(fen), SearchLimits(depth=depth))
            total_nodes += result.nodes
            total_time += result.time
            moves.append(result.best_move or "-")
        nps = total_nodes / total_time if total_time else 0
        print(f"{label:<28}{total_nodes:>12,}{total_time:>10.2f}{nps:>9,.0f}  {' '.join(moves)}")


def fixed_depth(depth: int, repeat: int) -> None:
    print(f"Full engine, fixed depth {depth}, best of {repeat} runs per position")
    print(f"{'position':<12}{'nodes':>10}{'time (s)':>10}{'nps':>9}  best")
    total_nodes = 0
    total_time = 0.0
    for name, fen in BENCH_POSITIONS:
        best_time = float("inf")
        result = None
        for _ in range(repeat):
            searcher = Searcher(TranspositionTable(16), SearchConfig())
            result = searcher.run(Position(fen), SearchLimits(depth=depth))
            best_time = min(best_time, result.time)
        assert result is not None
        total_nodes += result.nodes
        total_time += best_time
        print(
            f"{name:<12}{result.nodes:>10,}{best_time:>10.2f}{result.nodes / best_time:>9,.0f}"
            f"  {result.best_move}"
        )
    print(f"{'total':<12}{total_nodes:>10,}{total_time:>10.2f}{total_nodes / total_time:>9,.0f}")


def fixed_time(movetime_ms: int) -> None:
    print(f"Full engine, {movetime_ms} ms per position")
    print(f"{'position':<12}{'depth':>6}{'seldepth':>9}{'nodes':>10}{'nps':>9}  best  score")
    for name, fen in BENCH_POSITIONS:
        searcher = Searcher(TranspositionTable(16), SearchConfig())
        budget = TimeBudget(movetime_ms / 1000, movetime_ms / 1000)
        start = time.perf_counter()
        result = searcher.run(Position(fen), SearchLimits(movetime=movetime_ms), budget)
        elapsed = time.perf_counter() - start
        print(
            f"{name:<12}{result.depth:>6}{result.seldepth:>9}{result.nodes:>10,}"
            f"{result.nodes / elapsed:>9,.0f}  {result.best_move}  {result.score}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    p_ab = sub.add_parser("ablation")
    p_ab.add_argument("--depth", type=int, default=4)
    p_fd = sub.add_parser("fixed-depth")
    p_fd.add_argument("--depth", type=int, default=6)
    p_fd.add_argument("--repeat", type=int, default=2)
    p_ft = sub.add_parser("fixed-time")
    p_ft.add_argument("--movetime", type=int, default=2000)
    args = parser.parse_args()
    print(environment())
    print()
    if args.mode == "ablation":
        ablation(args.depth)
    elif args.mode == "fixed-depth":
        fixed_depth(args.depth, args.repeat)
    else:
        fixed_time(args.movetime)


if __name__ == "__main__":
    main()
