# Benchmarks

All numbers below were measured on this machine unless stated otherwise:

- Python 3.12.3 (CPython), Linux 5.15 (WSL2, Ubuntu 24.04)
- Intel Core i7-11800H @ 2.30 GHz (16 threads); single-threaded measurements
- Git revision noted per section (`-dirty` = uncommitted changes on top of that revision)

Methodology: scripts in `benchmarks/` print their environment line. Throughput numbers are the
best of 3 runs (`benchmark_movegen.py`) or a single pass over 6 fixed positions
(`benchmarks/_common.py: BENCH_POSITIONS`). Expect ±10 % run-to-run noise on WSL.

## 1. Move generation (`benchmark_movegen.py`) — revision ec82546-dirty

| Metric | Result |
|---|---:|
| `gen_legal` calls | 57,011 calls/s (1.73 M moves/s) |
| make + unmake pairs | 413,741 pairs/s |
| perft startpos d4 (197,281 nodes) | 0.256 s = 770,832 nodes/s |
| perft Kiwipete d3 (97,862 nodes) | 0.074 s = 1,330,599 nodes/s |
| perft CPW pos. 3 d5 (674,624 nodes) | 0.803 s = 840,063 nodes/s |

Perft counts leaves in bulk (`len(gen_legal())` at depth 1), so "nodes/s" is leaf throughput.
The full slow perft suite (`pytest -m slow tests/perft`, 20 cases including startpos depth 6 =
119,060,324 nodes) took 209 s.

## 2. Evaluation (`benchmark_evaluation.py`) — revision ec82546-dirty

| Mode | Throughput |
|---|---:|
| pawn cache cold | 18,212 evals/s (54.9 µs) |
| pawn cache warm | 33,190 evals/s (30.1 µs) |

## 3. Search feature ablation (`benchmark_search.py ablation --depth 4`) — revision ec82546-dirty

Cumulative: each row adds features to the row above. Fixed depth 4, six positions, fresh
16 MB transposition table per position. Lower nodes at equal depth is better only if tactical
tests still pass (they do for the full configuration; see `tests/integration`).

| Configuration | Nodes | Time (s) | NPS |
|---|---:|---:|---:|
| alpha-beta + MVV-LVA (baseline) | 686,117 | 37.86 | 18,124 |
| + quiescence | 271,365 | 13.99 | 19,400 |
| + killers / history | 85,761 | 5.04 | 17,005 |
| + transposition table | 106,311 | 6.42 | 16,557 |
| + PVS + aspiration | 59,669 | 3.16 | 18,912 |
| + check extension | 84,924 | 4.30 | 19,769 |
| + null move | 62,269 | 5.46 | 11,409 |
| + LMR | 59,256 | 3.34 | 17,750 |
| + futility / RFP + LMP | 28,283 | 1.24 | 22,838 |
| + SEE pruning in quiescence | 13,848 | 0.65 | 21,165 |

Observations:
- Quiescence *reduces* the depth-4 tree here: without it, leaf scores swing with hanging
  captures and alpha-beta cuts much less.
- The transposition table does not pay off at depth 4 on these positions (trees are tiny);
  its value shows at larger depths and in iterative deepening across moves.
- Check extension increases nodes by design (tactical accuracy).
- The "+ null move" row's low NPS was not reproducible in isolation and is likely noise; the
  node count went down as expected.
- Overall: 50x fewer nodes and 58x less time than plain alpha-beta at the same depth.

Profile (cProfile, depth 6, CPW position 6): `evaluate` ≈ 33 % of time, `see_ge` ≈ 15 %,
move generation ≈ 16 %, move ordering ≈ 7 %. These are the Phase 6 optimisation targets.

## 4. Optimisation: evaluation cache + single-pass quiescence ordering (commit 078984c)

Changes: bounded static-eval cache keyed by Zobrist hash; quiescence prunes and orders captures
in one pass and runs SEE only when the attacker is worth more than the victim; SEE collects
attackers of both colours with one lookup.

Wall-clock timing on this laptop is noisy (the same run varied 7.3–13.8 s), so the comparison
was run **interleaved, pinned to one core (`taskset -c 3`), 5 rounds**, `benchmark_search.py
fixed-depth --depth 5` (6 positions, fresh TT):

| Version | Nodes (deterministic) | Best time | Median time |
|---|---:|---:|---:|
| before (15fbb5b) | 27,329 | 2.55 s | 2.84 s |
| after | 28,757 | 2.11 s | 2.61 s |

Per-node cost fell by ~20 % (best-of-5); total time by 8–17 %. Node count rose 5 % because
delta pruning now uses the alpha at quiescence-node entry rather than the running alpha.
Eval-cache hit rate at depth 7 on CPW position 6: 33.5 % (16,913 lookups, 11,240 evaluations).

## 5. Self-play matches (`benchmarks/match.py`)

20 balanced openings (4–6 plies), each played with both colours. Adjudication: both sides'
scores beyond ±1000 cp for 4 plies, or the rules (including claimable draws). Elo estimates use
a normal approximation; the 95 % confidence intervals are wide at these game counts, so only
the first result is statistically meaningful.

| Match | Time control | Games | Result (first variant) | Score | Elo (95 % CI) |
|---|---|---:|---|---:|---|
| full eval vs material + PST only | 100 ms/move | 40 | +24 =4 −12 | 0.650 | +108 (+6 … +231) |
| default vs no null move | 100 ms/move | 80 | +34 =13 −33 | 0.506 | +4 (−67 … +76) |
| default vs no LMR | 100 ms/move | 80 | +25 =21 −34 | 0.444 | −39 (−108 … +26) |
| default vs no futility/LMP | 100 ms/move | 80 | +33 =11 −36 | 0.481 | −13 (−86 … +59) |
| default vs no aspiration | 100 ms/move | 80 | +39 =14 −27 | 0.575 | +53 (−17 … +126) |

The full-eval match ran on revision 15fbb5b; the others on 078984c (part of the time
concurrently with a test run, which adds noise but affects both sides equally). At 100 ms/move
ferz reaches only depth 3–4, where selective pruning matters least.

## 6. Transposition-table memory (tracemalloc)

`TranspositionTable(16)` has 131,072 slots (power of two below 16 MiB / 96 B). With every slot
filled with a distinct key and realistic data, traced memory is **10.47 MiB = 83.8 bytes per
entry** (2.0 MiB for the two empty lists, the rest for the 64-bit key and packed-data int
objects). The 96-byte sizing estimate is therefore conservative: a `Hash` setting of N MB
uses at most ≈ 0.66·N MiB once full (rounding down to a power of two can reduce it further).

| default vs no LMR (re-run) | 300 ms/move | 160 | +66 =33 −61 | 0.516 | +11 (−37 … +60) |

The re-run at a longer time control (revision 078984c, nothing else running) did not reproduce
the −39 of the 100 ms match; LMR is kept (see `docs/DECISIONS.md` D12).

## 7. Depth under a fixed time (`benchmark_search.py fixed-time --movetime 3000`) — 078984c-dirty

| Position | Depth | Seldepth | Nodes | NPS | Best |
|---|---:|---:|---:|---:|---|
| startpos | 7 | 20 | 25,822 | 8,601 | g1f3 |
| italian | 7 | 16 | 28,287 | 9,419 | b1c3 |
| kiwipete | 5 | 23 | 21,650 | 7,213 | e2a6 |
| middlegame | 6 | 15 | 18,321 | 6,105 | c3d5 |
| endgame | 8 | 16 | 25,828 | 8,597 | b4f4 |
| rook-ending | 6 | 13 | 21,790 | 7,259 | g2f3 |

This run was on the slow end of this machine's range (compare 10–14 k NPS in §4).

## 8. Desktop application responsiveness (`benchmark_gui.py`), revision b40a4cd-dirty

- **Setup:** a 720×720 board on the offscreen Qt platform, with an infinite search running
  on a second thread (as in the app).
- **Platform:** PySide6 6.12.1 on the machine above.
- **Method:** times are the duration of `QWidget.repaint()`; median / p90 / max over 40–80
  frames.

| Situation | Switch interval | Median | p90 | Max |
|---|---|---:|---:|---:|
| idle, full redraw | 5 ms | 1.58 ms | 1.92 ms | 2.86 ms |
| idle, drag frame (cached base layer) | 5 ms | 0.57 ms | 0.83 ms | 1.04 ms |
| search running, full redraw | 5 ms | 42.6 ms | 64.1 ms | 68.5 ms |
| search running, drag frame | 5 ms | 0.77 ms | 1.07 ms | 6.0 ms |
| search running, select/deselect click | 5 ms | 0.71 ms | 0.83 ms | 5.9 ms |

**Before the base-layer cache:**

- Every repaint was a full redraw: 35–40 ms median during a search (82 ms max).
- Pinned to one core (`taskset`), the effect disappeared, with a 0.75 ms median. It is the
  multi-core GIL convoy described in D18.
- A 0.5 ms switch interval reduced full redraws to about 7 ms.
- But with the GUI repainting continuously, the depth-6 search took about 1.2 s instead of
  0.6–0.7 s, so the cache was chosen instead.

**Main-window event loop:**

- During a 1.5 s engine search, no event-loop pass takes longer than 0.25 s once the window
  has painted.
- This is checked by `tests/gui/test_main_window.py::test_ui_stays_responsive_while_the_engine_thinks`.

**Think time behind the New Game presets.** Six positions from `BENCH_POSITIONS`, fresh
32 MB table:

| Preset | Limit | Mean | Max |
|---|---|---:|---:|
| Quick | depth 3 | 0.04 s | 0.14 s |
| Standard | depth 6 | 0.43 s | 1.17 s |
| Deep | 3 s per move | 3 s | 3 s |

Depth 5 averaged 0.14 s and depth 7 0.80 s (max 2.22 s). Complex middlegames take longer
than these benchmark positions. This run was faster than the §4 timings: the machine was
less loaded.

## 9. Move-quality analysis cost (`benchmark_analysis.py`, `benchmark_gui_analysis.py`)

**Cost per analysed move** (`benchmark_analysis.py 4 5 6 7`, pinned with `taskset -c 3`):
three deterministic depth-3 self-play games (90 moves), each move analysed as the GUI does it
(one engine, reset before every move). Revision 710e506-dirty.

| Analysis depth | Mean | Median | Max | Moves needing the re-check search |
|---:|---:|---:|---:|---:|
| 4 | 0.08 s | 0.07 s | 0.21 s | 2 |
| 5 | 0.16 s | 0.14 s | 0.38 s | 4 |
| 6 | 0.41 s | 0.37 s | 1.29 s | 8 |
| 7 | 0.96 s | 0.83 s | 3.56 s | 11 |

Keeping the transposition table between moves was about 35 % faster (depth 6: mean 0.30 s,
max 0.96 s) but made ratings depend on analysis order, so each move is analysed from a clean
state (D20). The default analysis depth is 6.

**Interference with gameplay** (`benchmark_gui_analysis.py 5`, offscreen, pinned):

- **Preemption latency:** an analysis search is running and a gameplay job is submitted.
  The gameplay job starts after a median of 2.4 ms (max 5.3 ms, 20 samples).
- **Engine reply time:** ten human moves against the engine at depth 5, with 0.3 s
  "thinking" between moves so that analysis is running when the human moves.

| Run | Analysis | Mean reply | Max reply |
|---|---|---:|---:|
| 1 | off | 0.16 s | 0.35 s |
| 2 | on | 0.17 s | 0.36 s |
| 3 | off | 0.15 s | 0.35 s |
| 4 | on | 0.16 s | 0.34 s |

The difference (about 0.01 s) is within run-to-run noise.

## 10. Piece animation and the GIL (Phase 15), revision bf85098-dirty

Measured on the real display (WSLg, Qt platform `wayland`, PySide6 6.12.1), not offscreen. The
scripts are throwaway measurement harnesses; their method is described here so the numbers can
be reproduced.

**Animation smoothness in a game.** The main window plays ten human moves against the engine
at depth 4 with move rating on (depth 6), so analysis and search run while pieces slide.
Frames are counted from the animation's `valueChanged` signal; a 180 ms slide at 60 Hz has
about 11 frames. 20 slides per run; ranges are over 2 runs per configuration, interleaved.

| GIL switch interval | Runner holds back during slides (D24) | Slides with > 1 frame | Frames per slide (median) | Frame gap median | p95 | Max |
|---|---|---:|---:|---:|---:|---:|
| 5 ms (Python default) | no | 10/20 | 2–2.5 | 41–196 ms | 446–568 ms | 485–568 ms |
| 1 ms | no | 12–15/20 | 7–8 | 16–18 ms | 112–191 ms | 186–286 ms |
| 5 ms | yes | 19/20 | 12 | 17 ms | 44–46 ms | 66–76 ms |
| 1 ms | yes (shipped) | 19–20/20 | 12–12.5 | 17 ms | 34–36 ms | 60–69 ms |

With the slow setting (300 ms) and the shipped configuration: 20/20 slides, median 19.5
frames, p95 gap 23.5 ms. A slide that gets no frames at all happens when the move arrives
while a frame is blocked. The board then simply shows the new position.

Engine reply time (from the human's click until the human may move again, which includes the
slide of the human's move) did not get worse: median 0.41–0.43 s without either measure,
0.28–0.29 s with them, because the GUI and the search no longer fight over the GIL during the
slide.

**Repaint cost of the 720×720 board** (median of 40 repaints; 3 runs each, interleaved):

| Switch interval | Idle, cached base | Idle, full redraw | Search running, cached | Search running, full redraw |
|---|---:|---:|---:|---:|
| 5 ms | 0.76–0.82 ms | 1.83–1.91 ms | 0.75–0.79 ms | 39.3–41.4 ms |
| 1 ms | 0.73–1.16 ms | 1.90–3.96 ms | 0.74–0.84 ms | 13.6–17.0 ms |

An animation redraws the base layer twice (when it starts and when it ends) and paints every
other frame from the cache.

**What 1 ms costs the engine.** Depth-6 searches of three positions (start, Italian,
Kiwipete) on a worker thread, while the GUI thread stays idle, repaints drag frames at 60 Hz,
or does full redraws at 60 Hz. Total search time, 2 runs:

| GUI thread | 5 ms | 1 ms |
|---|---:|---:|
| idle (event loop only) | 1.69–1.70 s | 1.75–1.76 s |
| dragging (cached frames, 60 Hz) | 1.83–1.96 s | 1.80–1.92 s |
| full redraws, 60 Hz (only while resizing the window) | 1.93–1.99 s | 2.38–2.43 s |

So the cost is about 3 % when idle, none measurable while dragging, and about 22 % only while
the window is being resized during a search. This is why 1 ms was chosen rather than the
0.5 ms rejected in §8.
