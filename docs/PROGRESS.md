# Progress

## Current phase
Phase 5 (time management + UCI) complete; CLI and terminal play (Phase 7 scope) implemented
early. Next: Phase 6 — evaluation/performance refinement driven by profiling and self-play.

## Completed
- Phase 0: repo, `.venv` (Python 3.12.3), pyproject (hatchling), ruff/mypy/pytest, docs.
- Phase 1–2: bitboard Position, FEN, legal movegen, make/unmake, Zobrist, draw rules, perft.
  Perft matches 21 reference positions (incl. startpos d6); differential tests vs python-chess.
- Phase 3–4: tapered evaluation; PVS/ID/aspiration/TT/qsearch/null move/LMR/futility/LMP/SEE.
  Baseline alpha-beta proven equal to exhaustive minimax; ablation in docs/BENCHMARKS.md.
- Phase 5: SearchLimits/time allocation/cancellation; UCI with worker thread; CLI
  (`uci`, `play`, `analyze`, `perft`, `benchmark`); `python -m ferz`.

## Test status (last run)
- Fast suite: 326 passed, 21 skipped (slow) in ~19 s.
- Slow suite (`-m slow`): 20 deep perft cases passed (209 s).
- ruff check / ruff format --check / mypy --strict: clean.

## Known bugs
None known.

## Next steps
1. Profile-driven optimisation: eval cache, SEE call reduction in qsearch, lazy eval.
2. Self-play match harness (`benchmarks/match.py`) to measure eval/search changes.
3. Finalise docs, README, packaging (sdist/wheel, isolated install, pipx), CI workflow.
