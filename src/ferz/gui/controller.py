"""Game orchestration on the GUI thread: human moves, engine turns, undo, review cursor.

The controller is the only object that changes the :class:`GameSession`. Views read its state
(``board_state()``, ``session``, ``display_ply`` …) when :attr:`changed` fires. Engine searches
run on the :class:`SearchRunner`; their results are applied only after the stale-result checks
in :meth:`_on_job_finished` (see ``docs/GUI_ARCHITECTURE.md``).
"""

from __future__ import annotations

import logging
import random
import threading
import time
from dataclasses import dataclass, replace

from PySide6.QtCore import QObject, QTimer, Signal

from ferz.analysis import MoveAnalysis, Score
from ferz.core.constants import BLACK, WHITE
from ferz.core.position import IllegalMoveError, Position
from ferz.gui.analysis_scheduler import AnalysisRequest, AnalysisScheduler
from ferz.gui.clock import GameClock
from ferz.gui.runner import Priority, Report, SearchRunner
from ferz.gui.session import AnalysisState, GameResult, GameSession, MoveRecord, PositionEval
from ferz.gui.settings import AnalysisSettings, EngineSettings, GameSetup, SearchMode
from ferz.gui.widgets.board import BoardState
from ferz.search.engine import Engine
from ferz.search.limits import SearchInfo, SearchLimits, SearchResult

PROGRESS_INTERVAL = 0.1  # seconds between search-progress updates sent to the GUI
CLOCK_CHECK_MS = 50  # how often a running game clock is checked for a flag fall

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class EvalView:
    """What the evaluation bar shows for the displayed position.

    ``score`` is White-relative. ``result`` is set instead for a finished position
    ("1-0", "0-1", "½-½"). Both ``None``: no evaluation (``pending`` tells whether one is
    being computed).
    """

    score: Score | None = None
    depth: int = 0
    result: str | None = None
    pending: bool = False
    live: bool = False  # from the running gameplay search rather than a finished one


@dataclass(frozen=True, slots=True)
class _PendingSearch:
    job_id: int
    game_id: int
    ply: int
    side: int
    started: float


class GameController(QObject):
    changed = Signal()  # session, review cursor or thinking state changed
    search_info = Signal(object)  # SearchInfo of the running engine search (engine's view)
    game_over = Signal(object)  # GameResult
    error = Signal(str)

    def __init__(
        self,
        settings: EngineSettings | None = None,
        runner: SearchRunner | None = None,
        parent: QObject | None = None,
        analysis: AnalysisSettings | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings or EngineSettings()
        self.analysis_settings = analysis or AnalysisSettings()
        self.runner = runner or SearchRunner(self)
        # Created here, but used only inside runner jobs (never from the GUI thread; D17).
        self._engine = Engine(
            hash_mb=self.settings.hash_mb,
            move_overhead_ms=self.settings.move_overhead_ms,
            config=self.settings.features,
        )
        self.session = GameSession()
        self.clock: GameClock | None = None
        # Clock-related settings changed during a game take effect at the next new game.
        self.next_game_settings: EngineSettings | None = None
        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(CLOCK_CHECK_MS)
        self._clock_timer.timeout.connect(self._check_clock)
        self._display_ply: int | None = None  # None: follow the live game
        self._pending: _PendingSearch | None = None
        self.last_info: SearchInfo | None = None
        self.last_result: SearchResult | None = None
        self.runner.finished.connect(self._on_job_finished)
        self.runner.progress.connect(self._on_job_progress)
        self.runner.failed.connect(self._on_job_failed)
        self.analysis = AnalysisScheduler(self.runner, self._analysis_valid, self)
        self.analysis.started.connect(self._on_analysis_started)
        self.analysis.completed.connect(self._on_analysis_completed)
        self.analysis.failed.connect(self._on_analysis_failed)
        self.analysis.dropped.connect(self._on_analysis_dropped)

    # ------------------------------------------------------------------ queries

    @property
    def thinking(self) -> bool:
        return self._pending is not None

    def thinking_since(self) -> float | None:
        return self._pending.started if self._pending is not None else None

    @property
    def display_ply(self) -> int:
        return self.session.ply if self._display_ply is None else self._display_ply

    @property
    def reviewing(self) -> bool:
        return self._display_ply is not None and self._display_ply != self.session.ply

    def displayed_position(self) -> Position:
        return self.session.position_at(self.display_ply)

    def can_move(self) -> bool:
        """The human may move on the board right now."""
        return not self.reviewing and self.session.is_human_turn and self._pending is None

    def can_undo(self) -> bool:
        return self.session.plies_to_undo() > 0

    def board_state(self) -> BoardState:
        ply = self.display_ply
        position = self.session.position_at(ply)
        badge = None
        if ply > 0:
            record = self.session.records[ply - 1]
            if record.analysis is not None:
                badge = (record.to_square, record.analysis.classification.value)
        return BoardState.from_position(
            position,
            interactive=self.can_move(),
            last_move=self.session.last_move_squares(ply),
            badge=badge,
        )

    def displayed_record(self) -> MoveRecord | None:
        """The move that led to the displayed position (None at the start)."""
        ply = self.display_ply
        return self.session.records[ply - 1] if ply > 0 else None

    def displayed_evaluation(self) -> EvalView:
        """Evaluation of the displayed position, never of another one."""
        session = self.session
        ply = self.display_ply
        position = session.position_at(ply)
        outcome = position.outcome()
        if outcome is not None:
            result = "½-½" if outcome.winner is None else ("1-0" if outcome.winner == 0 else "0-1")
            return EvalView(result=result)
        stored: PositionEval | None = session.evaluations.get(ply)
        if stored is not None:
            return EvalView(stored.score, stored.depth)
        info = self.last_info
        if self._pending is not None and ply == session.ply and info is not None:
            score = Score(0, info.mate) if info.mate else Score(info.score)
            return EvalView(score.for_white(self._pending.side), info.depth, live=True)
        neighbours = [r for r in session.records[max(ply - 1, 0) : ply + 1]]
        pending = any(
            r.analysis_state in (AnalysisState.PENDING, AnalysisState.ANALYZING) for r in neighbours
        ) or (self._pending is not None and ply == session.ply)
        return EvalView(pending=pending)

    # ------------------------------------------------------------------ game lifecycle

    def new_game(self, setup: GameSetup) -> None:
        """Start a new game; raises FenError / InvalidPositionError for a bad FEN."""
        color = setup.human_color if setup.human_color is not None else random.randrange(2)
        session = GameSession(setup.fen, color)  # validates before anything is cancelled
        self._cancel_search()
        self.analysis.clear()
        if self.next_game_settings is not None:
            self.settings, self.next_game_settings = self.next_game_settings, None
        self.session = session
        self._display_ply = None
        self.last_info = None
        self.last_result = None
        self._start_clock()
        engine = self._engine
        self.runner.submit(Priority.GAMEPLAY, lambda stop, report: engine.new_game())
        self.changed.emit()
        self._after_change()

    def restart(self) -> None:
        """Same start position and colours, new game."""
        self.new_game(GameSetup(self.session.human_color, self.session.initial_fen))

    def human_move(self, uci: str) -> bool:
        """Play the human's move if allowed and legal; returns whether it was played."""
        if not self.can_move():
            return False
        try:
            record = self.session.play(uci)
        except IllegalMoveError:
            return False
        self._press_clock(record.color)
        self._display_ply = None
        self.changed.emit()
        self._after_change()  # the engine's search goes first; analysis waits behind it
        self._request_analysis(record)
        return True

    def undo(self) -> None:
        """Take back moves up to the human's previous decision (cancels a running search)."""
        plies = self.session.plies_to_undo()
        if plies == 0:
            return
        self._cancel_search()
        self.session.undo(plies)
        if self.clock is not None:
            self.clock.undo(plies, self.session.side_to_move)
            self._clock_timer.start()
        self.analysis.prune()
        self._display_ply = None
        self.changed.emit()
        self._after_change()

    def resign(self) -> None:
        if not self.session.is_active:
            return
        self._cancel_search()
        self.session.resign(self.session.human_color)
        self.changed.emit()
        self._announce_result()

    def claim_draw(self) -> bool:
        """The human claims a fifty-move / threefold draw on their turn."""
        if not self.session.is_human_turn or not self.session.claim_draw():
            return False
        self.changed.emit()
        self._announce_result()
        return True

    def apply_engine_settings(self, settings: EngineSettings) -> bool:
        """Apply new opponent settings; returns True if part of them waits for a new game.

        Search limits, hash, overhead and search features apply from the next search (a
        running search with different limits is restarted). Hash resizing and feature changes
        run as engine-thread jobs, so they never touch a table that is being searched. A change
        of the clock (to or from clock mode, or another time control) would change the game in
        progress, so it is kept in :attr:`next_game_settings` until the next new game.
        """
        old = self.settings
        clock_change = (old.uses_clock or settings.uses_clock) and (
            old.mode != settings.mode or old.time_control != settings.time_control
        )
        deferred = clock_change and self.session.ply > 0 and self.session.is_active
        if deferred:
            self.next_game_settings = settings
            settings = replace(settings, mode=old.mode, time_control=old.time_control)
        else:
            self.next_game_settings = None
        self.settings = settings
        engine = self._engine
        if settings.hash_mb != old.hash_mb:
            size = settings.hash_mb
            self.runner.submit(Priority.GAMEPLAY, lambda stop, report: engine.set_hash_size(size))
        if settings.move_overhead_ms != old.move_overhead_ms:
            overhead = settings.move_overhead_ms
            self.runner.submit(
                Priority.GAMEPLAY,
                lambda stop, report: setattr(engine, "move_overhead_ms", overhead),
            )
        if settings.features != old.features:
            features = settings.features
            self.runner.submit(Priority.GAMEPLAY, lambda stop, report: engine.set_config(features))
        if clock_change and not deferred:
            # No move made yet: the new clock (or none) replaces the old one right away.
            self._cancel_search()
            self._start_clock()
            self._after_change()
        elif self._pending is not None and _limits_key(settings) != _limits_key(old):
            self._cancel_search()
            self._after_change()
        self.changed.emit()
        return deferred

    def clear_hash(self) -> None:
        """Clear the opponent's transposition table (between searches, on the engine thread)."""
        engine = self._engine
        self.runner.submit(Priority.GAMEPLAY, lambda stop, report: engine.clear_hash())

    def apply_analysis_settings(self, settings: AnalysisSettings) -> None:
        """Switch analysis on/off or change its budget; queues moves that still need it."""
        old, self.analysis_settings = self.analysis_settings, settings
        if not settings.enabled:
            for request in self.analysis.clear():
                if self.session.owns(request.record):
                    request.record.analysis_state = AnalysisState.CANCELLED
        elif settings.depth != old.depth or not old.enabled or settings.both_sides:
            # Turned on, or more moves to rate: queue what is missing. A new depth re-rates
            # everything so that all ratings of a game come from the same budget.
            self.analyse_all(only_missing=settings.depth == old.depth, manual=False)
        self.changed.emit()

    def analyse_all(self, only_missing: bool = True, manual: bool = True) -> None:
        """Queue the moves of the game (only those without a result, by default).

        ``manual`` (the menu action) rates every move even while automatic rating is off or
        limited to the human's moves.
        """
        for record in self.session.records:
            if only_missing and record.analysis_state in (
                AnalysisState.COMPLETE,
                AnalysisState.PENDING,
                AnalysisState.ANALYZING,
            ):
                continue
            self._request_analysis(record, force=manual)
        self.changed.emit()

    def reanalyse(self, ply: int) -> None:
        """Analyse the move at ``ply`` again (with the current analysis budget)."""
        if 0 < ply <= self.session.ply:
            self._request_analysis(self.session.records[ply - 1], force=True)
            self.changed.emit()

    def shutdown(self) -> None:
        self._clock_timer.stop()
        self._cancel_search()
        self.analysis.clear()
        self.runner.shutdown()

    # ------------------------------------------------------------------ review cursor

    def set_display_ply(self, ply: int | None) -> None:
        """Show the position after ``ply`` moves (``None`` or the live ply: follow the game)."""
        if ply is not None:
            ply = max(0, min(ply, self.session.ply))
            if ply == self.session.ply:
                ply = None
        if ply != self._display_ply:
            self._display_ply = ply
            self.changed.emit()

    def go_first(self) -> None:
        self.set_display_ply(0)

    def go_previous(self) -> None:
        self.set_display_ply(self.display_ply - 1)

    def go_next(self) -> None:
        self.set_display_ply(self.display_ply + 1)

    def go_live(self) -> None:
        self.set_display_ply(None)

    # ------------------------------------------------------------------ engine turns

    def _after_change(self) -> None:
        if not self.session.is_active:
            self._announce_result()
        elif self.session.is_engine_turn and self._pending is None:
            self._start_engine_search()

    def _start_engine_search(self) -> None:
        engine = self._engine
        snapshot = self.session.position.copy()  # the worker never sees the live position
        limits: SearchLimits
        if self.clock is not None:
            clock = self.clock
            limits = self.settings.clock_limits(
                clock.remaining_ms(WHITE),
                clock.remaining_ms(BLACK),
                clock.movestogo(self.session.engine_color),
            )
        else:
            limits = self.settings.limits()

        def job(stop: threading.Event, report: Report) -> object:
            last = 0.0

            def on_info(info: SearchInfo) -> None:
                nonlocal last
                now = time.monotonic()
                if now - last >= PROGRESS_INTERVAL:
                    last = now
                    report(info)

            return engine.search(snapshot, limits, on_info=on_info, stop_event=stop)

        job_id = self.runner.submit(Priority.GAMEPLAY, job)
        self._pending = _PendingSearch(
            job_id,
            self.session.game_id,
            self.session.ply,
            self.session.side_to_move,
            time.monotonic(),
        )
        self.last_info = None
        self.changed.emit()

    def _cancel_search(self) -> None:
        if self._pending is not None:
            self.runner.cancel(self._pending.job_id)
            self._pending = None

    def _on_job_progress(self, job_id: int, payload: object) -> None:
        current = self._pending is not None and job_id == self._pending.job_id
        if current and isinstance(payload, SearchInfo):
            self.last_info = payload
            self.search_info.emit(payload)

    def _on_job_failed(self, job_id: int, message: str) -> None:
        if self._pending is not None and job_id == self._pending.job_id:
            self._pending = None
            self.changed.emit()
            self.error.emit(f"The engine failed: {message}")

    def _on_job_finished(self, job_id: int, result: object, stopped: bool) -> None:
        pending = self._pending
        if pending is None or job_id != pending.job_id:
            return  # cancelled, superseded or a maintenance job
        self._pending = None
        session = self.session
        stale = (
            pending.game_id != session.game_id
            or pending.ply != session.ply
            or pending.side != session.side_to_move
            or not session.is_engine_turn
        )
        if stale or not isinstance(result, SearchResult) or result.best_move is None:
            self.changed.emit()
            return
        self.last_result = result
        self._record_search_evaluation(pending.ply, pending.side, result)
        # Draw policy: the engine claims an available fifty-move/threefold draw unless it
        # believes it is better (score from its own point of view > 0).
        if session.can_claim_draw() and result.score <= 0:
            session.claim_draw()
        else:
            try:
                record = session.play(result.best_move)
                self._press_clock(record.color)
            except IllegalMoveError:
                self.changed.emit()
                self.error.emit(f"The engine proposed an illegal move: {result.best_move}")
                return
            self._request_analysis(record, root=self._reusable_root(result, stopped))
        self.changed.emit()
        if not session.is_active:
            self._announce_result()

    # ------------------------------------------------------------------ clock

    def _start_clock(self) -> None:
        """A fresh clock for the current game when clock mode is on (else no clock)."""
        if self.settings.uses_clock and self.session.is_active:
            self.clock = GameClock(self.settings.time_control)
            self.clock.start(self.session.side_to_move)
            self._clock_timer.start()
        else:
            self.clock = None
            self._clock_timer.stop()

    def _press_clock(self, color: int) -> None:
        if self.clock is None:
            return
        self.clock.press(color)
        if not self.session.is_active:
            self.clock.stop()

    def _check_clock(self) -> None:
        clock, session = self.clock, self.session
        if clock is None or not session.is_active:
            self._clock_timer.stop()
            return
        side = session.side_to_move
        if clock.running == side and clock.flagged(side):
            self._cancel_search()  # a late engine result is then stale (game over)
            session.flag(side)
            self.changed.emit()
            self._announce_result()

    def _announce_result(self) -> None:
        if self.clock is not None:
            self.clock.stop()
            self._clock_timer.stop()
        result: GameResult | None = self.session.result
        if result is not None:
            self.game_over.emit(result)

    # ------------------------------------------------------------------ move analysis

    def _analysis_valid(self, request: AnalysisRequest) -> bool:
        return request.game_id == self.session.game_id and self.session.owns(request.record)

    def _request_analysis(
        self, record: MoveRecord, root: SearchResult | None = None, force: bool = False
    ) -> None:
        settings = self.analysis_settings
        if not settings.enabled and not force:
            return
        if not settings.both_sides and record.color != self.session.human_color and not force:
            return
        if not self.session.owns(record):
            return
        record.analysis_state = AnalysisState.PENDING
        position = self.session.position_at(record.ply - 1)
        self.analysis.enqueue(
            AnalysisRequest(self.session.game_id, record, position, settings.depth, root)
        )

    def _reusable_root(self, result: SearchResult, stopped: bool) -> SearchResult | None:
        """The gameplay search may stand in for the analysis root search only when it used
        exactly the analysis budget (a completed fixed-depth search of the same depth)."""
        same_budget = (
            self.settings.mode is SearchMode.DEPTH
            and self.settings.depth == self.analysis_settings.depth
            and result.depth == self.analysis_settings.depth
        )
        return result if same_budget and not stopped else None

    def _record_search_evaluation(self, ply: int, side: int, result: SearchResult) -> None:
        if result.best_move is None or result.depth <= 0:
            return
        self.session.record_evaluation(ply, Score.from_result(result).for_white(side), result.depth)

    def _on_analysis_started(self, request: AnalysisRequest) -> None:
        if self._analysis_valid(request):
            request.record.analysis_state = AnalysisState.ANALYZING
            self.changed.emit()

    def _on_analysis_completed(self, request: AnalysisRequest, result: object) -> None:
        if not self._analysis_valid(request) or not isinstance(result, MoveAnalysis):
            return
        record = request.record
        record.analysis = result
        record.analysis_state = AnalysisState.COMPLETE
        session = self.session
        # The root search evaluated the position before the move; the played-move score (from
        # the shallower child search, or the root's own line for the engine's choice) the
        # position after it. The deeper of competing evaluations is kept.
        session.record_evaluation(record.ply - 1, result.root.for_white(result.mover), result.depth)
        after = result.played.after_move()
        if after is not None:
            session.record_evaluation(
                record.ply, after.for_white(result.mover ^ 1), result.depth - 1
            )
        self.changed.emit()

    def _on_analysis_failed(self, request: AnalysisRequest, message: str) -> None:
        log.error("move analysis failed: %s", message)
        if self._analysis_valid(request):
            request.record.analysis_state = AnalysisState.UNAVAILABLE
            self.changed.emit()

    def _on_analysis_dropped(self, request: AnalysisRequest) -> None:
        if self._analysis_valid(request):
            request.record.analysis_state = AnalysisState.UNAVAILABLE


def _limits_key(settings: EngineSettings) -> object:
    """What decides the opponent's next search (to know whether to restart one)."""
    if settings.uses_clock:
        return ("clock", settings.time_control)
    return settings.limits()
