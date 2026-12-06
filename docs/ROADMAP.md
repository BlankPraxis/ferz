# Roadmap

Required phases are executed in order; each has acceptance criteria that must be verified by
commands whose output is inspected (see `docs/PROGRESS.md` for results).

| Phase | Scope | Acceptance criteria | Status |
|---|---|---|---|
| 0. Bootstrap | git, `.venv`, pyproject, ruff/mypy/pytest config, docs, CLAUDE.md | tooling runs on an empty package; first commit | done |
| 1. Core representation | constants, bitboards, move encoding, `Position` state, FEN parse/serialize, `validation_errors()` | positions can be created, inspected, serialized, validated; unit tests pass | done |
| 2. Legal chess | attack tables, legal movegen, make/unmake, Zobrist, check/mate/stalemate/draw rules, perft | perft matches 6+ reference positions; differential tests vs python-chess show no discrepancies | done |
| 3. Baseline engine | material + PST eval, negamax alpha-beta, mate scoring, terminal play | plays legal games; solves mate-in-1/2 and wins hanging material | done |
| 4. Search improvements | quiescence, move ordering (TT/MVV-LVA/killers/history), iterative deepening, TT, stats | legal PVs; fewer nodes / deeper search than baseline, measured | done |
| 5. Time + UCI | limits, cancellation, time allocation, UCI loop with worker thread | subprocess UCI tests pass incl. `stop` during `go infinite`; python-chess engine wrapper works | done |
| 6. Refinement | pawn structure, mobility, king safety, PVS, aspiration, null move, LMR, futility, SEE | each change benchmarked + tactical suite; no regressions | done |
| 7. Public interfaces | API polish, CLI (`play`, `analyze`, `perft`, `benchmark`), docs | integration tests for API and CLI | done |
| 8. Packaging | sdist + wheel, twine check, isolated venv + pipx install test, CI workflow, README | package works outside the repository | done |

## Phase II: desktop application (`ferz gui`)

Design: `docs/GUI_DESIGN.md`; architecture: `docs/GUI_ARCHITECTURE.md`.

| Phase | Scope | Acceptance criteria | Status |
|---|---|---|---|
| 9. GUI bootstrap | env inspection, PySide6 optional extra, `ferz gui`, window shell, theme, decisions | app launches (WSLg) and passes an offscreen check; non-GUI usage unaffected; Qt optional | done |
| 10. Board | rendering, original piece SVGs, coordinate mapping, resizing, flip, click + drag moves, legal-move hints, promotion chooser | positions render correctly; legal moves submit, illegal ones are rejected; special moves render; mapping tests pass | done |
| 11. Gameplay | session, controller, background runner, cancellation, new game / colour choice, undo, restart, resign, game over | a full game vs ferz is playable; UI responsive during search; stale results cannot change a game | done |
| 12. History | SAN, move records, move list, navigation, live vs displayed position | correct SAN (differential vs python-chess); review never alters the live game; undo updates history | done |
| 13. Analysis | move classification (CPL + mate-aware), scheduling, annotations, eval bar, move review | ratings come from real searches; both colours consistent; mates handled; gameplay not slowed noticeably | done |
| 14. Settings | settings dialog, engine/search/analysis/clock options, persistence, restore defaults | settings validated, applied, and persisted; changes never corrupt a running game | done |
| 15. Polish | layout/theme refinement, animations, screenshots, profiling, usability fixes | coherent, responsive UI; remaining unverified platform aspects reported | done |
| 16. Release prep | packaging of assets, isolated installs, CI jobs, docs, version 0.2.0 | core-only and GUI installs verified outside the repo; distributions pass twine | done |

## Stretch goals (not required for 0.1.0)
- Match harness: done (`benchmarks/match.py`, variants within one code base). Still open:
  SPRT stopping rule, matches between git revisions, matches against external UCI engines.
- Pawn-hash and evaluation caches tuned by measurement; Texel tuning of weights.
- Opening book, Syzygy tablebases, Chess960, multi-PV, pondering.
- Optional compiled acceleration (C extension / mypyc) — explicitly out of scope for 0.1.0.
