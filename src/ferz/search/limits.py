"""Search limits, results and time allocation.

Time policy (``allocate_time``) is kept separate from the search: the searcher only receives two
deadlines, *soft* (do not start another iteration after it) and *hard* (abort immediately).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ferz.core.constants import WHITE


@dataclass(frozen=True, slots=True)
class SearchLimits:
    """What bounds a search. Any combination may be given; the first limit reached stops it.

    With no limits at all the search runs until depth ``MAX_DEPTH`` or until stopped
    (equivalent to ``infinite=True``). Times are in milliseconds.
    """

    depth: int | None = None
    nodes: int | None = None
    movetime: int | None = None
    wtime: int | None = None
    btime: int | None = None
    winc: int = 0
    binc: int = 0
    movestogo: int | None = None
    mate: int | None = None
    infinite: bool = False

    def __post_init__(self) -> None:
        for name in ("depth", "nodes", "movetime", "movestogo", "mate"):
            value = getattr(self, name)
            if value is not None and value < 1:
                raise ValueError(f"{name} must be positive, got {value}")
        if self.winc < 0 or self.binc < 0:
            raise ValueError("increments must be non-negative")


@dataclass(frozen=True, slots=True)
class TimeBudget:
    """Soft and hard limits in seconds (``None`` = unlimited)."""

    soft: float | None
    hard: float | None


def allocate_time(limits: SearchLimits, side: int, move_overhead_ms: int = 30) -> TimeBudget:
    """Translate UCI clock information into soft/hard search deadlines (seconds).

    * ``movetime``: search for exactly that long (minus overhead): soft == hard.
    * clock: the target is ``remaining / moves_to_go + 3/4 * increment`` (moves_to_go defaults
      to 30). No new iteration is started after 60 % of the target (soft); a running iteration
      is aborted at 3x the target (hard). Neither may exceed 40 % of the remaining time.
      Negative clock values (sent by some GUIs after a flag) are treated as zero.
    * ``infinite``: no time limits (``stop`` ends the search).
    """
    if limits.infinite:
        return TimeBudget(None, None)
    soft: float | None = None
    hard: float | None = None
    if limits.movetime is not None:
        soft = hard = max(limits.movetime - move_overhead_ms, 1) / 1000
    remaining = limits.wtime if side == WHITE else limits.btime
    if remaining is not None:
        increment = limits.winc if side == WHITE else limits.binc
        moves_to_go = min(limits.movestogo, 40) if limits.movestogo else 30
        usable = max(remaining - move_overhead_ms, 1)
        cap = usable * 0.4
        if moves_to_go == 1:  # last move before the time control: use most of it
            cap = usable * 0.8
        target = min(usable / moves_to_go + 0.75 * increment, cap)
        clock_soft = max(target * 0.6, 1) / 1000
        clock_hard = max(min(target * 3, cap), 1) / 1000
        soft = clock_soft if soft is None else min(soft, clock_soft)
        hard = clock_hard if hard is None else min(hard, clock_hard)
    return TimeBudget(soft, hard)


@dataclass(frozen=True, slots=True)
class SearchInfo:
    """Progress report emitted after each completed iteration."""

    depth: int
    seldepth: int
    score: int  # centipawns from the side to move's perspective
    mate: int | None  # moves to mate (negative: getting mated), or None
    nodes: int
    time: float  # seconds
    nps: int
    hashfull: int  # permille
    pv: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class SearchResult:
    """Final outcome of a search.

    ``best_move`` is ``None`` only when the root position has no legal moves (checkmate or
    stalemate). ``score`` is relative to the side to move; ``mate`` is the number of moves until
    mate (negative when the side to move is getting mated).
    """

    best_move: str | None
    score: int
    mate: int | None
    depth: int
    seldepth: int
    principal_variation: list[str]
    nodes: int
    time: float
    nps: int
    stopped: bool = False

    @property
    def ponder_move(self) -> str | None:
        return self.principal_variation[1] if len(self.principal_variation) > 1 else None
