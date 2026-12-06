# Changelog

ferz has not been published to PyPI. Versions describe states of this repository.

## 0.2.0 — desktop application

Added an optional desktop application, `ferz gui`, installed with the `gui` extra
(`pip install ".[gui]"`, which adds PySide6). A plain install still has no runtime
dependencies, and `ferz` with no arguments still starts UCI.

- **Board:** a resizable board with original piece artwork and three board themes. Move by
  drag-and-drop or click-to-move, or type moves in SAN or UCI (Ctrl+M). It has a promotion
  chooser, highlights for the last move and check, and pieces that slide between squares.
- **Playing:** play ferz as White, Black or a random colour, from the start or any FEN.
  - ferz searches on a background thread, so the window never freezes.
  - Stale results are dropped.
  - You can undo, restart, resign, claim a draw, flip the board and start a new game.
  - The search limit is a depth, a time per move, a node count or a game clock with
    increment and moves per period.
- **History:** move history in SAN. Step through the earlier positions without changing the
  game.
- **Move ratings and evaluation bar:**
  - each move is rated by ferz's own search (best, excellent, good, inaccuracy, mistake,
    blunder), using the centipawn loss against ferz's best move;
  - mate scores are handled, and ratings show pending and finished states;
  - the evaluation bar follows the position shown on the board.
- **Sounds:** original, synthesised sounds for moves, captures, castling, checks, promotions
  and the start and end of a game, with a volume setting. They play through the platform's own
  player (`winsound`, `afplay`, or `paplay`/`pw-play`/`aplay` on Linux), so there is no new
  dependency.
- **Settings:** a settings dialog (board, opponent, analysis, sound, experimental search
  features) whose preferences are validated and saved per user in a QSettings INI file.
- **Engine API:** `Engine.config` and `Engine.set_config()` change the search features
  between searches.
- **Packaging:** the wheel includes the GUI assets: 12 piece SVGs, the app icon, the check
  mark and 7 sound files.

Tested on Linux (WSL2 with WSLg, Wayland) with PySide6 6.12.1. Windows, macOS, X11 and
high-DPI screens are untested.

## 0.1.0 — engine

- **Rules:** bitboard position with complete chess rules, verified by perft (21 reference
  positions) and differential tests against python-chess.
- **Search:** PVS alpha-beta with iterative deepening, aspiration windows, a transposition
  table, quiescence, null move, LMR, futility pruning and SEE.
- **Evaluation:** tapered, handcrafted.
- **Interfaces:** UCI engine, terminal game (`ferz play`), `analyze`, `perft` and `benchmark`
  commands, and a typed Python API.
