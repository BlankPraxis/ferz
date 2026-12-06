# CLAUDE.md — working notes for AI development sessions

## Project
**ferz** is a pure-Python (3.12+) UCI chess engine: bitboard board representation,
fully legal move generation, handcrafted tapered evaluation, and an alpha-beta /
PVS search with iterative deepening, quiescence and a transposition table. Zero
runtime dependencies. Usable as a library (`import ferz`), a terminal program
(`ferz play`) and a UCI engine (`ferz` / `ferz uci`).

Start every session by reading `docs/PROGRESS.md` (current state + next steps),
then `docs/ARCHITECTURE.md`. Decisions with rationale live in `docs/DECISIONS.md`.
For any GUI work, read `docs/GUI_DESIGN.md` (visual references in `docs/references/`) and
`docs/GUI_ARCHITECTURE.md` first.

## Commands (Linux/macOS paths; on Windows use `.venv\Scripts\python`)
```bash
.venv/bin/python -m pip install -e ".[dev,gui]" # dev install (drop ,gui for engine-only)
.venv/bin/ferz gui                                # desktop app (WSLg works out of the box)
.venv/bin/python -m pytest                        # fast suite (~30 s); slow tests are skipped
.venv/bin/python -m pytest -m slow                # deep perft + isolated core/GUI installs (~7 min)
.venv/bin/python -m pytest --cov=ferz --cov-report=term-missing
.venv/bin/python -m ruff check . && .venv/bin/python -m ruff format --check .
.venv/bin/python -m mypy
.venv/bin/python benchmarks/benchmark_movegen.py  # see docs/BENCHMARKS.md
.venv/bin/python benchmarks/match.py default no-lmr --movetime 100   # self-play A/B
.venv/bin/python -m build && .venv/bin/python -m twine check dist/*
```
Slow tests are marked `@pytest.mark.slow` and are deselected by default via `conftest.py`.

## Architecture conventions
- Squares: a1=0, b1=1, …, h1=7, a8=56, h8=63 (little-endian rank-file).
- Pieces: `piece = piece_type | (color << 3)`; types PAWN=1…KING=6; WHITE=0, BLACK=1; empty=0.
- Moves are plain `int`s: `from | to<<6 | promo<<12 | flag<<15` (see `core/move.py`).
- Bitboards are Python ints that must stay within 64 bits — mask with `FULL` after any `<<`
  that could overflow, and never `~x` without `& FULL`.
- Scores are centipawns **relative to the side to move**. Mate scores are `MATE - ply`.
- Two API tiers on `Position`: fast internal methods (`make`, `unmake`, `gen_legal`, int moves,
  no validation) and public methods (`push_uci`, `pop`, `legal_moves`, strings, validated).
- `ferz.core` must not import from `ferz.search`, `ferz.protocols` or `ferz.cli`.
  It imports only the pure data module `ferz.evaluation.psqt` (incremental PST accumulators).
- Runtime code must never import `chess` (python-chess); it is a test-only oracle.

## Desktop application (`ferz.gui`, optional PySide6 extra)
Read `docs/GUI_DESIGN.md` (visual direction) and `docs/GUI_ARCHITECTURE.md` (components,
state ownership, threading) before GUI work. Durable rules:
- Qt is optional. Nothing outside `ferz.gui` imports it; `ferz.cli` loads `ferz.gui.app` lazily
  and `ferz.gui.app` imports Qt only inside functions. `pip install .` must stay dependency-free.
- The engine is the only authority on chess rules. Widgets never implement move rules; legal
  moves come from `Position.legal_moves()` and every move is validated with `parse_uci`.
- All engine work runs on the single runner thread (`ferz.gui.runner`, decision D17). The GUI
  thread never calls `Engine` methods directly, and widgets are touched only on the GUI thread
  (worker → GUI communication is via Qt signals).
- Gameplay and analysis use separate `Engine` instances. Every engine result is checked against
  (job id, game id, ply, side to move, legality) before it is applied; stale results are dropped.
- Live position (owned by the session) and displayed position (a view cursor) are distinct;
  history navigation never mutates the live position.
- Scores from the engine are side-to-move relative; convert to White-relative only at the
  display boundary and to mover-relative for move classification (see `docs/ALGORITHMS.md`).
- GUI tests live in `tests/gui/` (offscreen Qt, `pytest.importorskip("PySide6")`, QtTest
  helpers in `tests/gui/conftest.py`; no pytest-qt — D14). Pure logic gets Qt-free unit tests.
- Visual claims need evidence: capture real screenshots of the running app (on WSLg,
  `QWidget.grab()` inside the app works) and look at them; offscreen tests are not a
  substitute for a visual check. Never present mock-ups as screenshots.

## Coding standards
- Full type annotations; `mypy --strict` and `ruff` must pass.
- Hot paths (movegen, make/unmake, search, eval) favour local-variable aliasing and inlined
  bit tricks over helper calls. Keep such code commented; do not "clean it up" into
  abstractions without benchmarking (`docs/BENCHMARKS.md`).
- No placeholders in finished features. No fabricated benchmark numbers.

## Rules for modifying systems
- Any change to movegen / make / unmake / hashing: run perft + differential tests
  (`tests/perft`, `tests/unit/test_differential.py`) before committing.
- Any search/eval change: run the tactical suite (`tests/integration/test_search_tactics.py`)
  and record a benchmark in `docs/BENCHMARKS.md` if performance-relevant. Timing on the dev
  laptop (WSL2) is very noisy: compare versions interleaved, pinned (`taskset -c 3`), best-of-N,
  and rely on deterministic node counts where possible. Strength claims need match results.
- Never gate a commit on a command piped into `tail`/`grep` (it hides the exit code).
- Bug fixes come with a regression test in `tests/regression/`.
- Update `docs/PROGRESS.md` at the end of each work session.
- Never publish to PyPI or push to a remote without explicit approval.
