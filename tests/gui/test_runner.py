"""SearchRunner: ordering, preemption, cancellation, errors and cross-thread delivery."""

from __future__ import annotations

import functools
import threading
import time
from collections.abc import Iterator

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from ferz import Engine, Position, SearchLimits, SearchResult
from ferz.gui.runner import Priority, Report, SearchRunner
from tests.gui.conftest import process_events, wait_until


@pytest.fixture
def runner(qapp: QApplication) -> Iterator[SearchRunner]:
    r = SearchRunner()
    yield r
    assert r.shutdown()


class Events:
    def __init__(self, runner: SearchRunner) -> None:
        self.finished: dict[int, tuple[object, bool]] = {}
        self.failed: dict[int, str] = {}
        self.progress: list[tuple[int, object]] = []
        self.threads: set[str] = set()
        runner.finished.connect(self._on_finished)
        runner.failed.connect(self.failed.__setitem__)
        runner.progress.connect(lambda i, p: self.progress.append((i, p)))

    def _on_finished(self, job_id: int, result: object, stopped: bool) -> None:
        self.threads.add(threading.current_thread().name)
        self.finished[job_id] = (result, stopped)


def wait_for_stop(stop: threading.Event, report: Report) -> object:
    report("started")
    stop.wait(10)
    return "stopped"


def test_results_arrive_on_the_gui_thread(runner: SearchRunner) -> None:
    events = Events(runner)
    worker_names: list[str] = []

    def job(stop: threading.Event, report: Report) -> object:
        worker_names.append(threading.current_thread().name)
        report(1)
        return 42

    job_id = runner.submit(Priority.GAMEPLAY, job)
    wait_until(lambda: job_id in events.finished)
    assert events.finished[job_id] == (42, False)
    assert events.progress == [(job_id, 1)]
    assert worker_names == ["ferz-engine"]
    assert events.threads == {threading.main_thread().name}


def test_gameplay_preempts_analysis_and_runs_first(runner: SearchRunner) -> None:
    events = Events(runner)
    order: list[str] = []

    def analysis(stop: threading.Event, report: Report) -> object:
        order.append("analysis")
        stop.wait(10)
        return "partial"

    def gameplay(stop: threading.Event, report: Report) -> object:
        order.append("gameplay")
        return "move"

    a = runner.submit(Priority.ANALYSIS, analysis)
    wait_until(lambda: runner.running_job() == a)
    g = runner.submit(Priority.GAMEPLAY, gameplay)
    wait_until(lambda: g in events.finished and a in events.finished)
    assert events.finished[a] == ("partial", True)  # stopped early: reported as stopped
    assert events.finished[g] == ("move", False)
    assert order == ["analysis", "gameplay"]


def test_queued_jobs_run_in_priority_order(runner: SearchRunner) -> None:
    events = Events(runner)
    order: list[str] = []

    def record(name: str, stop: threading.Event, report: Report) -> object:
        order.append(name)
        return name

    gate = threading.Event()
    blocker = runner.submit(Priority.GAMEPLAY, lambda stop, report: gate.wait(10))
    wait_until(lambda: runner.running_job() == blocker)
    for name, priority in [
        ("a1", Priority.ANALYSIS),
        ("g1", Priority.GAMEPLAY),
        ("a2", Priority.ANALYSIS),
    ]:
        runner.submit(priority, functools.partial(record, name))
    gate.set()
    wait_until(lambda: len(events.finished) == 4)
    assert order == ["g1", "a1", "a2"]


def test_cancel_running_and_queued_jobs(runner: SearchRunner) -> None:
    events = Events(runner)
    running = runner.submit(Priority.GAMEPLAY, wait_for_stop)
    queued = runner.submit(Priority.GAMEPLAY, lambda stop, report: "never")
    wait_until(lambda: runner.running_job() == running)
    runner.cancel(queued)
    runner.cancel(running)
    wait_until(lambda: running in events.finished)
    process_events(0.05)
    assert events.finished[running] == ("stopped", True)
    assert queued not in events.finished
    assert runner.is_idle()


def test_failed_job_reports_an_error_and_the_runner_survives(runner: SearchRunner) -> None:
    events = Events(runner)

    def broken(stop: threading.Event, report: Report) -> object:
        raise ValueError("boom")

    bad = runner.submit(Priority.GAMEPLAY, broken)
    good = runner.submit(Priority.GAMEPLAY, lambda stop, report: "ok")
    wait_until(lambda: good in events.finished)
    assert "ValueError: boom" in events.failed[bad]


def test_shutdown_stops_a_long_real_search(runner: SearchRunner) -> None:
    engine = Engine(hash_mb=1)
    position = Position()
    started = threading.Event()

    def infinite(stop: threading.Event, report: Report) -> object:
        started.set()
        return engine.search(position, SearchLimits(infinite=True), stop_event=stop)

    runner.submit(Priority.GAMEPLAY, infinite)
    assert started.wait(5)
    time.sleep(0.1)
    begin = time.perf_counter()
    assert runner.shutdown(timeout=3)
    assert time.perf_counter() - begin < 1.0
    with pytest.raises(RuntimeError):
        runner.submit(Priority.GAMEPLAY, wait_for_stop)


def test_real_engine_search_through_the_runner(runner: SearchRunner) -> None:
    events = Events(runner)
    engine = Engine(hash_mb=1)

    def search(stop: threading.Event, report: Report) -> object:
        return engine.search(Position(), SearchLimits(depth=3), on_info=report, stop_event=stop)

    job_id = runner.submit(Priority.GAMEPLAY, search)
    wait_until(lambda: job_id in events.finished)
    result, stopped = events.finished[job_id]
    assert isinstance(result, SearchResult) and not stopped
    assert result.best_move in Position().legal_moves()
    assert [p for i, p in events.progress if i == job_id]  # SearchInfo per iteration


def started_at(log: dict[str, float], name: str) -> functools.partial[object]:
    def job(name: str, stop: threading.Event, report: Report) -> object:
        log[name] = time.monotonic()
        return name

    return functools.partial(job, name)


def test_deferred_starts_wait_and_respect_priority(runner: SearchRunner) -> None:
    log: dict[str, float] = {}
    t0 = time.monotonic()
    runner.defer_starts(0.3, Priority.ANALYSIS)  # analysis waits; gameplay does not
    runner.submit(Priority.ANALYSIS, started_at(log, "analysis"))
    runner.submit(Priority.GAMEPLAY, started_at(log, "gameplay"))
    wait_until(lambda: len(log) == 2)
    assert log["gameplay"] - t0 < 0.2
    assert log["analysis"] - t0 >= 0.3
    log.clear()
    t0 = time.monotonic()
    runner.defer_starts(0.3)  # gameplay and everything below it
    runner.submit(Priority.GAMEPLAY, started_at(log, "gameplay"))
    wait_until(lambda: len(log) == 1)
    assert log["gameplay"] - t0 >= 0.3


def test_analysis_settles_after_a_gameplay_job(runner: SearchRunner) -> None:
    log: dict[str, float] = {}
    runner.settle_s = 0.3
    runner.submit(Priority.GAMEPLAY, started_at(log, "gameplay"))
    runner.submit(Priority.ANALYSIS, started_at(log, "analysis"))
    wait_until(lambda: len(log) == 2)
    assert log["analysis"] - log["gameplay"] >= 0.3


def test_shutdown_during_a_deferral_is_prompt(qapp: QApplication) -> None:
    runner = SearchRunner()
    runner.defer_starts(30)
    runner.submit(Priority.GAMEPLAY, wait_for_stop)
    t0 = time.monotonic()
    assert runner.shutdown()
    assert time.monotonic() - t0 < 1.0
