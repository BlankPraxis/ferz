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

---

# Phase II: desktop application

## D13. GUI toolkit: PySide6 (Essentials wheel) as an optional extra
`pip install "ferz[gui]"` adds `PySide6-Essentials>=6.8`; plain `pip install ferz` still has
zero runtime dependencies. Tested with PySide6 6.12.1 on Python 3.12.
- Why Qt: the app needs a custom-painted, high-DPI board *and* ordinary desktop widgets
  (menus, dialogs, scrollable tables, spin boxes, shortcuts, layouts). Pygame would mean
  re-implementing every widget; tkinter cannot reach the intended visual polish without
  a lot of custom drawing and has weaker high-DPI support.
- Why the Essentials wheel: it contains QtCore/QtGui/QtWidgets/QtSvg/QtTest, which is all
  ferz uses; the full `PySide6` meta-package also pulls the much larger Addons wheel
  (WebEngine, 3D, …). A user who already has `PySide6` installed satisfies the requirement,
  because `PySide6` depends on `PySide6-Essentials`.
- Licence: PySide6 is LGPLv3 (or commercial). ferz only imports it as a separately installed,
  dynamically loaded library, which is compatible with ferz's MIT licence. A bundled
  standalone executable would carry LGPL obligations (see `docs/GUI_ARCHITECTURE.md`).
- Lazy import: `ferz.cli` imports `ferz.gui.app` only for `ferz gui`; `ferz.gui.app` itself
  imports Qt only inside its functions, so its environment logic is testable without Qt and
  a missing extra produces an install hint (exit code 3) instead of a traceback.

## D14. GUI tests use Qt's own QtTest and small helpers, not pytest-qt
pytest-qt aborts the *whole* pytest run with a usage error when no Qt binding is installed
(its `pytest_configure` calls `set_qt_api`). That would break the core-only development
install and the engine-only CI job. GUI tests therefore live in `tests/gui/`, call
`pytest.importorskip("PySide6")` (reported as skipped without the extra), run on the
`offscreen` platform, and use `QTest` plus `process_events` / `wait_until` helpers from
`tests/gui/conftest.py`.

## D15. WSLg display: point Qt at the WSLg Wayland socket
On this WSL2 machine `WAYLAND_DISPLAY=wayland-0` is set but the socket is in
`/mnt/wslg/runtime-dir`, not in `XDG_RUNTIME_DIR`; Qt's Wayland plugin fails and Qt falls back
to X11, which needs `libxcb-cursor0` (not installed). `ferz.gui.app.prepare_qt_environment`
sets `WAYLAND_DISPLAY` to the absolute socket path for its own process only, and only when the
user has not chosen `QT_QPA_PLATFORM`. No system configuration is modified. Alternative for
users: `sudo apt install libxcb-cursor0` makes the X11 backend work too.

## D16. Original piece artwork generated from code
The twelve piece SVGs are generated by `tools/generate_pieces.py` from one set of outlines,
so both colours stay consistent and the provenance is unambiguous (original work, MIT).
Third-party sets were considered; even freely licensed ones (e.g. GPL or tri-licensed sets)
would add attribution/licence bookkeeping to every distribution, and proprietary sets
(Chess.com's) are off limits. Assets are loaded with `importlib.resources`, never via paths
relative to the working directory.

## D17. One background search thread for all engine work
Every engine call from the GUI (gameplay search, move analysis, hash resize, new game) runs
as a job on a single worker thread (`ferz.gui.runner`). The GUI thread never calls an
`Engine` method directly.
- Why one thread: the search is CPU-bound pure Python. Under the GIL two concurrent searches
  would each run at about half speed, so a second thread would only make the move the player
  is waiting for arrive later. One thread with priorities gives the same total throughput,
  and the gameplay search always gets the whole CPU.
- Why the GUI thread must not touch engines: `Engine` serialises access with a lock, so
  calling e.g. `set_hash_size` on the GUI thread during a search would block the event loop
  until the search finished.
- Two engines with separate state: the opponent engine (user-configured hash) and the analysis
  engine (fixed 16 MB) never share a transposition table, killer or history tables, so review
  searches cannot change what the opponent plays and vice versa.
- Results travel back as Qt signals emitted from the worker; Qt queues them to the GUI thread
  because the receiving object lives there.
- Alternatives: `multiprocessing` (true parallelism, but positions and results must be
  pickled, engine state cannot be shared, and the process start-up cost is high; reconsider
  only if profiling shows the GUI starving); `QThread` subclasses (equivalent, but ties the
  worker to Qt object lifetimes); asyncio (does not move CPU-bound work off the GUI thread).

## D18. GUI painting under the GIL: a cached base layer, not a shorter switch interval
With a search running on the worker thread, every Qt call from Python painting code gives up
the GIL and then waits for it again. CPython's switch interval is 5 ms, so a board repaint
that costs 0.7 ms when idle took 35–40 ms (up to 82 ms) during a search: a convoy effect that
appears only on multi-core machines. Pinned to one core it vanished. Two fixes were measured
(`benchmarks/benchmark_gui.py`, `docs/BENCHMARKS.md` §8):
- **Shorter switch interval** (`sys.setswitchinterval`). 0.5 ms brought a full repaint down
  to about 7 ms, but a depth-6 search with the GUI repainting continuously took 1.2 s
  instead of 0.6–0.7 s. Rejected.
- **Two-layer painting.** The base layer (squares, last move, check, coordinates, pieces) is
  cached in a pixmap and redrawn only when the shown state changes. Selection, hints, drop
  target, badge and the dragged piece are drawn per frame with a few calls. During a search,
  a drag frame takes 0.7 ms median and a select click 0.7 ms. Chosen.
- Full redraws (a new position shown, resizing) still cost about 40 ms during a search, and
  the first paint of the whole window about 0.3 s if a search is already running. Both are
  acceptable for a turn-based game and are documented in BENCHMARKS.
- A separate engine process would remove the contention entirely. It is not needed at these
  numbers (see D17 for its costs).

## D19. Draw policy in the GUI
- **Automatic endings** (always applied): checkmate, stalemate, dead position by material
  (bare kings, single minor piece, same-coloured bishops), the 75-move rule and fivefold
  repetition.
- **Claimable draws:** the fifty-move rule and threefold repetition are claimable, never
  automatic.
  - The human claims them with "Claim draw" on their turn, when the current position
    qualifies.
  - The engine claims one when its search score for the position (its own point of view) is
    ≤ 0, and otherwise plays on.
- **Not implemented:** claims based on the move about to be played (FIDE 9.2.1/9.3.1), draw
  offers and agreement.
- **Timeout:** the opponent of the player who ran out of time wins, unless the opponent has
  insufficient material by ferz's material test (`has_insufficient_material`), in which case
  the game is a draw. This approximates FIDE 6.9, which requires checking that no series of
  legal moves can mate. Positions where mate is possible only through cooperation (for
  example K+N against K+R) are scored as a win.

## D20. Move-quality analysis: root depth D vs child depth D − 1, verified ties, fresh state
- **Method:** root search to depth *D*, child search of the played move to *D − 1*, both in
  the mover's perspective (`ferz/analysis.py`; ALGORITHMS.md). No MultiPV or `searchmoves`
  is needed, so the search was not changed.
- **Alternatives considered:**
  - Searching every legal move's child to *D − 1* gives like-for-like numbers but costs
    one search per legal move (30+ per ply), far too slow at 6–14 k nodes/s.
  - Adding `searchmoves`/MultiPV to the searcher would be a larger change to hot code for
    a GUI feature.
- **Verified ties:** a played move that looks at least as good as the engine's is re-checked
  by searching the engine's move with the same child search. Only then is it Best. This
  avoids treating a negative loss as proof of a better move, and costs one extra search in
  about 9 % of moves at depth 6 (BENCHMARKS §9).
- **Clamp at ±1000 cp** before subtracting, so decided positions do not produce blunders
  from evaluation noise.
- **Fresh engine state per move:** the analysis engine is reset (transposition table,
  history) before each move. The same move in the same game always gets the same rating,
  whatever was analysed before. This costs about 35 % more time per move.

## D21. Analysis scheduling: one job at a time on the shared runner, requeued when preempted
- Analysis jobs use the existing runner thread at ANALYSIS priority (D17). There is no second
  thread or process; two CPU-bound Python searches would only share the GIL.
- **Queue:**
  - At most one analysis job is on the runner at a time.
  - The rest wait in a FIFO queue (max 256) in `AnalysisScheduler`.
  - A gameplay search is therefore never queued behind a batch of analyses.
- **Preemption:**
  - A gameplay submission stops the running analysis (median 2.4 ms).
  - The interrupted request returns to the front of the queue.
  - Reply times with analysis on and off are within noise (BENCHMARKS §9).
- **Stale results:**
  - A request holds its game id and the `MoveRecord` object.
  - Results are applied only if `session.owns(record)` still holds, checked before starting
    and before applying.
  - Undo and new game also stop the running job.
  - Results apply to the specific move, never by ply number.
- **Budget reuse:** the opponent's search result is reused as the root search only for the
  identical budget (fixed depth equal to the analysis depth, completed).

## D22. Preferences: validated JSON in a per-user QSettings INI file
- **Format:** one JSON document with a schema version, not one `QSettings` key per value.
  - It is human-readable.
  - The same code is testable without Qt (`gui/preferences.py`).
  - Migrations have one place to happen.
- **INI format, not native:** the same kind of file on every platform (no Windows registry),
  easy to inspect or delete, and the tests can redirect it.
- **Validation:** per field, using the dataclasses' own validation. One bad value resets only
  itself. No pickle, `eval` or arbitrary object construction: only known fields of known
  dataclasses with plain JSON values.
- **Search features (`SearchConfig`)** are exposed under Settings > Advanced, marked
  experimental. They change only the opponent, through a new public
  `Engine.set_config()` (applied under the engine lock, between searches; tested). Move
  ratings always use all features, so they stay comparable.
- **Not exposed:** UCI `mate` limit and infinite search (no meaningful use in a game against
  the engine), piece themes (one original set). Piece animation was added in Phase 15 (D24),
  sounds afterwards (D25).

## D23. Game clocks: monotonic, deferred changes, no refunds on undo
- **Time source:** `time.monotonic` in `GameClock`, injectable for tests, so it does not depend
  on frame or timer counts. Flag checks run every 50 ms, so a flag fall is noticed within
  about 50 ms (plus event-loop latency).
- **Changing the clock mid-game** would change the game being played, so it waits for the
  next game. Before the first move it applies at once.
- **Undo** restores the clocks to the moment the earliest taken-back move was made. Thinking
  time already spent is not refunded; the opponent's time for the taken-back reply is.
- **Timeout adjudication** uses ferz's insufficient-material test (D19): a timeout against a
  side that cannot mate by material is a draw. Positions where mate is only possible through
  cooperation are scored as a win, unlike FIDE 6.9.
- **Not implemented:** delay (Bronstein/US) time controls, separate time controls per player,
  pausing.

## D24. Piece animation: diff-based slides, and engine work waits for them
- **What slides:** the board widget plans the slides from the difference between the
  position it shows and the next one (`gui/motion.py`, no Qt). It does not need to know
  whether the change was a move, an undo or a step through the history.
  - Castling moves both pieces. A promoting pawn travels as a pawn. A captured piece fades
    out under the arriving piece.
  - The move just played resolves ambiguous pairings.
  - Changes of more than four pieces (a new game, a jump to the start) are not animated.
- **Nothing is delayed for the user:** the new state (pieces, legal moves) applies at once.
  Only the drawing of the travelling pieces lags.
  - Clicking finishes the slide immediately, so the user always acts on the board they see.
  - A piece dropped by drag-and-drop does not slide again.
  - "Instant" in Settings turns the animation off, for anyone who prefers no motion.
- **The GIL:** a pure-Python search holds the GIL. Measured (BENCHMARKS §10), animations got
  2–3 frames per slide with gaps of up to half a second. Two measures fix it:
  1. `sys.setswitchinterval(0.001)` in `ferz gui` only. It costs the engine about 3 % when
     the GUI is idle, nothing measurable while dragging, and about 22 % only while the window
     is resized during a search. The UCI and terminal modes are unaffected.
  2. The runner does not *start* a job while a slide plays (`SearchRunner.defer_starts`),
     and starts analysis only after the slide of the engine's move (`settle_s`).
     - A running job is never paused, so analysis preemption (D21) is unchanged.
     - In a clock game the engine's search is never held back (its time is running); only
       analysis waits.
  - Together they give about 12 frames per 180 ms slide, with a p95 gap of about 35 ms, and
    engine replies are no slower.
- **Rejected:** animating on a separate thread or in QML (widgets must stay on the GUI
  thread; D17); lowering the switch interval further (§8).

## D25. Sounds: synthesised originals, played by the platform's own player
- **Assets:** seven WAV files (move, capture, castle, check, promotion, game start, game end),
  generated by `tools/generate_sounds.py`. A test checks that the committed files match the
  generator byte for byte.
  - Piece sounds use modal synthesis: a sub-millisecond impact excites decaying resonators
    tuned like a wooden piece and board, plus two faint early reflections.
  - A capture is a harder, brighter piece-on-piece clack followed by the landing; castling
    is two landings.
  - Measured shape: the attack peaks within about 0.2 ms, the sound is 40 dB down after
    about 80 ms, and the spectral centroid is about 600 Hz (move) and 690 Hz (capture).
  - No recording and no other application's sounds are used: other chess apps' sound sets
    are their own assets.
- **Playback:** QtMultimedia was rejected.
  - It is not in PySide6-Essentials.
  - PySide6-Addons is a further 59 MB, and on this Linux machine it fails to import without
    system libraries (`libva-drm.so.2`, and PulseAudio for output).
  - Instead `gui/sound.py` uses `winsound` on Windows, `afplay` on macOS, and on Linux the
    first of `paplay`, `pw-play` or `aplay` found on `PATH`, started without waiting.
  - With no player, the Settings > Sound tab names the package to install. ferz never
    installs system packages itself.
- **Volume** (0–100 %, a squared curve) is applied by scaling the samples into cached
  temporary files, so every backend honours it.
- **When:**
  - a new move plays the sound its SAN implies (check, promotion, castling, capture, or a
    plain move);
  - a new game plays the start sound;
  - the end of a game plays the end sound, 180 ms after a mating move's own sound;
  - undo, history review and launching the application are silent.
- **Tests** never make a sound: the GUI tests replace the player with one that finds no
  audio player, or with a recorder.
- **Verified on WSLg** with `paplay` (installed by the owner): all seven sounds were accepted
  by the PulseAudio server. Windows (`winsound`) and macOS (`afplay`) playback are untested.
