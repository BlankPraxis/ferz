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
| `runner` | worker | `SearchRunner`: one daemon thread executing engine jobs by priority | [done] |
| `settings` | GUI | `EngineSettings`/`GameSetup` (no Qt), presets; persistence in Phase 14 | [partial] |
| `geometry` | — | Qt-free square ↔ cell ↔ pixel mapping for both orientations | [done] |
| `widgets/board` | GUI | painting, piece pixmap cache, drag/click input, promotion chooser | [done] |
| `widgets/move_list` | GUI | SAN table (model + delegate), quality badge slots, click to review | [done] |
| `widgets/icons` | GUI | navigation icons painted at runtime (no font glyphs) | [done] |
| `widgets/eval_bar`, review panel | GUI | read-only views of controller state | [planned] |
| `widgets/board_area`, `player_panel` | GUI | board column layout, player strips | [done] |
| `dialogs/` | GUI | new game and game over [done]; settings [planned] |

## State ownership

- **Live position**: owned by `GameSession` and changed only by the controller, through
  `push_uci` after validation. It keeps the full repetition history.
- **Displayed position**: the view cursor `display_ply` (0 … number of moves) on the
  controller. Historical positions are rebuilt by replaying the recorded moves from the
  initial position with `push`, so repetition history stays correct. They are never cached as
  bare FEN. Moving the cursor never touches the live position.
- **Engines**: owned by the runner's jobs. The GUI thread holds references only to pass them
  to jobs. It never calls `Engine` methods directly (D17).
- **Settings**: `AppSettings` (immutable dataclass). The controller keeps the current value.
  Engine-affecting changes are applied by jobs on the worker thread.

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

## Analysis scheduling [planned]

- A bounded queue of plies to review.
- Gameplay jobs have priority. A gameplay request stops a running analysis job, and that
  ply goes back to the front of the queue.
- Analysis runs while the human is thinking.
- Each result carries `(game_id, ply, move)` and is ignored if that record no longer exists
  (undo or restart).

## Settings persistence [planned]

`QSettings` (native format: `~/.config/ferz/ferz.conf` on Linux, the registry under
`HKCU\Software\ferz` on Windows). The settings are stored as one JSON document with a schema
version. Values are validated on load, and invalid or unknown entries fall back to defaults.
Nothing is ever written into the installed package.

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
