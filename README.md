# ferz

**ferz** is a chess engine written in pure Python (3.12+), with no runtime dependencies.
It implements the classical engine toolbox: bitboard move generation, a handcrafted tapered
evaluation, and alpha-beta search with iterative deepening, quiescence and a transposition
table. It speaks the **Universal Chess Interface (UCI)**, so you can load it into chess GUIs.
You can also play it in the terminal, in an optional desktop application, or use it as a
Python library.

![Playing ferz in the desktop application](docs/images/gui-game.png)

> The *ferz* is the medieval ancestor of the queen: a modest piece that moves one square
> diagonally. The name is a fair description of a Python engine's ambitions next to Stockfish.

## Features

- **Complete chess rules**: legal move generation including castling, en passant,
  promotions/under-promotions, pins, double and discovered checks; checkmate, stalemate,
  insufficient material, 50/75-move rules, threefold/fivefold repetition.
- **Verified move generation**: perft matches 21 published reference positions (the standard
  position to depth 6 = 119,060,324 nodes, Kiwipete, and special cases). Randomized
  differential games are checked against python-chess and an independent naive generator.
- **Search**: negamax alpha-beta (fail-soft) with principal variation search, iterative
  deepening, aspiration windows, a bounded transposition table, quiescence search, check
  extensions, null-move pruning, late move reductions, futility and reverse futility pruning,
  late move pruning, and static exchange evaluation (SEE). Move ordering uses the TT move,
  MVV-LVA, killers and history.
- **Evaluation**: material and piece-square tables (incremental), tapered between middlegame and
  endgame; pawn structure (passed, isolated, doubled, connected); mobility; bishop pair; rooks
  on open files; king shelter and king attack; endgame scaling and mop-up.
- **Time management**: depth, nodes, move time, clock + increment, moves-to-go and infinite
  analysis. Searches can be cancelled at any time.
- **Interfaces**: a UCI engine, a terminal game (`ferz play`), a desktop application
  (`ferz gui`, optional), analysis and perft commands, and a typed Python API.

## Installation

Requires Python 3.12 or newer. ferz is not published on PyPI yet, so install it from a checkout
of this repository:

```bash
python -m pip install .
```

or as an isolated command-line application with [pipx](https://pipx.pypa.io/):

```bash
pipx install .
```

Both give you a `ferz` command. `python -m ferz` works too.

The desktop application needs the optional `gui` extra, which installs PySide6 (Qt):

```bash
python -m pip install ".[gui]"
pipx install ".[gui]"
```

Without the extra, ferz keeps zero runtime dependencies and `ferz gui` explains how to add it.

## Quick start

```bash
ferz play                         # play White against the engine (depth 5)
ferz play --color black --movetime 1000
ferz analyze --depth 6            # analyse the starting position
ferz analyze --fen "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4" --depth 4
ferz analyze --moves e2e4 e7e5 g1f3 --movetime 2000
ferz perft --depth 5
ferz perft --depth 3 --divide
ferz benchmark
ferz --help
```

In `ferz play`, enter moves in UCI coordinate notation (`e2e4`, `g1f3`, `e7e8q`; a missing
promotion letter means a queen). `moves`, `undo`, `fen`, `help`, `resign` and `quit` are also
available. Unicode pieces are used when the terminal supports them; `--ascii` forces ASCII.

## Desktop application

```bash
ferz gui                           # opens the window; ferz plays the side you do not choose
ferz gui --color black --depth 4   # override the saved settings (not saved)
```

- Move by dragging or clicking, or type a move (Ctrl+M: `Nf3`, `O-O`, `e7e8q`). Legal moves,
  check, castling, en passant and promotion (with a piece chooser) all come from ferz's rules.
- ferz searches on a background thread, so the window stays responsive and you can cancel,
  undo, resign or start a new game at any time.
- Every move is rated by ferz's own search (best, excellent, good, inaccuracy, mistake,
  blunder) from the centipawn loss against ferz's best move. An evaluation bar follows the
  position on the board. Step through the moves with the arrow keys or the move list to see
  each rating and why it was given.
- Sounds for moves, captures, castling, checks, promotions and the end of the game, original to
  ferz (synthesised from a model of wooden pieces on a board). Windows and macOS play them
  out of the box; on Linux, including WSL, ferz uses `paplay`, `pw-play` or `aplay`, for
  example from `sudo apt install pulseaudio-utils`.
- Settings (Game → Settings, Ctrl+,): board colours, orientation, piece animation, sound, highlights,
  search limit (depth, time per move, nodes, or a game clock with increment), hash size,
  analysis depth and the experimental search features. They are saved per user
  (`~/.config/ferz/ferz.ini` on Linux, `%APPDATA%\ferz\ferz.ini` on Windows).

![Reviewing a move](docs/images/gui-review.png)

Ratings are ferz's opinion at a modest depth (6 plies by default), not a strong engine's
verdict. They describe how a move compares with what ferz would have played.

The application has been run and checked on Linux (WSLg, Wayland). Windows and macOS have not
been tested yet.

## Using ferz in a chess GUI (UCI)

Running `ferz` with no arguments (or `ferz uci`) starts the UCI protocol on stdin/stdout.
In GUIs such as Cute Chess, Arena, BanksiaGUI or En Croissant, add a new UCI engine and point
it at the `ferz` executable. After a pipx install it is in `~/.local/bin/ferz` on Linux/macOS
and in `%USERPROFILE%\.local\bin\ferz.exe` on Windows (`pipx list` shows where).

Supported commands: `uci`, `isready`, `ucinewgame`, `position startpos|fen ... [moves ...]`,
`go` with any combination of `depth`, `nodes`, `movetime`, `wtime`, `btime`, `winc`, `binc`,
`movestogo`, `mate` and `infinite`, plus `stop` and `quit`. Mate scores are reported as
`score mate N`. Options:

| Option | Type | Default | Meaning |
|---|---|---|---|
| `Hash` | spin 1–4096 | 16 | transposition table size in MB (see note below) |
| `Clear Hash` | button | | empty the transposition table |
| `Move Overhead` | spin 0–5000 | 30 | ms subtracted from the time budget for GUI/network lag |

Not supported: `searchmoves` (ignored with an `info string`), pondering, MultiPV, Chess960.
Debug extensions: `d` (board, FEN, hash), `eval`, and `go perft N`.

Python objects carry significant overhead, so the transposition table's entry count is
derived from a conservative estimate of about 96 bytes per entry. Actual memory use is of the
order of the configured size, not exactly it.

## Python API

```python
from ferz import Engine, Position, SearchLimits

position = Position.starting()  # or Position.from_fen("...")
position.push_uci("e2e4")
position.push_uci("e7e5")

engine = Engine(hash_mb=32)
result = engine.search(position, SearchLimits(depth=6))
print(result.best_move)  # e.g. 'g1f3'
print(result.score, result.mate)  # centipawns for the side to move; mate in N or None
print(result.depth, result.nodes, result.nps)
print(result.principal_variation)  # list of UCI moves (verified legal)

# Time-limited and cancellable searches, with progress callbacks:
import threading

stop = threading.Event()
result = engine.search(
    position,
    SearchLimits(movetime=1000),  # or wtime/btime/winc/binc/movestogo, nodes, infinite
    on_info=lambda info: print(info.depth, info.score, info.pv),
    stop_event=stop,
)

# Rules and position utilities
position.legal_moves()  # ['a7a6', 'a7a5', ...]
position.is_check(), position.is_checkmate(), position.is_stalemate()
position.outcome(claim_draw=True)  # Outcome(termination=..., winner=...) or None
position.fen()
position.pop()  # undo the last move

from ferz import evaluate, perft

evaluate(position)  # static evaluation, side-to-move relative
perft(Position(), 4)  # 197281
```

Invalid FEN raises `FenError`; syntactically valid but illegal positions raise
`InvalidPositionError`; illegal or malformed moves raise `IllegalMoveError`. All three are
`ValueError` subclasses. Searches never modify the `Position` you pass in.

The fast internal methods (`gen_legal`, `make`, `unmake`, integer-encoded moves) are also
available for performance-sensitive code. They skip validation; see `docs/ARCHITECTURE.md`.

## Architecture

```
src/ferz/
├── core/          board representation, attack tables, legal movegen, make/unmake,
│                  Zobrist hashing, FEN, perft            (no dependency on search/UCI)
├── evaluation/    piece-square tables, weights, tapered evaluator
├── search/        alpha-beta search, ordering/SEE, transposition table, limits/time, Engine
├── protocols/     UCI front end (worker thread per search)
├── play.py        terminal game
└── cli.py         argparse command-line interface
```

The board is a hybrid of 12 piece bitboards (Python ints) and a 64-square mailbox. Slider
attacks come from per-square dictionaries keyed by masked occupancy. Moves are plain ints.
The design choices and their trade-offs are recorded in `docs/DECISIONS.md`; the algorithms
are explained in `docs/ALGORITHMS.md`.

### How ferz differs from Stockfish

Stockfish is a C++ engine with an NNUE neural-network evaluation, multithreaded lazy-SMP
search, magic bitboards, and years of SPRT-tested tuning. It searches tens of millions of
nodes per second per core. ferz uses the same family of classical ideas, but:

- it is single-threaded pure Python and searches roughly **6–14 thousand nodes per second**,
  about three orders of magnitude slower;
- its evaluation is a small handcrafted function, not a neural network, and its weights are
  hand-chosen rather than machine-tuned;
- it has no opening book, no endgame tablebases, and no pondering.

ferz reliably finds short forced mates and simple tactics, and it plays coherent
positional moves at a few seconds per move. It is still far weaker than modern engines.
**No Elo rating is claimed**, because ferz has not been rated against calibrated opponents.

## Performance

Measured on an Intel i7-11800H laptop (WSL2, Python 3.12.3). Timings on this machine vary
by ±30 % between runs. See `docs/BENCHMARKS.md` for the methodology and full tables.

| Benchmark | Result |
|---|---|
| Perft (bulk-counted leaves) | ≈ 0.8–1.3 M nodes/s |
| Legal move generation | ≈ 57 k positions/s (1.7 M moves/s) |
| Static evaluation | ≈ 30 k evaluations/s (pawn cache warm) |
| Search | ≈ 6–14 k nodes/s; depth 5–8 in 3 s on the benchmark positions |
| Feature ablation, depth 4 | full search uses 50× fewer nodes than plain alpha-beta |

Self-play results (100 ms per move, 20 balanced openings with colours reversed) are in
`docs/BENCHMARKS.md`. For example, the full evaluation scored 65 % against a material +
piece-square-table evaluation over 40 games. The pruning ablations (null move, LMR, futility)
are statistically inconclusive at the game counts run so far.

## Development

```bash
python -m venv .venv
.venv/bin/python -m pip install -e ".[dev,gui]"   # Windows: .venv\Scripts\python; drop ,gui for engine-only
.venv/bin/python -m pytest                        # fast suite (GUI tests skip without PySide6)
.venv/bin/python -m pytest -m slow                # deep perft + isolated wheel installs (several minutes)
.venv/bin/python -m pytest --cov=ferz --cov-report=term-missing
.venv/bin/python -m ruff check . && .venv/bin/python -m ruff format --check .
.venv/bin/python -m mypy                          # strict mode
```

Benchmarks:

```bash
.venv/bin/python benchmarks/benchmark_movegen.py
.venv/bin/python benchmarks/benchmark_evaluation.py
.venv/bin/python benchmarks/benchmark_search.py ablation --depth 4
.venv/bin/python benchmarks/benchmark_search.py fixed-depth --depth 6
.venv/bin/python benchmarks/benchmark_search.py fixed-time --movetime 2000
.venv/bin/python benchmarks/match.py default material-pst --movetime 100
```

Building distributions:

```bash
.venv/bin/python -m build
.venv/bin/python -m twine check --strict dist/*
```

The slow suite builds both distributions and installs them into fresh virtual environments
outside the repository: one core-only (offline, no dependencies) and one with the `gui` extra
(needs PySide6 from the package index or pip's cache, and is skipped when it is unreachable).
The release history is in [CHANGELOG.md](CHANGELOG.md).

See `docs/DEVELOPMENT.md` for details, `docs/ROADMAP.md` for planned work and
`docs/PROGRESS.md` for the current state. python-chess is used **only in tests**, as a
reference oracle.

## Known limitations

- Pure-Python speed limits search depth. Deep tactics beyond the horizon can be missed.
- Dead positions are recognised only by material (bare kings, a single minor piece, and
  same-coloured bishops). Blocked-pawn fortresses are not detected.
- Threefold repetition is claimable only when the current position has occurred three times.
  Claims "on the next move" are not offered.
- The transposition table ignores repetition history (the usual graph-history interaction
  caveat).
- Not supported: Chess960, pondering, MultiPV, `searchmoves`, opening books, tablebases.
- Desktop application: no saved games or PGN import/export yet; games are not restored after
  closing the window. Only increment clocks (no delay modes). Tested on Linux (WSLg) only.

## Future improvements

- Texel tuning of evaluation weights on a labelled position set; SPRT-based match testing.
- Counter-move and continuation history, singular extensions, internal iterative reductions.
- Optional compiled acceleration (mypyc / C extension) of move generation and evaluation.
- Opening book and Syzygy tablebase probing.

## License

MIT. See [LICENSE](LICENSE).
