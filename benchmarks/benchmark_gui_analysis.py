"""Does background move analysis slow down the opponent? (needs the ``gui`` extra; offscreen)

1. Preemption latency: an analysis search is running; a gameplay job is submitted. How long
   until the gameplay job starts on the engine thread?
2. Reply time in play: the same human moves against the engine (fixed depth), with move
   analysis on and off. Reports the time from the human move to the engine's reply.

Usage::

    .venv/bin/python benchmarks/benchmark_gui_analysis.py [opponent_depth]   # default: 5
"""

from __future__ import annotations

import functools
import os
import statistics
import sys
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication

from _common import environment
from ferz import WHITE, Engine, Position, SearchLimits
from ferz.gui.app import create_application
from ferz.gui.controller import GameController
from ferz.gui.runner import Priority, SearchRunner
from ferz.gui.settings import AnalysisSettings, EngineSettings, GameSetup, SearchMode

FEN = "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"
HUMAN_MOVES = ["e2e4", "g1f3", "f1c4", "d2d3", "b1c3", "c1e3", "d1d2", "h2h3", "a2a3", "g2g4"]


def _signal(event: threading.Event, stop: threading.Event, report: object) -> object:
    event.set()
    return None


def preemption_latency(samples: int) -> list[float]:
    runner = SearchRunner()
    engine = Engine(hash_mb=16)
    out = []
    for _ in range(samples):
        runner.submit(
            Priority.ANALYSIS,
            lambda stop, report: engine.search(
                Position(FEN), SearchLimits(infinite=True), stop_event=stop
            ),
        )
        time.sleep(0.3)
        started = threading.Event()
        t0 = time.perf_counter()
        runner.submit(Priority.GAMEPLAY, functools.partial(_signal, started))
        started.wait(5)
        out.append((time.perf_counter() - t0) * 1000)
        runner.cancel_all()
    runner.shutdown()
    return out


def wait(predicate: object, timeout: float = 120) -> None:
    end = time.monotonic() + timeout
    while not predicate() and time.monotonic() < end:  # type: ignore[operator]
        QCoreApplication.processEvents()
        time.sleep(0.002)


def reply_times(depth: int, analysis: bool) -> list[float]:
    settings = EngineSettings(mode=SearchMode.DEPTH, depth=depth)
    c = GameController(settings, analysis=AnalysisSettings(enabled=analysis))
    c.new_game(GameSetup(WHITE))
    times = []
    for move in HUMAN_MOVES:
        if not c.session.is_active or move not in c.session.position.legal_moves():
            break
        # Give the analysis of the engine's previous move time to get going, as a human would.
        end = time.monotonic() + 0.3
        while time.monotonic() < end:
            QCoreApplication.processEvents()
            time.sleep(0.005)
        target = c.session.ply + 2
        t0 = time.perf_counter()
        c.human_move(move)
        wait(lambda t=target: c.session.ply >= t or not c.session.is_active)
        times.append(time.perf_counter() - t0)
    c.shutdown()
    return times


def main() -> None:
    depth = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    create_application(["bench"])
    print(environment())
    lat = sorted(preemption_latency(20))
    print(
        f"preemption latency: median {statistics.median(lat):.1f} ms, max {lat[-1]:.1f} ms "
        f"({len(lat)} samples)"
    )
    for analysis in (False, True, False, True):
        t = reply_times(depth, analysis)
        print(
            f"opponent depth {depth}, analysis {'on ' if analysis else 'off'}: "
            f"reply mean {statistics.mean(t):.2f} s, max {max(t):.2f} s over {len(t)} moves"
        )


if __name__ == "__main__":
    main()
