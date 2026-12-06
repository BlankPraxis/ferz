"""Static evaluation throughput (pawn-structure cache warm and cold).

Usage: python benchmarks/benchmark_evaluation.py
"""

from __future__ import annotations

import time

from _common import BENCH_POSITIONS, environment
from ferz.core.position import Position
from ferz.evaluation import evaluator


def main() -> None:
    print(environment())
    print()
    positions = [Position(fen) for _, fen in BENCH_POSITIONS]
    iterations = 5000
    for label, clear in (("cold pawn cache", True), ("warm pawn cache", False)):
        start = time.perf_counter()
        for _ in range(iterations):
            for pos in positions:
                if clear:
                    evaluator._PAWN_CACHE.clear()
                evaluator.evaluate(pos)
        elapsed = time.perf_counter() - start
        count = iterations * len(positions)
        print(
            f"evaluate ({label}): {count / elapsed:>10,.0f} evals/s "
            f"({elapsed / count * 1e6:.1f} us/eval)"
        )


if __name__ == "__main__":
    main()
