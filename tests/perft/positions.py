"""Reference perft positions.

Node counts are the published values from the Chess Programming Wiki "Perft Results" page and
the well-known TalkChess special-case suite. Every count here has been reproduced by ferz and
the shallow ones were also cross-checked with python-chess when the fixtures were added.

Each entry: (name, fen, {depth: nodes}). The fast suite uses depths whose count is
<= ~250k nodes; deeper depths run under ``pytest -m slow``.
"""

from __future__ import annotations

from typing import Final

PERFT_POSITIONS: Final[list[tuple[str, str, dict[int, int]]]] = [
    (
        "startpos",
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        {1: 20, 2: 400, 3: 8902, 4: 197281, 5: 4865609, 6: 119060324},
    ),
    (
        "kiwipete",
        "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
        {1: 48, 2: 2039, 3: 97862, 4: 4085603},
    ),
    (
        "cpw-position-3",
        "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
        {1: 14, 2: 191, 3: 2812, 4: 43238, 5: 674624, 6: 11030083},
    ),
    (
        "cpw-position-4",
        "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
        {1: 6, 2: 264, 3: 9467, 4: 422333, 5: 15833292},
    ),
    (
        "cpw-position-4-mirrored",
        "r2q1rk1/pP1p2pp/Q4n2/bbp1p3/Np6/1B3NBn/pPPP1PPP/R3K2R b KQ - 0 1",
        {1: 6, 2: 264, 3: 9467, 4: 422333},
    ),
    (
        "cpw-position-5",
        "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8",
        {1: 44, 2: 1486, 3: 62379, 4: 2103487},
    ),
    (
        "cpw-position-6",
        "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
        {1: 46, 2: 2079, 3: 89890, 4: 3894594},
    ),
    ("illegal-ep-1", "3k4/3p4/8/K1P4r/8/8/8/8 b - - 0 1", {6: 1134888}),
    ("illegal-ep-2", "8/8/4k3/8/2p5/8/B2P2K1/8 w - - 0 1", {6: 1015133}),
    ("ep-capture-checks-opponent", "8/8/1k6/2b5/2pP4/8/5K2/8 b - d3 0 1", {6: 1440467}),
    ("short-castle-gives-check", "5k2/8/8/8/8/8/8/4K2R w K - 0 1", {6: 661072}),
    ("long-castle-gives-check", "3k4/8/8/8/8/8/8/R3K3 w Q - 0 1", {6: 803711}),
    ("castle-rights", "r3k2r/1b4bq/8/8/8/8/7B/R3K2R w KQkq - 0 1", {4: 1274206}),
    ("castling-prevented", "r3k2r/8/3Q4/8/8/5q2/8/R3K2R b KQkq - 0 1", {4: 1720476}),
    ("promote-out-of-check", "2K2r2/4P3/8/8/8/8/8/3k4 w - - 0 1", {6: 3821001}),
    ("discovered-check", "8/8/1P2K3/8/2n5/1q6/8/5k2 b - - 0 1", {5: 1004658}),
    ("promote-to-give-check", "4k3/1P6/8/8/8/8/K7/8 w - - 0 1", {6: 217342}),
    ("underpromote-to-check", "8/P1k5/K7/8/8/8/8/8 w - - 0 1", {6: 92683}),
    ("self-stalemate", "K1k5/8/P7/8/8/8/8/8 w - - 0 1", {6: 2217}),
    ("stalemate-and-checkmate-1", "8/k1P5/8/1K6/8/8/8/8 w - - 0 1", {7: 567584}),
    ("stalemate-and-checkmate-2", "8/8/2k5/5q2/5n2/8/5K2/8 b - - 0 1", {4: 23527}),
]
