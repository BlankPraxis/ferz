"""Which pieces slide where when the board changes (pure Python; no Qt).

The board widget animates the difference between the position it shows and the next one. It
does not know *why* the position changed (a move, an undo, a step through the history), so the
plan is made from the two piece arrays alone: every square that gains a piece is paired with a
square that lost the same piece. ``hint`` (the move just played, if any) settles ambiguities,
such as two knights that could both have reached the square, and promotions, where the piece
that arrives is not the piece that left.

Changes that are not a small number of moves (a new game from a far-off position, a jump to
the start of a long game) get no plan: the widget then simply shows the new position. A piece
that arrives from nowhere (a capture being undone) has no slide: it is simply there, revealed
as the capturing piece slides away. A piece that leaves to nowhere (a pawn taken en passant)
disappears at once.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

MAX_MOTIONS = 4  # castling twice (two plies undone at once) is the largest real change


@dataclass(frozen=True, slots=True)
class Motion:
    """``piece`` (as it looked on ``origin``: a promoting pawn travels as a pawn) slides to
    ``target``.

    ``captured`` is the piece that stood on ``target`` before (0 if none); it is shown fading
    out under the arriving piece.
    """

    piece: int
    origin: int
    target: int
    captured: int = 0


def plan_motions(
    before: Sequence[int], after: Sequence[int], hint: tuple[int, int] | None = None
) -> tuple[Motion, ...] | None:
    """Slides that turn ``before`` into ``after``; ``()`` if nothing moves, None if unclear."""
    gained = [s for s in range(64) if after[s] and after[s] != before[s]]
    lost = [s for s in range(64) if before[s] and before[s] != after[s]]
    if not gained:
        return ()
    if len(gained) > MAX_MOTIONS:
        return None
    unused = set(lost)
    pairs: dict[int, int] = {}  # target -> origin

    def take(target: int, origin: int) -> None:
        pairs[target] = origin
        unused.discard(origin)

    # The hinted move first: it may be a promotion, whose piece changes on the way.
    if hint is not None:
        origin, target = hint
        if target in gained and origin in unused and _same_colour(before[origin], after[target]):
            take(target, origin)
    # Then every arrival that only one departure explains, repeatedly; then ambiguous ones,
    # pairing the nearest departure so that two identical pieces do not cross.
    pending = [t for t in gained if t not in pairs]
    while pending:
        progress = False
        for target in list(pending):
            options = [o for o in unused if before[o] == after[target]]
            if len(options) == 1:
                take(target, options[0])
                pending.remove(target)
                progress = True
        if progress:
            continue
        target = pending.pop(0)
        options = [o for o in unused if before[o] == after[target]]
        if not options:
            # A promotion seen without a hint, or one undone (a queen becomes a pawn again):
            # accept a single departure of the same colour from the neighbouring rank.
            options = [
                o
                for o in unused
                if _same_colour(before[o], after[target]) and abs((o >> 3) - (target >> 3)) == 1
            ]
            if len(options) != 1:
                continue  # nothing left it: a piece coming back after an undone capture
        take(target, min(options, key=lambda o: _distance(o, target)))
    return tuple(
        Motion(before[origin], origin, target, before[target])
        for target, origin in sorted(pairs.items(), key=lambda item: item[1])
    )


def _same_colour(a: int, b: int) -> bool:
    return bool(a) and bool(b) and (a >> 3) == (b >> 3)


def _distance(a: int, b: int) -> int:
    return max(abs((a & 7) - (b & 7)), abs((a >> 3) - (b >> 3)))
