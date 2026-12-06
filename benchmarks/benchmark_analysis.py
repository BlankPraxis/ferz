"""Move-analysis cost: time per analysed move at several analysis depths.

Plays fixed games (ferz vs ferz at depth 3 from a few openings) and analyses every move the
way the GUI does: one analysis engine, reset before each move. Reports mean / median / max
seconds per move and how often the extra verification search was needed.

Usage::

    .venv/bin/python benchmarks/benchmark_analysis.py [depth ...]   # default: 4 5 6
"""

from __future__ import annotations

import statistics
import sys
import time

from _common import environment
from ferz import Engine, Position, SearchLimits
from ferz.analysis import analyse_move

OPENINGS = ["e2e4 e7e5 g1f3 b8c6", "d2d4 d7d5 c2c4 e7e6", "e2e4 c7c5 g1f3 d7d6"]
PLIES = 30


def play_game(opening: str) -> list[tuple[str, str]]:
    """(fen before, move) pairs of a deterministic depth-3 self-play game."""
    position = Position()
    engine = Engine(hash_mb=16)
    moves: list[tuple[str, str]] = []
    for uci in opening.split():
        moves.append((position.fen(), uci))
        position.push_uci(uci)
    while len(moves) < PLIES and not position.is_game_over(claim_draw=True):
        best = engine.search(position, SearchLimits(depth=3)).best_move
        assert best is not None
        moves.append((position.fen(), best))
        position.push_uci(best)
    return moves


def main() -> None:
    depths = [int(a) for a in sys.argv[1:]] or [4, 5, 6]
    games = [play_game(o) for o in OPENINGS]
    print(environment())
    print(f"{len(games)} games, {sum(map(len, games))} moves")
    for depth in depths:
        times: list[float] = []
        verified = 0
        engine = Engine(hash_mb=16)
        for game in games:
            for fen, move in game:
                start = time.perf_counter()
                engine.new_game()  # as the GUI does: every move is analysed from a clean state
                a = analyse_move(engine, Position(fen), move, depth)
                times.append(time.perf_counter() - start)
                assert a is not None
                verified += not a.is_engine_choice and a.played.key() >= a.root.key()
        print(
            f"depth {depth}: mean {statistics.mean(times):.2f} s  "
            f"median {statistics.median(times):.2f} s  max {max(times):.2f} s  "
            f"total {sum(times):.1f} s  (moves needing the re-check search: {verified})"
        )


if __name__ == "__main__":
    main()
