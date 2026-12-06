"""Background move analysis on the shared engine thread (lower priority than gameplay).

At most one analysis job is on the :class:`SearchRunner` at a time; the rest wait in a bounded
FIFO queue here. A gameplay search submitted meanwhile preempts the running analysis (the
runner stops it); the interrupted request goes back to the front of the queue and runs again
once the gameplay search is done, so analysis never delays the opponent's move.

The scheduler knows nothing about games: the owner passes a ``valid`` predicate, which is
checked before a request starts and again before its result is published, so a result is
never applied to a move that was taken back or belongs to an earlier game.
"""

from __future__ import annotations

import collections
import threading
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal

from ferz.analysis import analyse_move
from ferz.core.position import Position
from ferz.gui.runner import Priority, Report, SearchRunner
from ferz.gui.session import MoveRecord
from ferz.gui.settings import ANALYSIS_HASH_MB
from ferz.search.engine import Engine
from ferz.search.limits import SearchResult

MAX_QUEUE = 256


@dataclass(eq=False)
class AnalysisRequest:
    """Analyse ``record`` (played from ``position``, which the request owns) to ``depth``."""

    game_id: int
    record: MoveRecord
    position: Position
    depth: int
    root: SearchResult | None = None  # a compatible existing search of ``position``


class AnalysisScheduler(QObject):
    started = Signal(object)  # AnalysisRequest
    completed = Signal(object, object)  # AnalysisRequest, MoveAnalysis
    failed = Signal(object, str)  # AnalysisRequest, error
    dropped = Signal(object)  # AnalysisRequest removed from a full queue

    def __init__(
        self,
        runner: SearchRunner,
        valid: Callable[[AnalysisRequest], bool],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.runner = runner
        self._valid = valid
        # A separate engine from the opponent's: its own transposition table and history, so
        # analysis never changes how the opponent plays. Used only inside runner jobs (D17).
        self.engine = Engine(hash_mb=ANALYSIS_HASH_MB)
        self._queue: collections.deque[AnalysisRequest] = collections.deque()
        self._current: tuple[int, AnalysisRequest] | None = None
        self._abandoned: set[int] = set()  # job ids cancelled by us
        runner.finished.connect(self._on_finished)
        runner.failed.connect(self._on_failed)

    # ------------------------------------------------------------------ queries

    @property
    def busy(self) -> bool:
        return self._current is not None

    def queued(self) -> list[AnalysisRequest]:
        return list(self._queue)

    def current(self) -> AnalysisRequest | None:
        return self._current[1] if self._current is not None else None

    # ------------------------------------------------------------------ commands

    def enqueue(self, request: AnalysisRequest) -> None:
        """Queue a request (replacing a queued one for the same move) and start if idle."""
        self._queue = collections.deque(r for r in self._queue if r.record is not request.record)
        self._queue.append(request)
        while len(self._queue) > MAX_QUEUE:
            self.dropped.emit(self._queue.popleft())
        self._pump()

    def prune(self) -> None:
        """Forget requests that are no longer valid; stop the running one if it is stale."""
        self._queue = collections.deque(r for r in self._queue if self._valid(r))
        if self._current is not None and not self._valid(self._current[1]):
            self._abandon()
        self._pump()

    def clear(self) -> list[AnalysisRequest]:
        """Drop every request and stop the running one; returns what was dropped."""
        dropped = list(self._queue)
        self._queue.clear()
        if self._current is not None:
            dropped.insert(0, self._current[1])
            self._abandon()
        return dropped

    # ------------------------------------------------------------------ internals

    def _abandon(self) -> None:
        assert self._current is not None
        job_id = self._current[0]
        self._abandoned.add(job_id)
        self.runner.cancel(job_id)
        self._current = None

    def _pump(self) -> None:
        while self._current is None and self._queue:
            request = self._queue.popleft()
            if not self._valid(request):
                continue

            def job(
                stop: threading.Event,
                report: Report,
                r: AnalysisRequest = request,
                engine: Engine = self.engine,
            ) -> object:
                # A fresh engine state per move: the rating then depends only on the game, the
                # move and the depth, not on which moves happened to be analysed before.
                engine.new_game()
                return analyse_move(
                    engine, r.position, r.record.uci, r.depth, stop_event=stop, root=r.root
                )

            job_id = self.runner.submit(Priority.ANALYSIS, job)
            self._current = (job_id, request)
            self.started.emit(request)

    def _take(self, job_id: int) -> AnalysisRequest | None:
        """The request of ``job_id`` if it is our running job (and clear it)."""
        if job_id in self._abandoned:
            self._abandoned.discard(job_id)
            return None
        if self._current is None or self._current[0] != job_id:
            return None
        request = self._current[1]
        self._current = None
        return request

    def _on_finished(self, job_id: int, result: object, stopped: bool) -> None:
        request = self._take(job_id)
        if request is None:
            return
        if result is None:
            # Preempted by a gameplay search (or stopped before finishing): run it again later.
            self._queue.appendleft(request)
        elif self._valid(request):
            self.completed.emit(request, result)
        self._pump()

    def _on_failed(self, job_id: int, message: str) -> None:
        request = self._take(job_id)
        if request is None:
            return
        self.failed.emit(request, message)
        self._pump()
