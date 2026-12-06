# Progress

## Current phase
All required phases (0–8) are complete for version 0.1.0. The package is built and verified
locally; it is **not** published, and no remote repository or hosted CI run exists yet.

## Completed
- Phase 0: repo, `.venv` (Python 3.12.3), pyproject (hatchling), ruff/mypy/pytest, docs.
- Phase 1–2: bitboard Position, FEN, legal movegen, make/unmake, Zobrist, draw rules, perft.
  Perft matches 21 reference positions (incl. startpos d6 = 119,060,324); randomized
  differential games vs python-chess and a naive reference generator.
- Phase 3–4: tapered evaluation; PVS/ID/aspiration/TT/qsearch/null move/LMR/futility/LMP/SEE.
  Baseline alpha-beta proven equal to exhaustive minimax; ablation in docs/BENCHMARKS.md.
- Phase 5: SearchLimits/time allocation/adaptive cancellation checks; UCI with worker thread.
- Phase 6: eval cache + quiescence ordering optimisation (measured); self-play harness;
  matches: full eval +108 Elo vs material+PST (CI +6..+231); pruning ablations inconclusive.
- Phase 7: public API (`ferz.Position`, `Engine`, `SearchLimits`, ...), CLI, terminal play.
- Phase 8: sdist + wheel build, `twine check --strict` passes; wheel installed and exercised in
  an isolated venv outside the repo, pipx install (with PIPX_HOME in a temp dir), and sdist
  install all verified; GitHub Actions workflow written (`.github/workflows/ci.yml`).

## Test status (last run, local)
- Fast suite: 340 passed, 22 skipped (slow) in ~30 s.
- Slow suite (`-m slow`): 21 passed (deep perft + isolated wheel install) in 433 s.
- Coverage: 97 % total (core position 98 %, movegen/FEN ~99 %, search 97 %, UCI 91 %).
- ruff check / ruff format --check / mypy --strict: clean.
- Hosted CI: **never executed** (no remote). Windows and Python 3.13 are untested locally.

## Known bugs
None known.

## Known limitations
See README "Known limitations". Strength is unrated; pruning features are kept on node-count
evidence and inconclusive (not negative) match results (docs/DECISIONS.md D12).

## Next steps (optional)
1. Push to a remote (needs owner approval) and confirm CI on Linux/Windows, 3.12/3.13.
2. SPRT-based match testing and Texel tuning of evaluation weights.
3. Counter-move history, internal iterative reductions; profile `generate_moves` further.
4. Re-check the `ferz` name on PyPI before any publication (it was unregistered 2026-12-05).
5. GUI (next planned phase): design references and open decisions are recorded in
   `docs/GUI_DESIGN.md` (2026-12-06). Not started; resolve its open decisions first.
