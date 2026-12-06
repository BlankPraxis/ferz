# Architectural decisions

Each entry: decision, alternatives, rationale, tradeoffs. Trivial choices are not recorded.

## D1. Project name: `ferz`
The ferz is the medieval predecessor of the queen. Short, lower-case, valid as an import name
and a console command. PyPI returned 404 for `ferz` on 2026-12-05 (unregistered at that time;
re-check before any publication).

## D2. Build backend: Hatchling, `src` layout, zero runtime dependencies
- Alternatives: setuptools, flit, poetry-core.
- Hatchling is standards-based (PEP 517/621/639), needs no `setup.py`, and reads the version
  from `src/ferz/__init__.py`. The `src` layout guarantees tests run against the installed
  package rather than the working tree by accident.
- Development tools live in the `dev` optional-dependency extra so `pip install -e ".[dev]"` works.

## D3. Board representation: hybrid bitboards + mailbox
- State: 15-entry list of piece bitboards indexed by piece code, 2 colour occupancy bitboards,
  and a 64-entry mailbox list (`board[sq] -> piece`).
- Alternatives: pure mailbox (0x88 / 10x12, as in Sunfish), pure bitboards, piece lists.
- Rationale: in CPython, the cost is dominated by interpreted bytecode count, not by machine
  instructions. Bitboards let us generate pawn moves in bulk (one shift for all pawns), test
  attacks with a handful of AND operations, and compute pins/checks cheaply. The mailbox gives
  O(1) "what is on this square" (captures, move ordering, unmake) without scanning 12 bitboards.
- Tradeoff: two structures to keep in sync; make/unmake must update both. Guarded by
  `Position.check_consistency()` and make/unmake round-trip tests.

## D4. Slider attacks: precomputed per-square dictionaries keyed by masked occupancy
- Bishops: one dict per square keyed by `occ & bishop_mask[sq]` (relevant-occupancy mask,
  edges excluded) — 5,248 entries in total.
- Rooks: split into rank and file lookups (two dicts per square, ≤64 entries each), because a
  full rook table would be 102,400 entries and noticeably slow down import.
- Alternatives: magic bitboards (needs 64-bit wrapping multiply — awkward and slow with
  arbitrary-precision ints), ray loops (many bytecodes per call), kogge-stone fills.
- Rationale: one AND + one dict lookup is about as cheap as an operation gets in Python.
- Tradeoff: ~0.1 s table construction at import; memory a few MB.

## D5. Moves are encoded as plain ints
`from | to << 6 | promotion << 12 | flag << 15`, flags: normal, double push, castle, en passant.
Captures are not encoded; they are read from the mailbox (`board[to] != EMPTY` or EP flag).
- Alternatives: dataclass / NamedTuple moves (allocation + attribute access cost on every node).
- Ints are hashable, compact, comparable, and free to create. The public API converts to UCI
  strings at the boundary.

## D6. Legal move generation: pin/check-aware generator, with a slow reference generator
The production generator computes checkers and pinned pieces once per node and produces only
legal moves (king moves and en passant are verified with an explicit attack test). A naive
"pseudo-legal + make/is-attacked/unmake" generator is kept in the test-suite as an oracle, in
addition to python-chess.
- Rationale: make/unmake filtering would multiply the cost of every node by ~3 in Python.
  Correctness is established by perft on reference positions and randomized differential tests
  against both oracles.

## D7. En passant: FEN field kept verbatim, hash only when a legal capture exists
`Position.ep_square` is set after every double pawn push (standard FEN semantics), so FEN
round-trips exactly. The Zobrist key includes the en-passant file only when an en-passant capture
is actually legal, so positions that are identical under FIDE repetition rules hash equally.

## D8. Scores relative to the side to move; incremental material + PST
Evaluation returns centipawns from the side-to-move perspective (negamax convention).
Material and piece-square terms (middlegame and endgame) plus the game phase are maintained
incrementally in `make`/`unmake` (White-relative internally), so evaluation only has to compute
the non-additive terms (pawn structure, mobility, king safety). The PST data module
`ferz.evaluation.psqt` is therefore imported by `ferz.core.position`; it has no imports of its own
from the package so there is no cycle.

## D9. Concurrency model for UCI
The main thread reads stdin; each `go` starts a daemon worker thread that searches a *copy* of the
current position. Cancellation is a `threading.Event` polled by the search about every 5 ms (the node interval adapts to the search speed).
Output goes through a single locked writer that flushes after every line. A worker emits
`bestmove` exactly once; a new `go`/`position`/`ucinewgame`/`quit` first stops and joins the
previous worker, so stale results can never interleave with a new search.
- Alternatives: multiprocessing (heavy, pickling, TT not shareable cheaply), asyncio (search is
  CPU-bound and would block the loop).
- With the GIL the reader thread still gets scheduled (default 5 ms switch interval) while it
  blocks in `readline`, so `stop`/`isready` stay responsive.

## D10. Static-evaluation cache in the searcher
A dict keyed by the Zobrist hash, cleared wholesale at 65,536 entries.
- Alternatives: fixed-size array indexed by `hash & mask` (needs key verification, more code);
  storing the static eval in the transposition table (the TT is keyed and replaced by search
  needs, so evals would be evicted unpredictably).
- Rationale: a dict lookup costs ~50 ns against ~30 µs for an evaluation; measured hit rate
  33 % at depth 7. Wholesale clearing is crude but bounded and branch-free.
- Tradeoff: a ~7 MB memory ceiling; the cache is tied to one evaluator (cleared by `new_game`).

## D11. Adaptive cancellation checks
The searcher consults the clock and the stop event when the node counter reaches a threshold;
the next threshold is chosen from the measured speed so checks happen roughly every 5 ms
(between 8 and 1,024 nodes). A fixed 1,024-node interval overran `movetime` by hundreds of
milliseconds on slow or heavily loaded machines (regression test
`tests/regression/test_regressions.py::test_deadline_is_respected_by_slow_searches`).

## D12. Evidence policy for search/eval features
Features are kept when they (a) pass the tactical suite and (b) do not lose measurably in
self-play. With pure-Python speed, games at practical test time controls reach only depth
3–6, and 80–160-game matches have ±60–100 Elo error bars. Pruning features whose matches are
inconclusive are kept because they reduce node counts by large, deterministic factors
(`docs/BENCHMARKS.md` §3) and because their benefit is known to grow with depth; this is
recorded as a limitation rather than a demonstrated gain.
