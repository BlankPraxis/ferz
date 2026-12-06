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
