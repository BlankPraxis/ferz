# Architecture

## Layers
```
ferz.cli ──────────────┐
ferz.protocols.uci ────┼──> ferz.search.engine ──> ferz.search.search ──> ferz.evaluation.evaluator
ferz (public API) ─────┘          │                     │   │                     │
                                  │                     │   └─> ordering, transposition
                                  └─> time_management   └──────────────> ferz.core.position
                                                                              │
                                          ferz.core: constants, bitboard, attacks, move,
                                          zobrist, fen, movegen, perft  (+ evaluation.psqt data)
```
Dependencies point downwards only. `ferz.core` knows nothing about search, UCI or the CLI.

## Board representation (`ferz.core.position.Position`)
| Field | Type | Meaning |
|---|---|---|
| `board` | `list[int]` (64) | mailbox: piece code per square, 0 = empty |
| `bb` | `list[int]` (15) | bitboard per piece code (index = piece code; unused slots stay 0) |
| `occ` | `list[int]` (2) | occupancy per colour |
| `side` | `int` | side to move (0 white, 1 black) |
| `castling` | `int` | bitmask WK=1, WQ=2, BK=4, BQ=8 |
| `ep_square` | `int` | FEN en-passant target or `NO_SQUARE` (-1) |
| `halfmove`, `fullmove` | `int` | FEN counters |
| `hash` | `int` | 64-bit Zobrist key (incremental) |
| `mg`, `eg`, `phase` | `int` | incremental material+PST (White-relative) and game phase |
| `history` | `list[int]` | Zobrist keys of all earlier positions (for repetition) |
| `_undo` | `list[tuple]` | undo records for `unmake` |

Square indexing: a1=0 … h1=7, a2=8 … h8=63. File = `sq & 7`, rank = `sq >> 3`.
Piece code: `type | color << 3` with PAWN=1, KNIGHT=2, BISHOP=3, ROOK=4, QUEEN=5, KING=6.

### Invariants (checked by `Position.validate()` in tests)
1. `board`, `bb` and `occ` describe the same placement; all bitboards fit in 64 bits.
2. Exactly one king per colour.
3. `hash == compute_hash()`, `mg/eg/phase` equal a from-scratch recomputation.
4. `make(m)` followed by `unmake()` restores every field exactly.
5. The side not to move is not in check (for positions reached by legal moves).

## Moves (`ferz.core.move`)
A move is an `int`: bits 0–5 from, 6–11 to, 12–14 promotion piece type, 15–16 flag
(0 normal, 1 double push, 2 castle, 3 en passant). UCI conversion lives in the same module.

## Move generation (`ferz.core.movegen`)
`gen_legal(pos)` returns only legal moves. Per node it computes the checkers of our king and the
pinned pieces with their pin lines; in check the destination set is restricted to the
checker + interposition squares; in double check only king moves are generated. King moves,
castling paths and en passant are verified with explicit attack tests on a modified occupancy.
`gen_noisy(pos)` returns legal captures and queen promotions for quiescence.

## Data flow during search
The searcher owns a private copy of the root position and mutates it with `make`/`unmake`.
Evaluation reads the incremental accumulators plus bitboards. The transposition table is owned by
the `Engine` and persists between searches (cleared on `ucinewgame` / `Clear Hash`).

Further detail on algorithms: `docs/ALGORITHMS.md`.
