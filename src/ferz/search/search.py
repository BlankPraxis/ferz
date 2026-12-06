"""Alpha-beta search: iterative deepening, PVS, quiescence, transposition table and pruning.

Overview (details in ``docs/ALGORITHMS.md``):

* ``Searcher.run`` performs iterative deepening with aspiration windows around the previous
  iteration's score and keeps the result of the last *completed* iteration (or a better root
  move already proven during an aborted iteration).
* ``_negamax`` is a fail-soft principal-variation search with: transposition-table cutoffs
  (non-PV nodes only), mate-distance pruning, check extension, reverse futility pruning, null-move
  pruning, frontier futility pruning, late-move pruning and late-move reductions.
* ``_qsearch`` resolves captures and queen promotions (all evasions when in check) with
  stand-pat, delta pruning and SEE pruning of losing captures.
* Move ordering: TT move, winning/equal captures by MVV-LVA, queen promotions, two killer moves
  per ply, quiet moves by a history table, then losing captures and under-promotions.

Every pruning feature can be switched off through ``SearchConfig`` so that its effect can be
measured (``benchmarks/benchmark_search.py``) and so that the plain alpha-beta core can be checked
against an exhaustive minimax in the tests.

Cancellation: ``SearchAborted`` is raised from the node counter checkpoint. The searcher works on
its own copy of the position, so an abort that unwinds the stack mid-move is harmless.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from ferz.core.constants import PAWN, QUEEN
from ferz.core.move import move_to_uci
from ferz.core.position import Position
from ferz.evaluation.evaluator import evaluate
from ferz.search.limits import SearchInfo, SearchLimits, SearchResult, TimeBudget
from ferz.search.ordering import SEE_VALUES, see_ge
from ferz.search.transposition import (
    BOUND_EXACT,
    BOUND_LOWER,
    BOUND_UPPER,
    TranspositionTable,
)

MAX_PLY: Final = 128
MAX_DEPTH: Final = 100
INF: Final = 32001
MATE: Final = 32000
MATE_BOUND: Final = MATE - 2 * MAX_PLY
"""Scores with absolute value >= MATE_BOUND are mate scores."""

_SCORE_TT: Final = 6_000_000
_SCORE_GOOD_CAPTURE: Final = 4_000_000
_SCORE_PROMOTION: Final = 3_900_000
_SCORE_KILLER_1: Final = 3_000_000
_SCORE_KILLER_2: Final = 2_900_000
_SCORE_QUIET: Final = 1_000_000  # + history (bounded to +-HISTORY_MAX)
_SCORE_BAD_CAPTURE: Final = 100_000
HISTORY_MAX: Final = 16384
EVAL_CACHE_SIZE: Final = 1 << 16
CHECK_PERIOD: Final = 0.005
"""Target seconds between stop/deadline checks (the node interval adapts to the speed)."""
CHECK_MIN: Final = 8
CHECK_MAX: Final = 1024

_RFP_MARGIN: Final = 85
_FUTILITY_MARGIN: Final = (0, 140, 280)
_LMP_COUNT: Final = (0, 5, 9, 15)
_DELTA_MARGIN: Final = 200
_ASPIRATION_WINDOW: Final = 30

_LMR: Final = [
    [0 if d < 1 or i < 1 else int(0.6 + math.log(d) * math.log(i) / 2.3) for i in range(64)]
    for d in range(MAX_DEPTH + 2)
]

_MOVE_MASK: Final = 0x1FFFF


class SearchAborted(Exception):  # noqa: N818 - control flow, not an error
    """Raised inside the search when a stop condition is met."""


@dataclass(frozen=True, slots=True)
class SearchConfig:
    """Feature switches; all enabled by default. Disable to measure or to test the core."""

    transposition_table: bool = True
    quiescence: bool = True
    pvs: bool = True
    aspiration: bool = True
    null_move: bool = True
    late_move_reductions: bool = True
    futility: bool = True  # reverse futility + frontier futility
    late_move_pruning: bool = True
    check_extension: bool = True
    killers: bool = True
    history: bool = True
    see_pruning: bool = True  # quiescence: skip captures that lose material by SEE


BASELINE_CONFIG: Final = SearchConfig(
    transposition_table=False,
    quiescence=False,
    pvs=False,
    aspiration=False,
    null_move=False,
    late_move_reductions=False,
    futility=False,
    late_move_pruning=False,
    check_extension=False,
    killers=False,
    history=False,
    see_pruning=False,
)
"""Plain alpha-beta negamax with MVV-LVA ordering only (used for tests and comparisons)."""


def mate_in_moves(score: int) -> int | None:
    """Convert a mate score into moves (positive: we mate, negative: we get mated)."""
    if score >= MATE_BOUND:
        return (MATE - score + 1) // 2
    if score <= -MATE_BOUND:
        return -((MATE + score) // 2)
    return None


InfoCallback = Callable[[SearchInfo], None]
Evaluator = Callable[[Position], int]


class Searcher:
    """Runs searches on a private copy of a position. Not thread-safe; one search at a time."""

    def __init__(
        self,
        tt: TranspositionTable | None = None,
        config: SearchConfig | None = None,
        evaluator: Evaluator = evaluate,
    ) -> None:
        self.tt = tt if tt is not None else TranspositionTable()
        self.config = config if config is not None else SearchConfig()
        self.evaluate = evaluator
        self.pos = Position()
        self.nodes = 0
        self.seldepth = 0
        self.killers: list[list[int]] = [[0, 0] for _ in range(MAX_PLY + 2)]
        self.history: list[list[int]] = [[0] * 64 for _ in range(15)]
        self.pv_table: list[list[int]] = [[] for _ in range(MAX_PLY + 2)]
        self._stop: threading.Event | None = None
        self._start = 0.0
        self._hard_deadline: float | None = None
        self._node_limit: int | None = None
        self._next_check = 0
        self.root_moves: list[int] = []
        self._iter_best: tuple[int, int, list[int]] | None = None
        # Static evaluations keyed by Zobrist hash (the side to move is part of the key).
        self.eval_cache: dict[int, int] = {}

    def clear_heuristics(self) -> None:
        self.killers = [[0, 0] for _ in range(MAX_PLY + 2)]
        self.history = [[0] * 64 for _ in range(15)]
        self.eval_cache = {}

    def _static_eval(self, pos: Position) -> int:
        """Evaluation through a bounded cache (cleared wholesale when full)."""
        cache = self.eval_cache
        key = pos.hash
        value = cache.get(key)
        if value is None:
            value = self.evaluate(pos)
            if len(cache) >= EVAL_CACHE_SIZE:
                cache.clear()
            cache[key] = value
        return value

    # ------------------------------------------------------------------------ driver

    def run(
        self,
        position: Position,
        limits: SearchLimits,
        budget: TimeBudget | None = None,
        stop_event: threading.Event | None = None,
        on_info: InfoCallback | None = None,
    ) -> SearchResult:
        """Search ``position`` (which is not modified) within ``limits``."""
        self._start = time.perf_counter()
        budget = budget or TimeBudget(None, None)
        self.pos = pos = position.copy()
        self.nodes = 0
        self.seldepth = 0
        self._stop = stop_event
        self._hard_deadline = None if budget.hard is None else self._start + budget.hard
        soft_deadline = None if budget.soft is None else self._start + budget.soft
        self._node_limit = limits.nodes
        self._next_check = min(CHECK_MIN, limits.nodes) if limits.nodes else CHECK_MIN
        self.tt.new_search()
        for ply_killers in self.killers:
            ply_killers[0] = ply_killers[1] = 0
        # Age the history table so old information fades between searches.
        self.history = [[v // 4 for v in row] for row in self.history]

        root_moves = pos.gen_legal()
        if not root_moves:
            score = -MATE if pos.in_check() else 0
            return SearchResult(
                None, score, mate_in_moves(score) if score else None, 0, 0, [], 0, 0.0, 0
            )
        self.root_moves = self._order(root_moves, 0, self._tt_move(pos.hash))

        max_depth = min(limits.depth or MAX_DEPTH, MAX_DEPTH)
        best_move = self.root_moves[0]
        best_score = 0
        best_pv = [best_move]
        completed_depth = 0
        stopped = False
        score = 0
        timed = budget.soft is not None or budget.hard is not None
        for depth in range(1, max_depth + 1):
            self._iter_best = None
            try:
                score = self._aspiration(depth, score)
            except SearchAborted:
                stopped = True
                partial = self._partial_iteration_result()
                if partial is not None:
                    best_move, best_score, best_pv = partial
                break
            completed_depth = depth
            best_move = self.root_moves[0]
            best_score = score
            best_pv = self._pv_line()
            if on_info is not None:
                on_info(self._info(depth, best_score, best_pv))
            if self._should_stop_iterating(depth, best_score, limits, soft_deadline):
                break
            if timed and len(self.root_moves) == 1 and depth >= 4:
                break  # only move: no point spending clock time

        elapsed = time.perf_counter() - self._start
        nps = int(self.nodes / elapsed) if elapsed > 0 else 0
        return SearchResult(
            best_move=move_to_uci(best_move),
            score=best_score,
            mate=mate_in_moves(best_score),
            depth=completed_depth,
            seldepth=self.seldepth,
            principal_variation=[move_to_uci(m) for m in best_pv],
            nodes=self.nodes,
            time=elapsed,
            nps=nps,
            stopped=stopped,
        )

    def _partial_iteration_result(self) -> tuple[int, int, list[int]] | None:
        """Best root move proven during an aborted iteration (it beat the previous best)."""
        return self._iter_best

    def _should_stop_iterating(
        self, depth: int, score: int, limits: SearchLimits, soft_deadline: float | None
    ) -> bool:
        if soft_deadline is not None and time.perf_counter() >= soft_deadline:
            return True
        if limits.mate is not None:
            mate = mate_in_moves(score)
            if mate is not None and 0 < mate <= limits.mate:
                return True
        # A forced mate found at this depth cannot be improved much further.
        mate = mate_in_moves(score)
        return mate is not None and depth >= 2 * abs(mate) + 2 and not limits.infinite

    def _aspiration(self, depth: int, previous: int) -> int:
        if not self.config.aspiration or depth < 4 or abs(previous) >= MATE_BOUND:
            return self._root(depth, -INF, INF)
        window = _ASPIRATION_WINDOW
        alpha = max(previous - window, -INF)
        beta = min(previous + window, INF)
        while True:
            score = self._root(depth, alpha, beta)
            if score <= alpha:
                beta = (alpha + beta) // 2
                alpha = max(score - window, -INF)
            elif score >= beta:
                beta = min(score + window, INF)
            else:
                return score
            window *= 2
            if window > 1000:
                alpha, beta = -INF, INF

    def _info(self, depth: int, score: int, pv: list[int]) -> SearchInfo:
        elapsed = time.perf_counter() - self._start
        return SearchInfo(
            depth=depth,
            seldepth=self.seldepth,
            score=score,
            mate=mate_in_moves(score),
            nodes=self.nodes,
            time=elapsed,
            nps=int(self.nodes / elapsed) if elapsed > 0 else 0,
            hashfull=self.tt.hashfull() if self.config.transposition_table else 0,
            pv=[move_to_uci(m) for m in pv],
        )

    def _pv_line(self) -> list[int]:
        """The principal variation from the PV table, verified move by move for legality."""
        pv = self.pv_table[0]
        pos = self.pos.copy()
        line = []
        for move in pv:
            if move not in pos.gen_legal():
                break
            pos.make(move)
            line.append(move)
        return line or [self.root_moves[0]]

    def _tt_move(self, key: int) -> int:
        if not self.config.transposition_table:
            return 0
        data = self.tt.probe(key)
        return data & _MOVE_MASK if data is not None else 0

    def _checkpoint(self) -> None:
        """Check stop conditions; called when ``nodes`` reaches ``_next_check``.

        The interval adapts to the measured speed so the clock is consulted roughly every
        ``CHECK_PERIOD`` seconds whether the search runs at 1k or 50k nodes per second.
        A node limit is always hit exactly.
        """
        if self._stop is not None and self._stop.is_set():
            raise SearchAborted
        now = time.perf_counter()
        if self._hard_deadline is not None and now >= self._hard_deadline:
            raise SearchAborted
        elapsed = now - self._start
        interval = int(self.nodes / elapsed * CHECK_PERIOD) if elapsed > 0 else CHECK_MIN
        if interval < CHECK_MIN:
            interval = CHECK_MIN
        elif interval > CHECK_MAX:
            interval = CHECK_MAX
        if self._node_limit is not None:
            if self.nodes >= self._node_limit:
                raise SearchAborted
            self._next_check = min(self.nodes + interval, self._node_limit)
        else:
            self._next_check = self.nodes + interval

    # ------------------------------------------------------------------------ ordering

    def _order(self, moves: list[int], ply: int, tt_move: int) -> list[int]:
        """Sort moves best-first. Scores are packed into the high bits of the sort key."""
        board = self.pos.board
        history = self.history
        killer_1, killer_2 = self.killers[ply]
        keys = []
        for move in moves:
            if move == tt_move:
                score = _SCORE_TT
            else:
                to = (move >> 6) & 63
                victim = board[to] & 7
                promotion = (move >> 12) & 7
                if victim or move >> 15 == 3:
                    attacker = board[move & 63] & 7
                    victim_value = SEE_VALUES[victim] if victim else SEE_VALUES[PAWN]
                    mvv_lva = victim_value * 8 - attacker
                    if (
                        promotion == QUEEN
                        or victim_value >= SEE_VALUES[attacker]
                        or see_ge(self.pos, move, 0)
                    ):
                        score = _SCORE_GOOD_CAPTURE + mvv_lva
                    else:
                        score = _SCORE_BAD_CAPTURE + mvv_lva
                elif promotion:
                    score = _SCORE_PROMOTION if promotion == QUEEN else promotion
                elif move == killer_1:
                    score = _SCORE_KILLER_1
                elif move == killer_2:
                    score = _SCORE_KILLER_2
                else:
                    score = _SCORE_QUIET + history[board[move & 63]][to]
            keys.append(score << 17 | move)
        keys.sort(reverse=True)
        return [key & _MOVE_MASK for key in keys]

    def _update_quiet_stats(self, move: int, ply: int, depth: int, tried: list[int]) -> None:
        if self.config.killers:
            killers = self.killers[ply]
            if killers[0] != move:
                killers[1] = killers[0]
                killers[0] = move
        if self.config.history:
            board = self.pos.board
            history = self.history
            bonus = min(depth * depth, 400)
            row = history[board[move & 63]]
            to = (move >> 6) & 63
            row[to] += bonus - row[to] * bonus // HISTORY_MAX
            for other in tried:
                row = history[board[other & 63]]
                to = (other >> 6) & 63
                row[to] -= bonus + row[to] * bonus // HISTORY_MAX

    # ------------------------------------------------------------------------ root

    def _root(self, depth: int, alpha: int, beta: int) -> int:
        pos = self.pos
        config = self.config
        self.pv_table[0] = []
        self.nodes += 1
        best = -INF
        alpha_orig = alpha
        moves = self.root_moves
        for index, move in enumerate(moves):
            pos.make(move)
            gives_check = pos.in_check()
            new_depth = depth - 1
            if gives_check and config.check_extension:
                new_depth += 1
            if index == 0 or not config.pvs:
                score = -self._negamax(new_depth, -beta, -alpha, 1, True)
            else:
                # No reductions at the root: every root move gets a full-depth null window.
                score = -self._negamax(new_depth, -alpha - 1, -alpha, 1, True)
                if alpha < score < beta:
                    score = -self._negamax(new_depth, -beta, -alpha, 1, True)
            pos.unmake()
            if score > best:
                best = score
                if score > alpha:
                    alpha = score
                    self.pv_table[0] = [move, *self.pv_table[1]]
                    # Move the new best to the front so the next iteration searches it first.
                    moves.insert(0, moves.pop(index))
                    self._iter_best = (move, score, self.pv_table[0][:])
                    if score >= beta:
                        break
        if config.transposition_table and best > alpha_orig:
            bound = BOUND_LOWER if best >= beta else BOUND_EXACT
            self.tt.store(pos.hash, depth, bound, _to_tt(best, 0), moves[0])
        return best

    # ------------------------------------------------------------------------ interior nodes

    def _negamax(self, depth: int, alpha: int, beta: int, ply: int, can_null: bool) -> int:
        pos = self.pos
        config = self.config
        if depth <= 0:
            if config.quiescence:
                return self._qsearch(alpha, beta, ply)
            self.nodes += 1
            if self.nodes >= self._next_check:
                self._checkpoint()
            if _is_draw(pos):
                return 0
            if not pos.gen_legal():
                return -MATE + ply if pos.in_check() else 0
            return self.evaluate(pos)

        self.nodes += 1
        if self.nodes >= self._next_check:
            self._checkpoint()
        self.pv_table[ply] = []
        if ply > self.seldepth:
            self.seldepth = ply
        pv_node = beta - alpha > 1

        # Draws by rule (the root is never scored as a draw so a move is always returned).
        if _is_draw(pos):
            return 0
        # Mate-distance pruning.
        if alpha < -MATE + ply:
            alpha = -MATE + ply
        if beta > MATE - ply - 1:
            beta = MATE - ply - 1
        if alpha >= beta:
            return alpha
        if ply >= MAX_PLY - 1:
            return self.evaluate(pos)

        in_check = pos.in_check()
        if in_check and config.check_extension:
            depth += 1

        key = pos.hash
        tt_move = 0
        if config.transposition_table:
            data = self.tt.probe(key)
            if data is not None:
                tt_move = data & _MOVE_MASK
                if not pv_node and (data >> 19) & 0xFF >= depth:
                    score = _from_tt((data >> 35) - (1 << 15), ply)
                    bound = (data >> 17) & 3
                    if (
                        bound == BOUND_EXACT
                        or (bound == BOUND_LOWER and score >= beta)
                        or (bound == BOUND_UPPER and score <= alpha)
                    ):
                        return score

        static_eval = -INF if in_check else self._static_eval(pos)

        if not pv_node and not in_check:
            # Reverse futility pruning: far above beta at shallow depth -> assume a cutoff.
            if (
                config.futility
                and depth <= 6
                and static_eval - _RFP_MARGIN * depth >= beta
                and abs(beta) < MATE_BOUND
            ):
                return static_eval
            # Null-move pruning (not in pawn-only endings: zugzwang risk).
            if (
                config.null_move
                and can_null
                and depth >= 3
                and static_eval >= beta
                and pos.phase > 0
                and abs(beta) < MATE_BOUND
            ):
                reduction = 3 + depth // 6
                pos.make_null()
                score = -self._negamax(depth - 1 - reduction, -beta, -beta + 1, ply + 1, False)
                pos.unmake_null()
                if score >= beta:
                    return beta if score >= MATE_BOUND else score

        moves = pos.gen_legal()
        if not moves:
            return -MATE + ply if in_check else 0
        moves = self._order(moves, ply, tt_move)

        board = pos.board
        best = -INF
        best_move = 0
        alpha_orig = alpha
        quiets_tried: list[int] = []
        prune_quiets = not pv_node and not in_check and depth <= 3 and abs(alpha) < MATE_BOUND
        killers = self.killers[ply]
        for index, move in enumerate(moves):
            # Quiet = not a capture (incl. en passant) and not a promotion.
            is_quiet = not board[(move >> 6) & 63] and not (move >> 12) & 7 and move >> 15 != 3
            if is_quiet and prune_quiets and best > -MATE_BOUND:
                if config.late_move_pruning and len(quiets_tried) >= _LMP_COUNT[depth]:
                    continue
                futile = (
                    config.futility
                    and depth <= 2
                    and static_eval + _FUTILITY_MARGIN[depth] <= alpha
                )
                if futile:
                    pos.make(move)
                    gives_check = pos.in_check()
                    pos.unmake()
                    if not gives_check:
                        continue

            pos.make(move)
            gives_check = pos.in_check()
            new_depth = depth - 1
            if index == 0 or not config.pvs:
                score = -self._negamax(new_depth, -beta, -alpha, ply + 1, True)
            else:
                reduction = 0
                if (
                    config.late_move_reductions
                    and depth >= 3
                    and index >= 2
                    and is_quiet
                    and not in_check
                    and not gives_check
                    and move != killers[0]
                    and move != killers[1]
                ):
                    reduction = _LMR[depth][index if index < 64 else 63]
                    if pv_node:
                        reduction -= 1
                    reduction = min(reduction, new_depth - 1)
                    if reduction < 0:
                        reduction = 0
                score = -self._negamax(new_depth - reduction, -alpha - 1, -alpha, ply + 1, True)
                if reduction and score > alpha:
                    score = -self._negamax(new_depth, -alpha - 1, -alpha, ply + 1, True)
                if alpha < score < beta:
                    score = -self._negamax(new_depth, -beta, -alpha, ply + 1, True)
            pos.unmake()

            if score > best:
                best = score
                best_move = move
                if score > alpha:
                    alpha = score
                    if pv_node:
                        self.pv_table[ply] = [move, *self.pv_table[ply + 1]]
                    if score >= beta:
                        if is_quiet:
                            self._update_quiet_stats(move, ply, depth, quiets_tried)
                        break
            if is_quiet:
                quiets_tried.append(move)

        if config.transposition_table:
            if best >= beta:
                bound = BOUND_LOWER
            elif best > alpha_orig:
                bound = BOUND_EXACT
            else:
                bound = BOUND_UPPER
            self.tt.store(key, depth, bound, _to_tt(best, ply), best_move)
        return best

    # ------------------------------------------------------------------------ quiescence

    def _qsearch(self, alpha: int, beta: int, ply: int) -> int:
        pos = self.pos
        self.nodes += 1
        if self.nodes >= self._next_check:
            self._checkpoint()
        if ply > self.seldepth:
            self.seldepth = ply
        self.pv_table[ply] = []
        if ply >= MAX_PLY - 1:
            return self.evaluate(pos)

        if pos.in_check():
            moves = pos.gen_legal()
            if not moves:
                return -MATE + ply
            best = -INF
            moves = self._order(moves, ply, 0)
        else:
            stand_pat = self._static_eval(pos)
            if stand_pat >= beta:
                return stand_pat
            if stand_pat > alpha:
                alpha = stand_pat
            best = stand_pat
            moves = self._noisy_moves(stand_pat, alpha)

        for move in moves:
            pos.make(move)
            score = -self._qsearch(-beta, -alpha, ply + 1)
            pos.unmake()
            if score > best:
                best = score
                if score > alpha:
                    alpha = score
                    if score >= beta:
                        break
        return best

    def _noisy_moves(self, stand_pat: int, alpha: int) -> list[int]:
        """Captures and queen promotions for quiescence, pruned and ordered in one pass.

        Delta pruning drops captures that cannot raise alpha even if the victim is won for
        free; SEE pruning drops captures that lose material. SEE is only computed when the
        attacker is worth more than the victim (otherwise the exchange cannot lose).
        """
        pos = self.pos
        board = pos.board
        see_pruning = self.config.see_pruning
        threshold = alpha - stand_pat - _DELTA_MARGIN
        keys = []
        for move in pos.gen_noisy():
            victim_value = SEE_VALUES[board[(move >> 6) & 63] & 7 or PAWN]  # empty: en passant
            attacker_value = SEE_VALUES[board[move & 63] & 7]
            if (move >> 12) & 7:
                key = 9000 + victim_value
            else:
                if victim_value <= threshold:
                    continue
                if see_pruning and attacker_value > victim_value and not see_ge(pos, move, 0):
                    continue
                key = victim_value * 8 - attacker_value + 1000
            keys.append(key << 17 | move)
        keys.sort(reverse=True)
        return [key & _MOVE_MASK for key in keys]


def _is_draw(pos: Position) -> bool:
    """Search-time draw: 50-move rule, any repetition, or no mating material at all."""
    if pos.halfmove >= 100 or pos.is_repetition():
        return True
    bb = pos.bb
    return pos.phase <= 1 and not (bb[PAWN] | bb[PAWN | 8])


def _to_tt(score: int, ply: int) -> int:
    if score >= MATE_BOUND:
        return score + ply
    if score <= -MATE_BOUND:
        return score - ply
    return score


def _from_tt(score: int, ply: int) -> int:
    if score >= MATE_BOUND:
        return score - ply
    if score <= -MATE_BOUND:
        return score + ply
    return score


__all__ = [
    "BASELINE_CONFIG",
    "INF",
    "MATE",
    "MATE_BOUND",
    "SearchAborted",
    "SearchConfig",
    "Searcher",
    "mate_in_moves",
]
