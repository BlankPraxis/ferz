"""Move generation, make/unmake and perft throughput.

Usage: python benchmarks/benchmark_movegen.py [--repeat N]
"""

from __future__ import annotations

import argparse
import functools
import statistics
import time
from collections.abc import Callable

from _common import BENCH_POSITIONS, environment
from ferz.core.perft import perft
from ferz.core.position import Position


def _best_of(repeat: int, func: Callable[[], object]) -> float:
    times = []
    for _ in range(repeat):
        start = time.perf_counter()
        func()
        times.append(time.perf_counter() - start)
    return min(times)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    print(environment())
    print()

    positions = [Position(fen) for _, fen in BENCH_POSITIONS]
    iterations = 2000

    def gen() -> None:
        for pos in positions:
            for _ in range(iterations):
                pos.gen_legal()

    elapsed = _best_of(args.repeat, gen)
    calls = iterations * len(positions)
    moves = sum(len(p.gen_legal()) for p in positions) * iterations
    print(f"gen_legal:   {calls / elapsed:>10,.0f} calls/s  {moves / elapsed:>12,.0f} moves/s")

    def make_unmake() -> None:
        for pos in positions:
            moves = pos.gen_legal()
            for _ in range(200):
                for m in moves:
                    pos.make(m)
                    pos.unmake()

    elapsed = _best_of(args.repeat, make_unmake)
    pairs = sum(len(p.gen_legal()) for p in positions) * 200
    print(f"make+unmake: {pairs / elapsed:>10,.0f} pairs/s")

    rates = []
    for name, fen, depth in (
        ("startpos", BENCH_POSITIONS[0][1], 4),
        ("kiwipete", BENCH_POSITIONS[2][1], 3),
        ("endgame", BENCH_POSITIONS[4][1], 5),
    ):
        pos = Position(fen)
        nodes = perft(pos, depth)
        elapsed = _best_of(args.repeat, functools.partial(perft, pos, depth))
        rates.append(nodes / elapsed)
        print(
            f"perft {name} d{depth}: {nodes:>9,} nodes in {elapsed:6.3f}s "
            f"= {nodes / elapsed:>10,.0f} nodes/s (bulk-counted leaves)"
        )
    print(f"perft mean: {statistics.mean(rates):,.0f} nodes/s")


if __name__ == "__main__":
    main()
