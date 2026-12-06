# Development guide

## Environment setup
Requires Python 3.12+.

Linux / macOS:
```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e ".[dev]"
```

Windows (PowerShell):
```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -e ".[dev]"
```

All commands below use `.venv/bin/python`; substitute `.venv\Scripts\python` on Windows.

### Desktop application (optional)
```bash
.venv/bin/python -m pip install -e ".[dev,gui]"   # adds PySide6-Essentials
.venv/bin/ferz gui
```
- **Windows:** works natively (`.venv\Scripts\ferz gui`).
- **WSL2 with WSLg** (Windows 11, or Windows 10 with the WSL store app):
  - `ferz gui` points Qt at the WSLg Wayland socket automatically (decision D15). No system
    packages are needed.
  - To use the X11 backend instead, install `libxcb-cursor0`
    (`sudo apt install libxcb-cursor0`) and run with `QT_QPA_PLATFORM=xcb`.
- **WSL without WSLg:** there is no display. Run the GUI from Windows instead, or use only
  the offscreen tests.
- **Engine-only installs:** without the extra, `ferz gui` prints an install hint and exits
  with code 3.

## Checks
```bash
.venv/bin/python -m pytest                     # fast suite (~1 min)
.venv/bin/python -m pytest -m slow             # deep perft, long searches, isolated installs
.venv/bin/python -m pytest --cov=ferz --cov-report=term-missing
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
.venv/bin/python -m mypy
```

## Test layout
- `tests/unit` — isolated modules (bitboards, FEN, moves, attacks, hashing, eval, TT, limits).
- `tests/perft` — perft on reference positions (shallow by default, deep with `-m slow`).
- `tests/integration` — API, search tactics, UCI subprocess tests, CLI entry points, and
  (slow) packaging: wheel and sdist contents, a core-only install and a `[gui]` install into
  fresh virtual environments outside the repository.
- `tests/regression` — one test per significant bug found, named after the bug.
- `tests/gui` — desktop application tests on Qt's offscreen platform. They are skipped
  automatically when PySide6 is not installed. Set `FERZ_GUI_TEST_PLATFORM=wayland` to watch
  them run on a real display.

python-chess (`chess` on PyPI) is a **test-only** oracle used in differential tests. It must
never be imported from `src/ferz`.

## Benchmarks and profiling
```bash
.venv/bin/python benchmarks/benchmark_movegen.py
.venv/bin/python benchmarks/benchmark_search.py
.venv/bin/python benchmarks/benchmark_evaluation.py
.venv/bin/python -m cProfile -s cumtime -m ferz analyze --depth 6 | head -40
```
Record significant results in `docs/BENCHMARKS.md` together with Python version, OS, CPU and
git revision.

## Commit conventions
Conventional prefixes: `feat:`, `fix:`, `perf:`, `test:`, `docs:`, `build:`, `chore:`.
Commit only when the relevant checks pass; mark work-in-progress commits as `wip:`.
