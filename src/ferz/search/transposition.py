"""Bounded transposition table.

Storage is two parallel, preallocated Python lists indexed by ``key & mask``:

* ``_keys[i]``: the full 64-bit Zobrist key (used to verify a hit);
* ``_data[i]``: one packed int: ``move | bound << 17 | depth << 19 | generation << 27 |
  (score + SCORE_OFFSET) << 35``.

Packing keeps each entry to roughly two Python int objects plus two list slots. Measured
memory cost is documented in ``docs/BENCHMARKS.md``; the entry count for a given ``Hash`` size
uses ``BYTES_PER_ENTRY`` as a conservative estimate, so the table never grows past its budget.

Replacement: an existing entry for a *different* position is overwritten when it belongs to an
older search (generation), or the new entry is at least as deep, or the new bound is exact.
An entry for the *same* position is overwritten unless it is deeper and the new one is not
exact (keeping its move if the new store has none).

Mate scores are stored relative to the node (distance from the node, not from the root) — see
``score_to_tt`` / ``score_from_tt``.
"""

from __future__ import annotations

from typing import Final

BOUND_NONE: Final = 0
BOUND_UPPER: Final = 1  # fail-low: true score <= stored score
BOUND_LOWER: Final = 2  # fail-high: true score >= stored score
BOUND_EXACT: Final = 3

SCORE_OFFSET: Final = 1 << 15
BYTES_PER_ENTRY: Final = 96
"""Conservative estimate of the memory used per entry (two 8-byte list slots, a 64-bit key int
of ~36 bytes and a packed data int of ~36 bytes, rounded up)."""

MAX_HASH_MB: Final = 4096


def score_to_tt(score: int, ply: int, mate_bound: int) -> int:
    if score >= mate_bound:
        return score + ply
    if score <= -mate_bound:
        return score - ply
    return score


def score_from_tt(score: int, ply: int, mate_bound: int) -> int:
    if score >= mate_bound:
        return score - ply
    if score <= -mate_bound:
        return score + ply
    return score


class TranspositionTable:
    def __init__(self, size_mb: int = 16) -> None:
        self.generation = 0
        self.resize(size_mb)

    def resize(self, size_mb: int) -> None:
        if not 1 <= size_mb <= MAX_HASH_MB:
            raise ValueError(f"hash size must be between 1 and {MAX_HASH_MB} MB")
        entries = size_mb * 1024 * 1024 // BYTES_PER_ENTRY
        # Round down to a power of two so the index is a cheap mask.
        self.size = 1 << (entries.bit_length() - 1)
        self.mask = self.size - 1
        self.size_mb = size_mb
        self._keys: list[int] = [0] * self.size
        self._data: list[int] = [0] * self.size

    def clear(self) -> None:
        self._keys = [0] * self.size
        self._data = [0] * self.size
        self.generation = 0

    def new_search(self) -> None:
        self.generation = (self.generation + 1) & 0xFF

    def probe(self, key: int) -> int | None:
        """Return the packed data for ``key`` or ``None``. Unpack with the helpers below."""
        i = key & self.mask
        if self._keys[i] == key:
            return self._data[i]
        return None

    def store(self, key: int, depth: int, bound: int, score: int, move: int) -> None:
        i = key & self.mask
        old_key = self._keys[i]
        old = self._data[i]
        if old:
            old_depth = (old >> 19) & 0xFF
            if old_key == key:
                if depth < old_depth and bound != BOUND_EXACT:
                    return
                if not move:
                    move = old & 0x1FFFF
            elif (
                (old >> 27) & 0xFF == self.generation and depth < old_depth and bound != BOUND_EXACT
            ):
                return
        self._keys[i] = key
        self._data[i] = (
            move
            | bound << 17
            | (depth if depth > 0 else 0) << 19
            | self.generation << 27
            | (score + SCORE_OFFSET) << 35
        )

    def hashfull(self) -> int:
        """Permille of the first 1000 slots used by the current search generation."""
        sample = min(1000, self.size)
        gen = self.generation
        used = sum(1 for d in self._data[:sample] if d and (d >> 27) & 0xFF == gen)
        return used * 1000 // sample


def tt_move(data: int) -> int:
    return data & 0x1FFFF


def tt_bound(data: int) -> int:
    return (data >> 17) & 3


def tt_depth(data: int) -> int:
    return (data >> 19) & 0xFF


def tt_score(data: int) -> int:
    return (data >> 35) - SCORE_OFFSET
