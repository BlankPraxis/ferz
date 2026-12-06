"""Game orchestration on the GUI thread: human moves, engine turns, undo, review cursor.

The controller is the only object that changes the :class:`GameSession`. Views read its state
(``board_state()``, ``session``, ``display_ply`` …) when :attr:`changed` fires. Engine searches
run on the :class:`SearchRunner`; their results are applied only after the stale-result checks
in :meth:`_on_job_finished` (see ``docs/GUI_ARCHITECTURE.md``).
"""

from __future__ import annotations

import random
import threading
import time
from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal

from ferz.core.position import IllegalMoveError, Position
from ferz.gui.runner import Priority, Report, SearchRunner
from ferz.gui.session import GameResult, GameSession
from ferz.gui.settings import EngineSettings, GameSetup
from ferz.gui.widgets.board import BoardState
from ferz.search.engine import Engine
from ferz.search.limits import SearchInfo, SearchLimits, SearchResult

PROGRESS_INTERVAL = 0.1  # seconds between search-progress updates sent to the GUI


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
    ) -> None:
        super().__init__(parent)
        self.settings = settings or EngineSettings()
        self.runner = runner or SearchRunner(self)
        # Created here, but used only inside runner jobs (never from the GUI thread; D17).
        self._engine = Engine(
            hash_mb=self.settings.hash_mb, move_overhead_ms=self.settings.move_overhead_ms
        )
        self.session = GameSession()
        self._display_ply: int | None = None  # None: follow the live game
        self._pending: _PendingSearch | None = None
        self.last_info: SearchInfo | None = None
        self.last_result: SearchResult | None = None
        self.runner.finished.connect(self._on_job_finished)
        self.runner.progress.connect(self._on_job_progress)
        self.runner.failed.connect(self._on_job_failed)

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
        return BoardState.from_position(
            position,
            interactive=self.can_move(),
            last_move=self.session.last_move_squares(ply),
        )

    # ------------------------------------------------------------------ game lifecycle

    def new_game(self, setup: GameSetup) -> None:
        """Start a new game; raises FenError / InvalidPositionError for a bad FEN."""
        color = setup.human_color if setup.human_color is not None else random.randrange(2)
        session = GameSession(setup.fen, color)  # validates before anything is cancelled
        self._cancel_search()
        self.session = session
        self._display_ply = None
        self.last_info = None
        self.last_result = None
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
            self.session.play(uci)
        except IllegalMoveError:
            return False
        self._display_ply = None
        self.changed.emit()
        self._after_change()
        return True

    def undo(self) -> None:
        """Take back moves up to the human's previous decision (cancels a running search)."""
        plies = self.session.plies_to_undo()
        if plies == 0:
            return
        self._cancel_search()
        self.session.undo(plies)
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

    def apply_engine_settings(self, settings: EngineSettings) -> None:
        """Use new engine settings from the next search on. A running search is restarted."""
        old = self.settings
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
        if self._pending is not None and settings.limits() != old.limits():
            self._cancel_search()
            self._after_change()
        self.changed.emit()

    def shutdown(self) -> None:
        self._cancel_search()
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
        limits: SearchLimits = self.settings.limits()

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
        # Draw policy: the engine claims an available fifty-move/threefold draw unless it
        # believes it is better (score from its own point of view > 0).
        if session.can_claim_draw() and result.score <= 0:
            session.claim_draw()
        else:
            try:
                session.play(result.best_move)
            except IllegalMoveError:
                self.changed.emit()
                self.error.emit(f"The engine proposed an illegal move: {result.best_move}")
                return
        self.changed.emit()
        if not session.is_active:
            self._announce_result()

    def _announce_result(self) -> None:
        result: GameResult | None = self.session.result
        if result is not None:
            self.game_over.emit(result)
