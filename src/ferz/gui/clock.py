"""The game clock (pure Python). Time comes from a monotonic clock, never from frame counts.

One player's clock runs at a time. :meth:`GameClock.press` ends the mover's turn: it charges
the elapsed time, adds the increment (and a new period's time when a period is complete) and
starts the opponent's clock. :meth:`undo` restores the clocks as they were before the
taken-back moves. The clock does not decide anything; the controller polls
:meth:`flagged` and ends the game.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from ferz.core.constants import BLACK, WHITE
from ferz.gui.settings import TimeControl


@dataclass(frozen=True, slots=True)
class _Snapshot:
    remaining: tuple[float, float]  # seconds, by colour
    moves: tuple[int, int]  # moves completed, by colour


class GameClock:
    def __init__(self, control: TimeControl, now: Callable[[], float] = time.monotonic) -> None:
        self.control = control
        self._now = now
        self._remaining = [float(control.initial_s), float(control.initial_s)]
        self._moves = [0, 0]
        self._running: int | None = None
        self._since = 0.0
        self._history: list[_Snapshot] = []

    # ------------------------------------------------------------------ queries

    @property
    def running(self) -> int | None:
        """The colour whose clock is running, or None."""
        return self._running

    def remaining(self, color: int) -> float:
        """Seconds left for ``color`` right now (may be negative after a flag fall)."""
        left = self._remaining[color]
        if self._running == color:
            left -= self._now() - self._since
        return left

    def remaining_ms(self, color: int) -> int:
        return int(self.remaining(color) * 1000)

    def flagged(self, color: int) -> bool:
        return self.remaining(color) <= 0

    def movestogo(self, color: int) -> int | None:
        """Moves ``color`` must still make in the current period (None without periods)."""
        period = self.control.moves_per_period
        if not period:
            return None
        return period - self._moves[color] % period

    # ------------------------------------------------------------------ changes

    def start(self, color: int) -> None:
        """Start ``color``'s clock (stopping the other one, which keeps its time)."""
        self.stop()
        self._running = color
        self._since = self._now()

    def stop(self) -> None:
        if self._running is not None:
            self._remaining[self._running] = self.remaining(self._running)
            self._running = None

    def press(self, color: int) -> None:
        """``color`` completed a move: charge, add increment / period time, start the other."""
        self._history.append(
            _Snapshot(self._snapshot_remaining(), (self._moves[0], self._moves[1]))
        )
        if self._running == color:
            self.stop()
        control = self.control
        self._moves[color] += 1
        self._remaining[color] += control.increment_s
        if control.moves_per_period and self._moves[color] % control.moves_per_period == 0:
            self._remaining[color] += control.initial_s
        self.start(BLACK if color == WHITE else WHITE)

    def undo(self, plies: int, side_to_move: int) -> None:
        """Take back ``plies`` presses and run ``side_to_move``'s clock from now."""
        plies = min(plies, len(self._history))
        if plies:
            snapshot = self._history[-plies]
            del self._history[-plies:]
            self._remaining = list(snapshot.remaining)
            self._moves = list(snapshot.moves)
        self._running = None
        self.start(side_to_move)

    def _snapshot_remaining(self) -> tuple[float, float]:
        return (self.remaining(WHITE), self.remaining(BLACK))


def format_clock(seconds: float) -> str:
    """``"4:59"``, ``"1:02:03"``, and tenths below ten seconds (``"9.4"``); never negative."""
    seconds = max(seconds, 0.0)
    if seconds < 10:
        return f"{int(seconds * 10) / 10:.1f}"
    whole = int(seconds)
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"
