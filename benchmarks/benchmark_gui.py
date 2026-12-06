"""GUI responsiveness benchmark (needs the ``gui`` extra; runs on Qt's offscreen platform).

Measures, for several GIL switch intervals:

* board repaint time with no search running (full redraw vs cached base layer);
* repaint time of a drag frame (only the dragged piece moves) while a search runs on another
  thread, which is when a pure-Python app feels sluggish (GIL convoy effect);
* how much a continuously repainting GUI slows the search down (fixed-depth search time).

Usage::

    .venv/bin/python benchmarks/benchmark_gui.py [interval_ms ...]   # default: 5 0.5
"""

from __future__ import annotations

import os
import statistics
import sys
import threading
import time
from collections.abc import Callable

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QPointF

from _common import environment
from ferz import Engine, Position, SearchLimits
from ferz.gui.app import create_application
from ferz.gui.widgets.board import BoardState, BoardWidget

FEN = "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"


def summary(times_ms: list[float]) -> str:
    xs = sorted(times_ms)
    p90 = xs[int(len(xs) * 0.9)]
    return f"median {statistics.median(xs):6.2f} ms  p90 {p90:6.2f} ms  max {xs[-1]:6.2f} ms"


def time_selection(board: BoardWidget, frames: int) -> list[float]:
    """Repaint after selecting / deselecting a piece (what a click costs)."""
    board._drag_pos = None
    out = []
    for i in range(frames):
        board._selected = 12 if i % 2 == 0 else None
        start = time.perf_counter()
        board.repaint()
        out.append((time.perf_counter() - start) * 1000)
    return out


def time_repaints(board: BoardWidget, frames: int, move_piece: bool) -> list[float]:
    out = []
    for i in range(frames):
        if move_piece:  # a drag frame: only the overlay changes
            board._drag_pos = QPointF(200 + (i % 40) * 3, 300)
        else:  # invalidate the cached base layer: full redraw
            board._base_key = None
        start = time.perf_counter()
        board.repaint()
        out.append((time.perf_counter() - start) * 1000)
    return out


def search_while_repainting(board: BoardWidget, search: Callable[[], float]) -> float:
    """Run ``search`` on a thread while this (GUI) thread repaints drag frames nonstop."""
    result: list[float] = []
    searcher = threading.Thread(target=lambda: result.append(search()))
    searcher.start()
    while searcher.is_alive():
        time_repaints(board, 1, move_piece=True)
        QCoreApplication.processEvents()
    return result[0]


def main() -> None:
    intervals = [float(a) / 1000 for a in sys.argv[1:]] or [0.005, 0.0005]
    app = create_application(["bench"])
    board = BoardWidget()
    board.resize(720, 720)
    board.show()
    board.set_state(BoardState.from_position(Position(FEN), interactive=True))
    board._press_square = 12  # e2: pretend the user is dragging this pawn
    QCoreApplication.processEvents()
    print(environment())
    print(f"board 720x720, platform {app.platformName()}")  # type: ignore[attr-defined]
    print(f"idle, full redraw:      {summary(time_repaints(board, 60, move_piece=False))}")
    print(f"idle, drag frame:       {summary(time_repaints(board, 60, move_piece=True))}")
    original = sys.getswitchinterval()
    for interval in intervals:
        sys.setswitchinterval(interval)
        stop = threading.Event()
        engine = Engine(hash_mb=8)
        worker = threading.Thread(
            target=engine.search,
            args=(Position(), SearchLimits(infinite=True)),
            kwargs={"stop_event": stop},
        )
        worker.start()
        time.sleep(0.3)
        frames = time_repaints(board, 80, move_piece=True)
        full = time_repaints(board, 40, move_piece=False)
        clicks = time_selection(board, 40)
        stop.set()
        worker.join()

        # Search slowdown: same fixed-depth search alone and with the GUI repainting.
        def timed_search() -> float:
            e = Engine(hash_mb=8)
            return e.search(Position(FEN), SearchLimits(depth=6)).time

        alone = min(timed_search() for _ in range(2))
        result = search_while_repainting(board, timed_search)
        print(
            f"switch {interval * 1000:4.1f} ms: during search: drag frame {summary(frames)}; "
            f"full redraw {summary(full)}\n"
            f"                 select/deselect click {summary(clicks)}\n"
            "                 "
            f"depth-6 search alone {alone:.2f} s, with GUI repainting {result:.2f} s"
        )
    sys.setswitchinterval(original)


if __name__ == "__main__":
    main()
