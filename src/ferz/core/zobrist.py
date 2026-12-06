"""Zobrist hashing keys.

Keys are generated from a fixed seed so hashes are reproducible across runs and platforms.
A position key is the XOR of:

* ``PIECE_KEYS[piece][sq]`` for every piece on the board;
* ``SIDE_KEY`` when Black is to move;
* ``CASTLING_KEYS[rights]`` for the 4-bit castling-rights mask (index 0 is 0);
* ``EP_KEYS[file]`` only when an en-passant capture is *legal* for the side to move
  (see ``docs/DECISIONS.md`` D7).
"""

from __future__ import annotations

import random
from typing import Final

from ferz.core.constants import PIECE_CODE_LIMIT, PIECES

_SEED: Final = 0x5F3759DF_C0FFEE


def _generate() -> tuple[list[list[int]], int, list[int], list[int]]:
    rng = random.Random(_SEED)
    piece_keys = [[0] * 64 for _ in range(PIECE_CODE_LIMIT)]
    for piece in PIECES:
        piece_keys[piece] = [rng.getrandbits(64) for _ in range(64)]
    side_key = rng.getrandbits(64)
    right_keys = [rng.getrandbits(64) for _ in range(4)]
    castling_keys = []
    for mask in range(16):
        key = 0
        for bit in range(4):
            if mask >> bit & 1:
                key ^= right_keys[bit]
        castling_keys.append(key)
    ep_keys = [rng.getrandbits(64) for _ in range(8)]
    return piece_keys, side_key, castling_keys, ep_keys


_KEYS = _generate()
PIECE_KEYS: Final = _KEYS[0]
SIDE_KEY: Final = _KEYS[1]
CASTLING_KEYS: Final = _KEYS[2]
EP_KEYS: Final = _KEYS[3]
