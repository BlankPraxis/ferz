"""Game clock with a fake monotonic time source (pure Python; no Qt needed)."""

from __future__ import annotations

import pytest

from ferz import BLACK, WHITE
from ferz.gui.clock import GameClock, format_clock
from ferz.gui.settings import TimeControl


class FakeTime:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def make(control: TimeControl) -> tuple[GameClock, FakeTime]:
    now = FakeTime()
    return GameClock(control, now), now


def test_only_the_running_clock_counts_down() -> None:
    clock, now = make(TimeControl(60, 0))
    clock.start(WHITE)
    now.t += 7.5
    assert clock.remaining(WHITE) == 52.5 and clock.remaining(BLACK) == 60
    assert clock.running == WHITE and clock.remaining_ms(WHITE) == 52_500


def test_press_adds_the_increment_and_switches() -> None:
    clock, now = make(TimeControl(60, 2))
    clock.start(WHITE)
    now.t += 10
    clock.press(WHITE)
    assert clock.remaining(WHITE) == 52 and clock.running == BLACK
    now.t += 4
    clock.press(BLACK)
    assert clock.remaining(BLACK) == 58 and clock.running == WHITE


def test_flag_fall() -> None:
    clock, now = make(TimeControl(10, 0))
    clock.start(BLACK)
    now.t += 9.99
    assert not clock.flagged(BLACK)
    now.t += 0.02
    assert clock.flagged(BLACK) and not clock.flagged(WHITE)


def test_periods_add_time_and_count_moves_to_go() -> None:
    clock, now = make(TimeControl(100, 0, 2))
    clock.start(WHITE)
    assert clock.movestogo(WHITE) == 2
    for _ in range(2):
        now.t += 10
        clock.press(WHITE)
        now.t += 1
        clock.press(BLACK)
    # Two moves each: one full period, so the initial time was added once.
    assert clock.remaining(WHITE) == pytest.approx(100 - 20 + 100)
    assert clock.remaining(BLACK) == pytest.approx(100 - 2 + 100)
    assert clock.movestogo(WHITE) == 2
    now.t += 1
    clock.press(WHITE)
    assert clock.movestogo(WHITE) == 1
    assert GameClock(TimeControl(60, 0)).movestogo(WHITE) is None


def test_undo_restores_both_clocks() -> None:
    clock, now = make(TimeControl(60, 5))
    clock.start(WHITE)
    now.t += 10
    clock.press(WHITE)  # White 55
    now.t += 20
    clock.press(BLACK)  # Black 45
    now.t += 3
    clock.press(WHITE)  # White 57
    now.t += 8
    clock.press(BLACK)  # Black 42
    now.t += 30  # White thinks, then takes back two plies
    clock.undo(2, WHITE)
    # As at White's second move: White had 52 left (55 - 3), Black 45.
    assert clock.remaining(WHITE) == pytest.approx(52) and clock.remaining(BLACK) == 45
    assert clock.running == WHITE
    now.t += 2
    assert clock.remaining(WHITE) == pytest.approx(50)
    clock.undo(5, WHITE)  # more than recorded: back to White's first move
    # Time already used before that move (10 s) is not given back.
    assert clock.remaining(WHITE) == 50 and clock.remaining(BLACK) == 60


def test_stop_freezes_time() -> None:
    clock, now = make(TimeControl(60, 0))
    clock.start(WHITE)
    now.t += 5
    clock.stop()
    now.t += 100
    assert clock.remaining(WHITE) == 55 and clock.running is None


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(300, "5:00"), (59.9, "0:59"), (9.94, "9.9"), (0.04, "0.0"), (-3, "0.0"), (3723, "1:02:03")],
)
def test_format(seconds: float, text: str) -> None:
    assert format_clock(seconds) == text
