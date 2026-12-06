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

## Checks
```bash
.venv/bin/python -m pytest                     # fast suite (~1 min)
.venv/bin/python -m pytest -m slow             # deep perft and long searches
.venv/bin/python -m pytest --cov=ferz --cov-report=term-missing
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
.venv/bin/python -m mypy
```

## Test layout
- `tests/unit` — isolated modules (bitboards, FEN, moves, attacks, hashing, eval, TT, limits).
- `tests/perft` — perft on reference positions (shallow by default, deep with `-m slow`).
- `tests/integration` — API, search tactics, UCI subprocess tests, CLI entry points.
- `tests/regression` — one test per significant bug found, named after the bug.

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
