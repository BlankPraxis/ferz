"""The single background thread that runs every engine computation of the GUI (decision D17).

Jobs are plain callables ``fn(stop_event, report) -> result`` executed one at a time in priority
order. ``report(payload)`` publishes progress. Results, progress and errors reach the GUI thread
as Qt signals: the runner object lives in the GUI thread, so Qt queues the emissions from the
worker thread and delivers them through the event loop. Widgets are never touched from the worker.

Submitting a job with a higher priority (a lower number) sets the stop event of a running
lower-priority job, so a gameplay search never waits behind move analysis.

Pure-Python search holds the GIL, so a job running while the board animates a move takes most
of the GUI thread's frames (decision D24). The window therefore asks the runner to hold back:
:meth:`SearchRunner.defer_starts` delays the start of jobs while a move slides, and ``settle_s``
delays analysis after every gameplay job, whose result the GUI is about to animate. A job that
is already running is never paused.
"""

from __future__ import annotations

import enum
import heapq
import itertools
import logging
import threading
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, Signal

log = logging.getLogger(__name__)

Report = Callable[[object], None]
JobFn = Callable[[threading.Event, Report], object]


class Priority(enum.IntEnum):
    GAMEPLAY = 0  # the move the player is waiting for; also engine maintenance (hash resize)
    ANALYSIS = 1  # move review; preempted by gameplay


@dataclass(order=True)
class _Job:
    priority: int
    seq: int
    id: int = field(compare=False)
    fn: JobFn = field(compare=False)
    stop: threading.Event = field(compare=False, default_factory=threading.Event)
    cancelled: bool = field(compare=False, default=False)


class SearchRunner(QObject):
    """Runs engine jobs on one daemon thread. Create and use it on the GUI thread."""

    progress = Signal(int, object)  # job id, payload passed to report()
    finished = Signal(int, object, bool)  # job id, result, stopped (cancelled or preempted)
    failed = Signal(int, str)  # job id, error description

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._cv = threading.Condition()
        self._queue: list[_Job] = []
        self._running: _Job | None = None
        self._closed = False
        self._ids = itertools.count(1)
        # time.monotonic() before which no job of that priority starts, by priority
        self._resume_at = [0.0 for _ in Priority]
        self.settle_s = 0.0  # analysis pause after each gameplay job (set by the window)
        self._thread = threading.Thread(target=self._loop, name="ferz-engine", daemon=True)
        self._thread.start()

    # ------------------------------------------------------------------ GUI-thread API

    def submit(self, priority: Priority, fn: JobFn) -> int:
        """Queue a job; returns its id. Preempts a running job of lower priority."""
        with self._cv:
            if self._closed:
                raise RuntimeError("runner is shut down")
            job_id = next(self._ids)
            heapq.heappush(self._queue, _Job(int(priority), job_id, job_id, fn))
            running = self._running
            if running is not None and running.priority > priority:
                running.stop.set()
            self._cv.notify()
            return job_id

    def cancel(self, job_id: int) -> None:
        """Stop a running job or drop a queued one. Unknown or finished ids are ignored."""
        with self._cv:
            if self._running is not None and self._running.id == job_id:
                self._running.cancelled = True
                self._running.stop.set()
            for job in self._queue:
                if job.id == job_id:
                    job.cancelled = True

    def cancel_all(self, priority: Priority | None = None) -> None:
        """Cancel every queued and running job (of ``priority`` only, if given)."""
        with self._cv:
            jobs = [*self._queue, *([self._running] if self._running else [])]
            for job in jobs:
                if priority is None or job.priority == priority:
                    job.cancelled = True
                    job.stop.set()

    def defer_starts(self, seconds: float, priority: Priority = Priority.GAMEPLAY) -> None:
        """Start no job of ``priority`` or lower for ``seconds`` (running jobs continue)."""
        with self._cv:
            self._defer_locked(seconds, priority)

    def is_idle(self) -> bool:
        with self._cv:
            return self._running is None and not any(not j.cancelled for j in self._queue)

    def running_job(self) -> int | None:
        with self._cv:
            return self._running.id if self._running is not None else None

    def shutdown(self, timeout: float = 3.0) -> bool:
        """Stop everything and join the worker; returns True if it exited within ``timeout``."""
        with self._cv:
            self._closed = True
            for job in [*self._queue, *([self._running] if self._running else [])]:
                job.cancelled = True
                job.stop.set()
            self._queue.clear()
            self._cv.notify_all()
        self._thread.join(timeout)
        return not self._thread.is_alive()

    def _defer_locked(self, seconds: float, priority: Priority) -> None:
        until = time.monotonic() + seconds
        for p in Priority:
            if p >= priority:
                self._resume_at[p] = max(self._resume_at[p], until)

    # ------------------------------------------------------------------ worker thread

    def _loop(self) -> None:
        while True:
            with self._cv:
                while not self._closed:
                    if not self._queue:
                        self._cv.wait()
                        continue
                    delay = self._resume_at[self._queue[0].priority] - time.monotonic()
                    if delay <= 0:
                        break
                    self._cv.wait(delay)
                if self._closed:
                    return
                job = heapq.heappop(self._queue)
                if job.cancelled:
                    continue
                self._running = job
            self._execute(job)
            with self._cv:
                self._running = None
                if job.priority == Priority.GAMEPLAY and self.settle_s > 0:
                    self._defer_locked(self.settle_s, Priority.ANALYSIS)

    def _execute(self, job: _Job) -> None:
        def report(payload: object) -> None:
            if not job.cancelled:
                self.progress.emit(job.id, payload)

        try:
            result = job.fn(job.stop, report)
        except Exception as exc:
            log.error("engine job %d failed:\n%s", job.id, traceback.format_exc())
            if not self._closed:
                self.failed.emit(job.id, f"{type(exc).__name__}: {exc}")
            return
        if not self._closed:
            self.finished.emit(job.id, result, job.stop.is_set())
