# Algorithms

## Move generation
See `docs/ARCHITECTURE.md` and the module docstring of `ferz/core/movegen.py`. In short:
checkers and absolute pins are computed once per node from precomputed attack tables; every
generated move is legal. King moves, castling transit squares and en passant are verified by
explicit attack tests on a modified occupancy.

**Perft** counts leaf nodes of the legal move tree; the last ply is bulk-counted. It is the
primary correctness check for move generation (21 reference positions, depth up to 7).

## Zobrist hashing
64-bit keys from a seeded PRNG for (piece, square), side to move, the 16 castling-rights
combinations and the 8 en-passant files. Updated incrementally in `make`; `unmake` restores the
saved key. The en-passant file is only hashed when an en-passant capture is legal, so positions
that are identical for repetition purposes have identical keys.

Repetition detection compares the current key with keys of earlier positions with the same side
to move, back to the last irreversible move (pawn move or capture, i.e. the halfmove clock).
The transposition table is keyed by the same hash; it ignores move counters and history, so a TT
score may come from a line where repetition/50-move status differed. This is a standard,
accepted inaccuracy ("graph history interaction"); its effect is limited because draws by rule
are checked before probing the table.

## Evaluation (`ferz/evaluation/`)
Tapered evaluation: every term has a middlegame (mg) and an endgame (eg) value, combined as
`(mg * phase + eg * (24 - phase)) / 24`, where the phase counts minor pieces 1, rooks 2,
queens 4 (24 = all pieces on the board).

| Term | Notes |
|---|---|
| Material + piece-square tables | Incremental in `Position.make`/`unmake` |
| Pawn structure | isolated, doubled, connected (phalanx or protected), passed pawns by rank; cached per (white pawns, black pawns) |
| Passed pawn with free path | extra endgame bonus when no piece blocks the path |
| Mobility | per piece type, counting squares not occupied by own pieces and not attacked by enemy pawns |
| Bishop pair, rooks on open/semi-open files | |
| King safety | pawn shield in front of the king; attack units of enemy pieces hitting the king zone (counted from two attackers) |
| Endgame scaling | without pawns, an advantage of at most a minor piece is scaled to 1/8 |
| Mop-up | lone king: drive it to the edge, bring the attacking king closer |
| Tempo | +10 for the side to move |

Scores are White-relative internally and returned relative to the side to move.

## Search (`ferz/search/search.py`)
- **Negamax alpha-beta, fail-soft.** Scores are always from the side to move's view.
- **Mate scores**: `MATE - ply` for delivering mate, so shorter mates score higher and longer
  defences are preferred when losing. Mate-distance pruning narrows the window accordingly.
- **Draws in search**: 50-move rule, *any* earlier occurrence of the position (twofold),
  or bare kings / single minor piece score 0. The root is never scored as a draw.
- **Iterative deepening**: depth 1, 2, 3, … The result of the last completed iteration is kept;
  if an iteration is aborted after a root move already beat the previous best, that move is used.
- **Aspiration windows** (depth ≥ 4): ±30 cp around the previous score, widening ×2 on failure,
  falling back to a full window after 1000 cp.
- **Principal variation search**: the first move gets the full window, later moves a null window
  and are re-searched only if they beat alpha.
- **Transposition table**: probed at every interior node; cutoffs only at non-PV nodes and only
  if the stored depth suffices; the stored move is always searched first. Mate scores are
  converted between root-relative and node-relative on store/probe.
- **Quiescence search**: stand pat (when not in check), captures and queen promotions; all
  evasions when in check (so mates in quiescence are detected). Delta pruning and SEE pruning of
  losing captures.
- **Move ordering**: TT move → captures that do not lose material (MVV-LVA; SEE decides when the
  attacker is worth more than the victim) and queen promotions → killer moves (2 per ply) →
  quiet moves by history heuristic (with gravity: `h += bonus - h·|bonus|/16384`) → losing
  captures and under-promotions.
- **Check extension**: +1 ply when the side to move is in check.
- **Null-move pruning**: at non-PV nodes, not in check, depth ≥ 3, static eval ≥ beta and with
  non-pawn material (zugzwang guard): search the null move at depth − 1 − (3 + depth/6).
- **Reverse futility pruning**: depth ≤ 6, static eval − 85·depth ≥ beta → return eval.
- **Futility pruning**: depth ≤ 2, quiet moves that do not give check are skipped when static
  eval + margin (140 / 280) ≤ alpha.
- **Late move pruning**: at depth ≤ 3, after 5/9/15 quiet moves, remaining quiets are skipped.
- **Late move reductions**: quiet, non-killer, non-checking moves after the second at depth ≥ 3
  are reduced by `0.6 + ln(depth)·ln(index)/2.3` plies (one less at PV nodes) and re-searched at
  full depth if they beat alpha.

## Static exchange evaluation (`ferz/search/ordering.py`)
`see_ge(move, threshold)` decides whether the capture sequence on the target square, with both
sides always recapturing with their least valuable attacker (x-rays revealed as pieces leave),
gains at least `threshold`. It uses the swap-list idea with an early exit, so it answers a
yes/no question without computing the exact value. Pins are ignored.

## Time management (`ferz/search/limits.py`)
The searcher receives two deadlines. *Soft*: no new iteration is started after it. *Hard*: the
running iteration is aborted (checked about every 5 ms: the node interval between checks adapts to the measured speed; `time.perf_counter`). With a clock, the
target per move is `remaining / movestogo + 0.75·increment` (movestogo defaults to 30); soft =
60 % of the target, hard = 3× the target, both capped at 40 % of the remaining time (80 % when
`movestogo` is 1). `movetime` sets both deadlines; `infinite` sets none.

## Move-quality analysis (`ferz/analysis.py`)

Used by the desktop application to rate played moves. Everything comes from ferz's own search;
no other engine is involved.

**Method.** For a move *m* played from position *P* by the *mover*, with analysis depth *D*:

1. Search *P* to depth *D* (the **root search**): the engine's move *b* and its score.
2. If *m* = *b*, the move is **Best**; no other search is made.
3. Otherwise search the position after *m* to depth *D − 1* (the **child search**: one ply has
   already been played) and convert its score to the mover's point of view.
4. If *m* scores worse than *b*, classify the difference (below).
5. If *m* scores *at least as well* as *b*, the two numbers came from searches of different
   depth and are not directly comparable. *b* is then re-scored with the same child search.
   If *m* still scores at least as well, it is a **verified tied alternative** (Best);
   otherwise the like-for-like difference is used. When the root and child searches
   disagreed by more than 50 cp, or on whether there is a mate, the result is flagged
   **low confidence** and the review panel says so.

The gameplay search can stand in for step 1 only when it is exactly the same budget (fixed
depth *D*, completed). The analysis engine is separate from the opponent's and is reset before
every move (0.2 ms), so a rating depends only on the game, the move and the depth, not on which
moves were analysed before or in what order.

**Score perspective.** Engine scores are relative to the side to move. The child score *s*
(for the opponent, now to move) becomes, for the mover:

| child score | mover's score |
|---|---|
| *c* centipawns | −*c* |
| opponent is mated in *k* | mover mates in *k + 1* (the move just played counts) |
| opponent mates in *n* | mover is mated in *n* |

`Score` keeps mate distances separate from centipawns; mate scores are never subtracted.
A move that mates on the board needs no child search (mate in 1); one that stalemates or
reaches an automatic draw scores 0.

**Centipawn loss and thresholds** (`Thresholds`, all configurable; boundaries inclusive):

| CPL | Class |
|---:|---|
| engine's move or verified tie | Best |
| 0–20 | Excellent |
| 21–60 | Good |
| 61–120 | Inaccuracy |
| 121–250 | Mistake |
| > 250 | Blunder |

`CPL = max(0, clamp(best) − clamp(played))`, with both scores clamped to ±1000 cp first, so
that going from +15 to +9 in a won position is not called a blunder. These are ferz's own
heuristics; they do not reproduce any commercial classification.

**Mate rules** (mover's point of view):

| Best move | Played move | Class |
|---|---|---|
| mates in *n* | mates in ≤ *n* | Best |
| mates in *n* | mates in *n*+1 … *n*+2 / later | Excellent / Good |
| mates in *n* | no mate, ≥ +5.00 / ≥ +2.00 / less | Inaccuracy / Mistake / Blunder ("missed a forced mate") |
| mates in *n* | is mated | Blunder |
| is mated in *n* | is mated in ≥ *n* / sooner | Best / Inaccuracy |
| is mated in *n* | no mate found | Best (the mate is unavoidable; the child search is shallower) |
| no mate | is mated | Blunder ("allows a forced mate"); Mistake if already ≤ −10.00 |
| no mate | mates | Best (found a mate the root search missed) |

**Limitations.**
- Root (depth *D*) and child (depth *D − 1*) searches are only approximately comparable:
  pruning, extensions and the transposition table make them follow different paths. The
  re-check in step 5 covers the case where this would make a move look better than the
  engine's choice, not the opposite one.
- ferz searches roughly 6–14 k nodes/s, so the default depth 6 is shallow. Tactics beyond the
  horizon are missed, and a move can be rated by what ferz *thinks* rather than by the truth.
- Ratings are centipawn-based. They say how much evaluation was lost, not how hard the move
  was to find. Brilliant / great / book / missed-win classes are not implemented.
- In decided positions the clamp keeps ratings sensible, but the ±1000 cp boundary is a
  heuristic, not a calibrated one.

**Evaluation bar.** White's share of the bar is `0.5 + 0.5·tanh(cp / 400)`, kept within
[0.05, 0.95]; a forced mate fills it (+1.00 → 62 %, +3.00 → 82 %). This is a display mapping
of the evaluation, **not** a winning probability. The bar shows the evaluation of the
*displayed* position: the deepest stored search of it (gameplay root, analysis root at depth
*D*, or analysis child at depth *D − 1*), the running gameplay search for the live position,
or the game result in a finished position; otherwise it is dimmed and shows "…" (pending) or
"-" (unavailable). Mate display: `M3` means White mates in 3, `-M2` that Black mates in 2,
counted in moves of the mating side from the displayed position.
