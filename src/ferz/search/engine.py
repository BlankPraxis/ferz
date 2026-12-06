"""High-level engine facade: owns the transposition table and runs searches."""

from __future__ import annotations

import threading

from ferz.core.position import Position
from ferz.evaluation.evaluator import evaluate
from ferz.search.limits import SearchLimits, SearchResult, allocate_time
from ferz.search.search import InfoCallback, SearchConfig, Searcher

DEFAULT_LIMITS = SearchLimits(depth=5)


class Engine:
    """A reusable chess engine.

    The transposition table and move-ordering statistics persist across searches (call
    ``new_game`` between unrelated games). Searches never modify the ``Position`` passed in.
    ``search`` may be called from any thread, but only one search runs at a time per engine.
    """

    def __init__(
        self,
        *,
        hash_mb: int = 16,
        move_overhead_ms: int = 30,
        config: SearchConfig | None = None,
    ) -> None:
        if move_overhead_ms < 0:
            raise ValueError("move_overhead_ms must be non-negative")
        self._searcher = Searcher(config=config)
        self._searcher.tt.resize(hash_mb)
        self.move_overhead_ms = move_overhead_ms
        self._lock = threading.Lock()

    @property
    def hash_mb(self) -> int:
        return self._searcher.tt.size_mb

    def set_hash_size(self, size_mb: int) -> None:
        """Resize (and clear) the transposition table."""
        with self._lock:
            self._searcher.tt.resize(size_mb)

    @property
    def config(self) -> SearchConfig:
        """The search feature switches in use."""
        return self._searcher.config

    def set_config(self, config: SearchConfig) -> None:
        """Use ``config`` from the next search on (waits for a running search to finish)."""
        with self._lock:
            self._searcher.config = config

    def clear_hash(self) -> None:
        with self._lock:
            self._searcher.tt.clear()

    def new_game(self) -> None:
        """Forget everything learned from previous searches."""
        with self._lock:
            self._searcher.tt.clear()
            self._searcher.clear_heuristics()

    def evaluate(self, position: Position) -> int:
        """Static evaluation in centipawns from the side to move's point of view."""
        return evaluate(position)

    def search(
        self,
        position: Position,
        limits: SearchLimits | None = None,
        *,
        on_info: InfoCallback | None = None,
        stop_event: threading.Event | None = None,
    ) -> SearchResult:
        """Search ``position`` and return the best move found.

        ``limits`` defaults to ``SearchLimits(depth=5)``. A search with no limit at all
        (``SearchLimits()`` or ``infinite=True``) runs until ``stop_event`` is set.
        ``on_info`` is called after every completed iteration.
        """
        limits = limits if limits is not None else DEFAULT_LIMITS
        budget = allocate_time(limits, position.side, self.move_overhead_ms)
        with self._lock:
            return self._searcher.run(position, limits, budget, stop_event, on_info)
