"""Application settings: typed, validated, immutable dataclasses (pure Python, no Qt).

``Preferences`` is what is saved between launches (see ``gui/preferences.py``). Each part is
validated on construction, so an invalid value can never reach the engine or the widgets.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field, replace
from typing import Final

from ferz.core.constants import WHITE
from ferz.search.limits import SearchLimits
from ferz.search.search import SearchConfig

HASH_MIN_MB: Final = 1
HASH_MAX_MB: Final = 4096  # the UCI option's range; the dialog warns above HASH_WARN_MB
HASH_WARN_MB: Final = 512
OVERHEAD_MAX_MS: Final = 5000
DEPTH_MAX: Final = 30


class SearchMode(enum.Enum):
    DEPTH = "depth"
    MOVETIME = "movetime"
    NODES = "nodes"
    CLOCK = "clock"  # both players on a game clock; the engine manages its own time


CLOCK_INITIAL_MAX_S: Final = 3 * 3600
CLOCK_INCREMENT_MAX_S: Final = 180
CLOCK_MOVES_MAX: Final = 100


@dataclass(frozen=True, slots=True)
class TimeControl:
    """``initial_s`` per player plus ``increment_s`` after each move (Fischer).

    With ``moves_per_period`` > 0, each player receives ``initial_s`` again after every
    ``moves_per_period`` of their own moves (e.g. 40 moves in 90 minutes, repeating).
    """

    initial_s: int = 300
    increment_s: int = 2
    moves_per_period: int = 0

    def __post_init__(self) -> None:
        if not 10 <= self.initial_s <= CLOCK_INITIAL_MAX_S:
            raise ValueError("initial time must be 10 s .. 3 h")
        if not 0 <= self.increment_s <= CLOCK_INCREMENT_MAX_S:
            raise ValueError(f"increment must be 0..{CLOCK_INCREMENT_MAX_S} s")
        if not 0 <= self.moves_per_period <= CLOCK_MOVES_MAX:
            raise ValueError(f"moves per period must be 0..{CLOCK_MOVES_MAX}")

    def describe(self) -> str:
        """``"5+2"`` (minutes + seconds) or ``"40 moves / 90 min"``."""
        minutes = f"{self.initial_s / 60:g}"
        if self.moves_per_period:
            base = f"{self.moves_per_period} moves / {minutes} min"
            return base + (f" +{self.increment_s} s" if self.increment_s else "")
        return f"{minutes}+{self.increment_s}"


@dataclass(frozen=True, slots=True)
class EngineSettings:
    """How the opponent searches. Exactly one limit applies, selected by ``mode``."""

    mode: SearchMode = SearchMode.DEPTH
    depth: int = 6
    movetime_ms: int = 2000
    nodes: int = 30_000
    hash_mb: int = 32
    move_overhead_ms: int = 30
    time_control: TimeControl = TimeControl()
    # Search feature switches for the opponent only (Settings > Advanced). The analysis engine
    # always uses the defaults, so ratings do not depend on this experiment.
    features: SearchConfig = field(default_factory=SearchConfig)

    def __post_init__(self) -> None:
        if not 1 <= self.depth <= DEPTH_MAX:
            raise ValueError(f"depth must be 1..{DEPTH_MAX}")
        if not 50 <= self.movetime_ms <= 600_000:
            raise ValueError("move time must be 50 ms .. 10 min")
        if not 100 <= self.nodes <= 100_000_000:
            raise ValueError("node limit must be 100 .. 100,000,000")
        if not HASH_MIN_MB <= self.hash_mb <= HASH_MAX_MB:
            raise ValueError(f"hash must be {HASH_MIN_MB}..{HASH_MAX_MB} MB")
        if not 0 <= self.move_overhead_ms <= OVERHEAD_MAX_MS:
            raise ValueError(f"move overhead must be 0..{OVERHEAD_MAX_MS} ms")

    def limits(self) -> SearchLimits:
        """The fixed per-move limit (not for :attr:`SearchMode.CLOCK`; see
        :meth:`clock_limits`)."""
        if self.mode is SearchMode.DEPTH:
            return SearchLimits(depth=self.depth)
        if self.mode is SearchMode.MOVETIME:
            return SearchLimits(movetime=self.movetime_ms)
        if self.mode is SearchMode.NODES:
            return SearchLimits(nodes=self.nodes)
        raise ValueError("clock games need clock_limits()")

    def clock_limits(self, white_ms: int, black_ms: int, movestogo: int | None) -> SearchLimits:
        increment = self.time_control.increment_s * 1000
        return SearchLimits(
            wtime=max(white_ms, 1),
            btime=max(black_ms, 1),
            winc=increment,
            binc=increment,
            movestogo=movestogo,
        )

    @property
    def uses_clock(self) -> bool:
        return self.mode is SearchMode.CLOCK

    def describe(self) -> str:
        """Short human description, e.g. ``"Depth 5"`` or ``"2.0 s / move"``."""
        if self.mode is SearchMode.DEPTH:
            return f"Depth {self.depth}"
        if self.mode is SearchMode.MOVETIME:
            return f"{self.movetime_ms / 1000:g} s / move"
        if self.mode is SearchMode.NODES:
            return f"{self.nodes:,} nodes"
        return f"Clock {self.time_control.describe()}"

    def with_limits(self, limits: SearchLimits) -> EngineSettings:
        """Settings using ``limits`` (from ``ferz gui --depth/--movetime/--nodes``)."""
        if limits.depth is not None:
            return replace(self, mode=SearchMode.DEPTH, depth=limits.depth)
        if limits.movetime is not None:
            return replace(self, mode=SearchMode.MOVETIME, movetime_ms=limits.movetime)
        if limits.nodes is not None:
            return replace(self, mode=SearchMode.NODES, nodes=limits.nodes)
        return self


ANALYSIS_DEPTH_MIN: Final = 2
ANALYSIS_DEPTH_MAX: Final = 12
ANALYSIS_HASH_MB: Final = 16


@dataclass(frozen=True, slots=True)
class AnalysisSettings:
    """Move-quality analysis (separate from the opponent's search budget).

    The default depth 6 costs about 0.4 s per move on the development machine (measured in
    docs/BENCHMARKS.md) and matches the Standard preset, whose results are then reused.
    """

    enabled: bool = True
    depth: int = 6
    both_sides: bool = True  # False: only the human's moves
    show_eval_bar: bool = True
    show_ratings: bool = True  # badges in the move list, on the board and the review panel

    def __post_init__(self) -> None:
        if not ANALYSIS_DEPTH_MIN <= self.depth <= ANALYSIS_DEPTH_MAX:
            raise ValueError(f"analysis depth must be {ANALYSIS_DEPTH_MIN}..{ANALYSIS_DEPTH_MAX}")


@dataclass(frozen=True, slots=True)
class GameSetup:
    """What the New Game dialog produces. ``human_color`` None means a random colour."""

    human_color: int | None = 0
    fen: str | None = None


# Convenience presets for the New Game dialog. They only set a search limit; no strength
# (Elo) is implied. Typical think times are measured in docs/BENCHMARKS.md (GUI section).
PRESETS: Final = {
    "Quick": EngineSettings(mode=SearchMode.DEPTH, depth=3),
    "Standard": EngineSettings(mode=SearchMode.DEPTH, depth=6),
    "Deep": EngineSettings(mode=SearchMode.MOVETIME, movetime_ms=3000),
}


def preset_name(settings: EngineSettings) -> str | None:
    """Name of the preset whose search limit ``settings`` uses, if any."""
    if settings.uses_clock:
        return None
    for name, preset in PRESETS.items():
        if preset.limits() == settings.limits():
            return name
    return None


class Orientation(enum.Enum):
    PLAYER = "player"  # your colour at the bottom
    WHITE = "white"  # White at the bottom, whatever you play


BOARD_THEME_KEYS: Final = ("meadow", "walnut", "slate")  # keys of theme.BOARD_THEMES


class MoveAnimation(enum.Enum):
    """How pieces travel to their new squares. OFF also suits anyone who prefers no motion."""

    OFF = "off"
    FAST = "fast"
    NORMAL = "normal"
    SLOW = "slow"

    @property
    def duration_ms(self) -> int:
        return _ANIMATION_MS[self]


_ANIMATION_MS: Final = {
    MoveAnimation.OFF: 0,
    MoveAnimation.FAST: 110,
    MoveAnimation.NORMAL: 180,
    MoveAnimation.SLOW: 300,
}


@dataclass(frozen=True, slots=True)
class AppearanceSettings:
    board_theme: str = "meadow"
    show_coordinates: bool = True
    show_legal_moves: bool = True
    highlight_last_move: bool = True
    highlight_check: bool = True
    orientation: Orientation = Orientation.PLAYER
    move_animation: MoveAnimation = MoveAnimation.NORMAL
    sound_enabled: bool = True
    sound_volume: int = 70  # percent

    def __post_init__(self) -> None:
        if self.board_theme not in BOARD_THEME_KEYS:
            raise ValueError(f"unknown board theme {self.board_theme!r}")
        if not 0 <= self.sound_volume <= 100:
            raise ValueError("sound volume must be 0..100")

    def flipped_for(self, human_color: int) -> bool:
        """Initial orientation of a new game (Black at the bottom?)."""
        return self.orientation is Orientation.PLAYER and human_color != WHITE


@dataclass(frozen=True, slots=True)
class Preferences:
    """Everything saved between launches. The current game itself is not saved."""

    appearance: AppearanceSettings = AppearanceSettings()
    engine: EngineSettings = EngineSettings()
    analysis: AnalysisSettings = AnalysisSettings()
