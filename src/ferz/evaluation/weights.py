"""Evaluation weights (centipawns), kept in one place for inspection and tuning.

Material values and piece-square tables live in ``psqt.py`` because ``Position`` maintains them
incrementally. Arrays indexed by "rank" use the *relative* rank (0 = own back rank).
These values were chosen by hand for this project and checked with self-play matches
(see ``docs/BENCHMARKS.md``); they have not been machine-tuned.
"""

from __future__ import annotations

from typing import Final

from ferz.core.constants import BISHOP, KNIGHT, QUEEN, ROOK

TEMPO: Final = 10

# Pawn structure.
ISOLATED_MG: Final = 10
ISOLATED_EG: Final = 15
DOUBLED_MG: Final = 10
DOUBLED_EG: Final = 20
CONNECTED_MG: Final = (0, 0, 3, 5, 8, 14, 25, 0)
CONNECTED_EG: Final = (0, 0, 2, 4, 7, 12, 20, 0)
PASSED_MG: Final = (0, 0, 5, 10, 20, 35, 55, 0)
PASSED_EG: Final = (0, 10, 15, 25, 45, 75, 115, 0)
PASSED_FREE_PATH_EG: Final = (0, 0, 5, 10, 20, 35, 60, 0)


def _linear(count: int, centre: int, mg_slope: int, eg_slope: int) -> tuple[tuple[int, ...], ...]:
    """Mobility bonus linear in the number of safe squares, zero at ``centre``."""
    return (
        tuple(mg_slope * (n - centre) for n in range(count + 1)),
        tuple(eg_slope * (n - centre) for n in range(count + 1)),
    )


# Mobility: indexed by number of reachable squares not occupied by own pieces and not
# attacked by enemy pawns.
KNIGHT_MOBILITY_MG, KNIGHT_MOBILITY_EG = _linear(8, 4, 4, 4)
BISHOP_MOBILITY_MG, BISHOP_MOBILITY_EG = _linear(13, 6, 4, 5)
ROOK_MOBILITY_MG, ROOK_MOBILITY_EG = _linear(14, 6, 2, 4)
QUEEN_MOBILITY_MG, QUEEN_MOBILITY_EG = _linear(27, 12, 1, 2)

BISHOP_PAIR_MG: Final = 25
BISHOP_PAIR_EG: Final = 45
ROOK_OPEN_FILE_MG: Final = 25
ROOK_OPEN_FILE_EG: Final = 10
ROOK_SEMI_OPEN_FILE_MG: Final = 12
ROOK_SEMI_OPEN_FILE_EG: Final = 6

# King safety (middlegame only).
# Attack units per attacked king-zone square, by attacking piece type.
KING_ATTACK_WEIGHT: Final = {KNIGHT: 8, BISHOP: 8, ROOK: 12, QUEEN: 20}
# Percentage of the attack units that count, by number of attacking pieces (index 0..7).
KING_ATTACKERS_SCALE: Final = (0, 0, 50, 75, 88, 94, 97, 99)
# Bonus by number of own pawns in the two ranks in front of the king (capped at 3).
KING_SHIELD_MG: Final = (-30, -15, 0, 10)

# Endgame mop-up (lone defending king).
MOPUP_CENTER: Final = 10
MOPUP_PROXIMITY: Final = 4
