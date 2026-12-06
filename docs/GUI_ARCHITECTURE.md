# GUI architecture

How the desktop application (`ferz gui`, package `ferz.gui`) is put together. Visual
direction and references: `docs/GUI_DESIGN.md`. Engine internals: `docs/ARCHITECTURE.md`.
Decisions with rationale: `docs/DECISIONS.md` D13–D17.

> Status markers: **[done]** implemented and tested; **[planned]** designed, not yet built.
> `docs/PROGRESS.md` has the current phase.

## Dependency direction

```
ferz.gui.main_window, widgets/, dialogs/     presentation (Qt widgets, painting, input)
            │ signals / method calls
            ▼
ferz.gui.controller                          orchestration on the GUI thread (QObject)
            │                 │
            ▼                 ▼
ferz.gui.session        ferz.gui.runner      game record (pure Python) │ worker thread
            │                 │
            ▼                 ▼
ferz.analysis, ferz.core.san (pure Python, no Qt)
            │
            ▼
ferz public API: Position, Engine, SearchLimits, SearchInfo, SearchResult, Outcome
```

Nothing outside `ferz.gui` imports `ferz.gui`. `ferz.cli` loads `ferz.gui.app` lazily for
`ferz gui` only. Chess knowledge that is useful without Qt lives outside the GUI package:
SAN generation and move-quality analysis are ordinary modules with their own tests.

The board widget never decides legality. It asks the controller for the legal moves of the
displayed position (`Position.legal_moves()`), shows them, and submits a UCI string. The
controller validates the move against the live position (`Position.parse_uci`) before
anything changes.

## Components

| Module | Thread | Owns | Status |
|---|---|---|---|
| `app` | GUI | process setup: WSLg display fix, `QApplication`, font, style sheet, icon | [done] |
| `theme` | GUI | all colours, board themes, fonts, the Qt style sheet | [done] |
| `assets/` | — | original piece SVGs and the app icon, loaded with `importlib.resources` | [done] |
| `main_window` | GUI | layout, menus, shortcuts, confirmations; wires widgets ↔ controller | [done] |
| `session` | GUI | `GameSession` (no Qt): initial FEN, move records with SAN, live `Position`, result | [done] |
| `controller` | GUI | `GameController`: turns, engine requests, stale-result checks, undo, review cursor | [done] |
| `runner` | worker | `SearchRunner`: one daemon thread executing engine jobs by priority; holds job starts back while a move slides (D24) | [done] |
| `settings` | — | `Preferences` = `AppearanceSettings` + `EngineSettings` (limit or clock, hash, overhead, `TimeControl`, `SearchConfig` features) + `AnalysisSettings`; presets (no Qt) | [done] |
| `preferences`, `preferences_store` | — / GUI | JSON (de)serialisation with per-field validation; `QSettings` INI store | [done] |
| `clock` | — | `GameClock`: monotonic, increment, periods, undo (no Qt) | [done] |
| `geometry` | — | Qt-free square ↔ cell ↔ pixel mapping for both orientations | [done] |
| `widgets/board` | GUI | painting, piece pixmap cache, drag/click input, promotion chooser, move animation | [done] |
| `motion` | — | Qt-free plan of which pieces slide where between two positions (D24) | [done] |
| `move_entry` | — | Qt-free matching of a typed SAN/UCI move against the legal moves | [done] |
| `sound` | — | Qt-free sound effects: SAN → sound, volume scaling, platform player (D25) | [done] |
| `widgets/move_list` | GUI | SAN table (model + delegate), quality badge slots, click to review | [done] |
| `widgets/icons` | GUI | navigation icons painted at runtime (no font glyphs) | [done] |
| `widgets/eval_bar`, `widgets/review_panel` | GUI | evaluation bar (animated), review of the displayed move | [done] |
| `analysis_scheduler`, `analysis_view` | GUI / — | analysis queue on the runner; Qt-free texts and bar mapping | [done] |
| `widgets/board_area`, `player_panel` | GUI | board column layout, player strips | [done] |
| `dialogs/` | GUI | new game, game over, settings (Board / Opponent / Analysis / Advanced) | [done] |

## State ownership

- **Live position**: owned by `GameSession` and changed only by the controller, through
  `push_uci` after validation. It keeps the full repetition history.
- **Displayed position**: the view cursor `display_ply` (0 … number of moves) on the
  controller. Historical positions are rebuilt by replaying the recorded moves from the
  initial position with `push`, so repetition history stays correct. They are never cached as
  bare FEN. Moving the cursor never touches the live position.
- **Engines**: owned by the runner's jobs. The GUI thread holds references only to pass them
  to jobs. It never calls `Engine` methods directly (D17).
- **Settings**: `Preferences` (immutable, validated dataclasses). The window owns the saved
  preferences; the controller holds what is in effect (`settings`, `analysis_settings`, and
  `next_game_settings` for a clock change waiting for a new game). Engine-affecting changes
  are applied by jobs on the worker thread.

## Move history and navigation [done]

- The move list is a view: on every controller `changed` signal the window rebuilds the list of
  `MoveCell`s from `session.records`. The model resets only when the shape changes (number of
  moves, side of the first move, first move number); otherwise it emits `dataChanged` for the
  cells that differ, so annotations can update in place (Phase 13).
- Row/column ↔ ply mapping (`ply_at`, `cell_of`) handles games that start with Black to
  move; the empty White cell of the first row shows "…" and is not clickable.
- Clicking a move calls `controller.set_display_ply(ply)`. The buttons, the arrow keys and
  Home/End call `go_first`/`go_previous`/`go_next`/`go_live`. Selecting the newest move is
  the same as returning to the live game.
- While following the live game the list scrolls to the newest move; while reviewing it
  keeps the reviewed move in view, and an engine reply that arrives meanwhile is appended
  without moving the cursor.
- The list never takes keyboard focus, so the arrow keys always navigate the game.

## Search lifecycle and stale results

Each engine request is a job with a monotonically increasing id. When the controller
requests an engine move, it records `(job_id, game_id, ply)`. It accepts the result only if
all of the following hold:

1. the job id equals the pending gameplay job id;
2. the game id is unchanged (a new game or restart creates a new one);
3. the live ply count is unchanged (undo changes it);
4. it is still the engine's turn and the game is still active;
5. the move is legal in the live position.

If any check fails, the result is dropped. Undo, restart, new game, resign, settings that
change the engine, and window close all cancel the job: they set its stop event and forget
its id. A cancelled search still returns (the engine always returns a legal move), and the
checks above drop that result.

## Engine turn sequence [done]

1. `human_move(uci)`:
   - checks `can_move()`: not reviewing, the human's turn, no pending search;
   - calls `session.play(uci)`, which validates the move with `parse_uci`;
   - emits `changed`.
2. `_after_change()` then does one of two things:
   - if the game ended, it emits `game_over`;
   - if it is the engine's turn, it calls `_start_engine_search()`. This submits a
     `GAMEPLAY` job with a `Position.copy()` snapshot and the current `SearchLimits`, and
     records `_PendingSearch(job_id, game_id, ply, side, started)`.
3. The worker runs `engine.search(snapshot, limits, on_info=…, stop_event=…)`. `SearchInfo`
   reports are throttled to one every 100 ms.
4. `runner.finished` is queued to the GUI thread, and `_on_job_finished` applies the checks
   listed above.
5. If the claimable-draw policy applies (D19), the engine claims the draw. Otherwise
   `session.play(best_move)` makes the move and `changed` is emitted.

The engine owns one `Engine` instance (hash and overhead from `EngineSettings`). Engine
maintenance (`new_game`, `set_hash_size`, move overhead) runs as `GAMEPLAY` jobs, in order,
before the next search. Tests replace the engine with a scripted stand-in to force late
results; disabling the job-id check makes 15 of the 21 controller tests fail.

## Move analysis and evaluation [done]

- **Analysis** (`ferz/analysis.py`, no Qt): `analyse_move(engine, position, move, depth)`
  returns a `MoveAnalysis` (classification, mover-relative `Score`s, CPL, depth, reason,
  confidence). Method and thresholds are in ALGORITHMS.md; rationale in D20.
- **Scheduling** (`gui/analysis_scheduler.py`, D21):
  - `AnalysisScheduler` holds a bounded FIFO and keeps one job at a time on the runner at
    ANALYSIS priority, with its own `Engine` (16 MB).
  - A preempted job is requeued at the front.
  - The `valid` predicate from the controller (`game_id` and `session.owns(record)`) is
    checked before a job starts and before its result is published.
  - `prune()` (after undo) and `clear()` (new game, analysis off) stop a stale running job.
- **Move states:** `MoveRecord.analysis_state` is None (never requested), PENDING,
  ANALYZING, COMPLETE, UNAVAILABLE (failed or dropped) or CANCELLED (analysis switched
  off).
- **Order:** a human move first starts the engine's search, then queues its own analysis,
  so the analysis waits behind the gameplay job.
- **Evaluations:**
  - `session.evaluations[ply]` holds White-relative `PositionEval(score, depth)`.
  - Sources are gameplay results, analysis roots (position before the move) and analysis
    children (position after it).
  - The deepest evaluation is kept, and undo truncates the table.
  - `controller.displayed_evaluation()` returns the `EvalView` for the *displayed* ply: the
    result, a stored evaluation, the running search (live ply only), or pending /
    unavailable.
- **Views:**
  - The move list cells, board badge, review panel and evaluation bar read `MoveRecord`s and
    `EvalView` on `changed`.
  - Texts and the bar mapping are Qt-free (`gui/analysis_view.py`), so they are unit-tested
    without Qt.

## Settings and persistence [done]

- **Storage** (D22): one JSON document with `"schema": 1` under the key `preferences/json`
  of `QSettings(IniFormat, UserScope, "ferz", "ferz")`:
  - Linux: `~/.config/ferz/ferz.ini` (`$XDG_CONFIG_HOME` if set);
  - Windows: `%APPDATA%\ferz\ferz.ini`;
  - macOS: `~/Library/Preferences/ferz/ferz.ini`.
  The path is shown at the bottom of Settings > Advanced. Nothing is written next to the
  installed package; tests redirect the store to a temporary directory (`tests/gui/conftest.py`).
- **Loading** (`preferences.from_json`) never raises:
  - invalid JSON or a non-object gives the defaults;
  - each field is type-checked and validated on its own, and only that field falls back;
  - unknown keys and sections are ignored;
  - a different schema number is reported and whatever fits is read;
  - warnings are logged and shown once at startup.
  No pickle or `eval`.
- **What is saved:** appearance, opponent settings (including the last opponent chosen in the
  New Game dialog), analysis settings. Not saved: the game in progress, colour, FEN, review
  cursor, clocks. Command-line limits (`ferz gui --depth …`) apply to that run only.
- **When changes apply** (also stated in each dialog tab):

  | Setting | Applies |
  |---|---|
  | Board colours, coordinates, hints, highlights, orientation | immediately; the game is untouched |
  | Analysis on/off, sides, depth, display | immediately; a new depth re-rates the game |
  | Depth / move time / nodes | from the engine's next search; a running search restarts |
  | Hash size, overhead, search features | engine-thread job after the running search; never during one |
  | Clear hash | engine-thread job after the running search |
  | Clock mode or time control | at once before the first move; otherwise at the next new game |

## Game clock [done]

- `GameClock` (pure Python) keeps both players' times from `time.monotonic`. Only the side
  to move's clock runs. `press(colour)` charges the elapsed time, adds the increment (and the
  initial time again after every `moves_per_period` moves of that player) and starts the
  opponent.
- The controller presses the clock after each move, passes `wtime/btime/winc/binc/movestogo`
  to the engine's search, and checks for a flag fall every 50 ms. When the side to move runs
  out, the game ends (`session.flag`: a draw if the opponent cannot mate by material, D19). A
  running engine search is cancelled, and its late result is stale.
- **Undo** restores both clocks to the moment the earliest taken-back move was made: time
  already used before that move is not refunded.
- Analysis does not affect the clocks; it is preempted while the engine thinks (D21).
- The window shows each player's clock in its strip (white background while running, red under
  20 s), refreshed every 100 ms while a clock runs.

## Testing

- `tests/gui/` runs on Qt's offscreen platform (D14) and is skipped without PySide6.
- Pure-Python pieces (session, SAN, analysis maths, settings validation) are tested
  without Qt in `tests/unit/`.
- Concurrency tests use controllable fake jobs as well as the real engine.

## Standalone executables [planned]

PyInstaller or `pyside6-deploy` could bundle Python, Qt and ferz. Such a bundle
redistributes Qt under the LGPLv3. The licence text must ship with it, and users must be
able to replace the Qt libraries (a one-folder build satisfies this). A Windows executable
has to be built on Windows. Nothing like this has been produced yet.
