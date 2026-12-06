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
| `main_window` | GUI | layout, menus, shortcuts; wires widgets ↔ controller | [done, shell only] |
| `session` | GUI | `GameSession`: initial FEN, move records, live `Position`, outcome, clocks | [planned] |
| `controller` | GUI | `GameController`: turn logic, engine requests, stale-result checks, analysis queue | [planned] |
| `runner` | worker | `SearchRunner`: one daemon thread executing engine jobs by priority | [planned] |
| `settings` | GUI | `AppSettings` dataclass, validation, `QSettings` persistence | [planned] |
| `geometry` | — | Qt-free square ↔ cell ↔ pixel mapping for both orientations | [done] |
| `widgets/board` | GUI | painting, piece pixmap cache, drag/click input, promotion chooser | [done] |
| `widgets/eval_bar`, `move_list`, panels | GUI | read-only views of controller state | [planned] |
| `dialogs/` | GUI | new game, settings, game over | [planned] |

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
