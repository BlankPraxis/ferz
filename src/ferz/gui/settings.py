"""Application settings: typed, validated, immutable (pure Python; persistence in Phase 14)."""

from __future__ import annotations

import enum
from dataclasses import dataclass, replace
from typing import Final

from ferz.search.limits import SearchLimits

HASH_MIN_MB: Final = 1
HASH_MAX_MB: Final = 4096  # the UCI option's range; the dialog warns above HASH_WARN_MB
HASH_WARN_MB: Final = 512
OVERHEAD_MAX_MS: Final = 5000
DEPTH_MAX: Final = 30


class SearchMode(enum.Enum):
    DEPTH = "depth"
    MOVETIME = "movetime"
    NODES = "nodes"


@dataclass(frozen=True, slots=True)
class EngineSettings:
    """How the opponent searches. Exactly one limit applies, selected by ``mode``."""

    mode: SearchMode = SearchMode.DEPTH
    depth: int = 6
    movetime_ms: int = 2000
    nodes: int = 30_000
    hash_mb: int = 32
    move_overhead_ms: int = 30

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
        if self.mode is SearchMode.DEPTH:
            return SearchLimits(depth=self.depth)
        if self.mode is SearchMode.MOVETIME:
            return SearchLimits(movetime=self.movetime_ms)
        return SearchLimits(nodes=self.nodes)

    def describe(self) -> str:
        """Short human description, e.g. ``"Depth 5"`` or ``"2.0 s / move"``."""
        if self.mode is SearchMode.DEPTH:
            return f"Depth {self.depth}"
        if self.mode is SearchMode.MOVETIME:
            return f"{self.movetime_ms / 1000:g} s / move"
        return f"{self.nodes:,} nodes"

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
    for name, preset in PRESETS.items():
        if preset.limits() == settings.limits():
            return name
    return None
