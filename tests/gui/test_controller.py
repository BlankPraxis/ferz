"""GameController: turns, colours, undo/restart/resign, review cursor and stale-result handling.

Concurrency cases use ``ScriptedEngine``: its searches block until the test releases them and
can ignore the stop event, which reproduces "a result arrives late" deterministically.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from ferz import BLACK, WHITE, FenError, Position, SearchLimits, SearchResult
from ferz.gui.controller import GameController
from ferz.gui.session import EndReason, GameResult
from ferz.gui.settings import EngineSettings, GameSetup, SearchMode
from tests.gui.conftest import process_events, wait_until

FAST = EngineSettings(mode=SearchMode.DEPTH, depth=2, hash_mb=1)


class ScriptedEngine:
    """Stands in for ``Engine``: returns scripted moves when released by the test."""

    def __init__(self, ignore_stop: bool = False) -> None:
        self.ignore_stop = ignore_stop
        self.started = threading.Semaphore(0)
        self.releases: list[tuple[str, int]] = []  # (move, score) handed out in order
        self.release_event = threading.Event()
        self.searched: list[str] = []  # FENs searched
        self.limits: list[SearchLimits] = []

    def release(self, move: str, score: int = 0) -> None:
        self.releases.append((move, score))
        self.release_event.set()

    def wait_started(self) -> None:
        assert self.started.acquire(timeout=5), "search did not start"

    def search(
        self,
        position: Position,
        limits: SearchLimits | None = None,
        *,
        on_info: Callable[[object], None] | None = None,
        stop_event: threading.Event | None = None,
    ) -> SearchResult:
        self.searched.append(position.fen())
        self.limits.append(limits or SearchLimits())
        self.started.release()
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if self.releases:
                move, score = self.releases.pop(0)
                self.release_event.clear()
                return SearchResult(move, score, None, 1, 1, [move], 1, 0.0, 0, False)
            if stop_event is not None and stop_event.is_set() and not self.ignore_stop:
                legal = position.legal_moves()[0]
                return SearchResult(legal, 0, None, 1, 1, [legal], 1, 0.0, 0, True)
            self.release_event.wait(0.01)
        raise TimeoutError("scripted search was never released")

    def new_game(self) -> None:
        pass

    def set_hash_size(self, size: int) -> None:
        pass


@pytest.fixture
def controller(qapp: QApplication) -> Iterator[GameController]:
    c = GameController(FAST)
    yield c
    c.shutdown()


def scripted(controller: GameController, ignore_stop: bool = False) -> ScriptedEngine:
    engine = ScriptedEngine(ignore_stop)
    controller._engine = engine  # type: ignore[assignment]
    return engine


def ucis(controller: GameController) -> list[str]:
    return [r.uci for r in controller.session.records]


def thinking(controller: GameController) -> bool:
    return controller.thinking


# ---------------------------------------------------------------------------------- real engine


def test_play_as_white_against_the_real_engine(controller: GameController) -> None:
    controller.new_game(GameSetup(WHITE))
    assert controller.can_move() and not thinking(controller)
    assert controller.board_state().legal_moves == frozenset(Position().legal_moves())
    assert controller.human_move("e2e4")
    assert thinking(controller) and not controller.can_move()
    assert not controller.board_state().legal_moves  # board locked while the engine thinks
    wait_until(lambda: controller.session.ply == 2)
    assert not thinking(controller) and controller.can_move()
    assert controller.last_result is not None
    assert controller.last_result.best_move == ucis(controller)[1]


def test_engine_opens_when_the_human_plays_black(controller: GameController) -> None:
    controller.new_game(GameSetup(BLACK))
    assert thinking(controller)
    wait_until(lambda: controller.session.ply == 1)
    assert controller.session.records[0].color == WHITE and controller.can_move()


def test_random_colour(controller: GameController, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ferz.gui.controller.random.randrange", lambda n: BLACK)
    controller.new_game(GameSetup(None))
    assert controller.session.human_color == BLACK
    monkeypatch.setattr("ferz.gui.controller.random.randrange", lambda n: WHITE)
    controller.new_game(GameSetup(None))
    assert controller.session.human_color == WHITE


def test_rejected_human_moves(controller: GameController) -> None:
    controller.new_game(GameSetup(WHITE))
    assert not controller.human_move("e2e5")  # illegal
    assert not controller.human_move("e7e5")  # opponent's piece
    assert controller.session.ply == 0
    controller.human_move("e2e4")
    assert not controller.human_move("d2d4")  # engine's turn: no double submission
    wait_until(lambda: controller.session.ply == 2)


def test_bad_fen_keeps_the_current_game(controller: GameController) -> None:
    controller.new_game(GameSetup(WHITE))
    controller.human_move("d2d4")
    game_id = controller.session.game_id
    with pytest.raises(FenError):
        controller.new_game(GameSetup(WHITE, "not a fen"))
    assert controller.session.game_id == game_id
    wait_until(lambda: controller.session.ply == 2)


def test_full_game_ends_with_game_over_signal(controller: GameController) -> None:
    results: list[GameResult] = []
    controller.game_over.connect(results.append)
    controller.new_game(GameSetup(WHITE, "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"))
    assert controller.human_move("d1d8")  # back-rank mate
    assert results and results[0].reason is EndReason.CHECKMATE and results[0].winner == WHITE
    assert not controller.can_move() and not thinking(controller)


def test_engine_mates_the_human(controller: GameController) -> None:
    results: list[GameResult] = []
    controller.game_over.connect(results.append)
    controller.new_game(GameSetup(BLACK, "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"))
    wait_until(lambda: bool(results))
    assert results[0].winner == WHITE and ucis(controller) == ["d1d8"]


def test_resign_and_restart(controller: GameController) -> None:
    results: list[GameResult] = []
    controller.game_over.connect(results.append)
    controller.new_game(GameSetup(BLACK))
    controller.resign()  # while the engine thinks
    assert results[-1].reason is EndReason.RESIGNATION and results[-1].winner == WHITE
    assert not thinking(controller)
    old_id = controller.session.game_id
    controller.restart()
    assert controller.session.game_id != old_id and controller.session.human_color == BLACK
    wait_until(lambda: controller.session.ply == 1)


def test_human_claims_a_threefold_draw(controller: GameController) -> None:
    engine = scripted(controller)
    controller.new_game(GameSetup(WHITE))
    for human, reply in [("g1f3", "g8f6"), ("f3g1", "f6g8")] * 2:
        assert controller.human_move(human)
        engine.wait_started()
        engine.release(reply, score=10)  # engine is "better": it does not claim itself
        wait_until(lambda: not thinking(controller))
    assert controller.session.can_claim_draw()
    assert controller.claim_draw()
    assert controller.session.result is not None
    assert controller.session.result.reason is EndReason.THREEFOLD_REPETITION


@pytest.mark.parametrize(("score", "claims"), [(-30, True), (0, True), (40, False)])
def test_engine_claims_fifty_move_draw_unless_it_is_better(
    controller: GameController, score: int, claims: bool
) -> None:
    engine = scripted(controller)
    controller.new_game(GameSetup(WHITE, "4k3/8/8/8/8/8/R7/4K3 w - - 99 80"))
    controller.human_move("a2a3")  # now Black (the engine) may claim the fifty-move rule
    engine.wait_started()
    engine.release("e8d8", score)
    wait_until(lambda: not thinking(controller))
    result = controller.session.result
    if claims:
        assert result is not None and result.reason is EndReason.FIFTY_MOVES
    else:
        assert result is None and ucis(controller)[-1] == "e8d8"


# ---------------------------------------------------------------------------------- undo


def test_undo_while_the_engine_is_thinking(controller: GameController) -> None:
    engine = scripted(controller, ignore_stop=True)
    controller.new_game(GameSetup(WHITE))
    controller.human_move("e2e4")
    engine.wait_started()
    controller.undo()
    assert controller.session.ply == 0 and not thinking(controller) and controller.can_move()
    engine.release("e7e5")  # the abandoned search finishes late
    process_events(0.2)
    assert controller.session.ply == 0  # its move was dropped


def test_undo_after_the_engine_replied(controller: GameController) -> None:
    controller.new_game(GameSetup(WHITE))
    controller.human_move("e2e4")
    wait_until(lambda: controller.session.ply == 2)
    controller.undo()
    assert controller.session.ply == 0 and controller.can_move()
    assert not controller.can_undo()
    controller.undo()  # nothing to undo: no-op
    assert controller.session.ply == 0


def test_undo_as_black_before_any_human_move_is_disabled(controller: GameController) -> None:
    controller.new_game(GameSetup(BLACK))
    wait_until(lambda: controller.session.ply == 1)
    assert not controller.can_undo()
    controller.undo()
    assert controller.session.ply == 1


def test_undo_after_game_over_reopens_it(controller: GameController) -> None:
    controller.new_game(GameSetup(WHITE, "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"))
    controller.human_move("d1d8")
    assert not controller.session.is_active
    controller.undo()
    assert controller.session.is_active and controller.can_move()


# ---------------------------------------------------------------------------------- stale results


def test_result_arriving_after_a_new_game_is_ignored(controller: GameController) -> None:
    engine = scripted(controller, ignore_stop=True)
    controller.new_game(GameSetup(WHITE))
    controller.human_move("e2e4")
    engine.wait_started()
    controller.new_game(GameSetup(WHITE))  # human to move in the new game
    engine.release("e7e5")
    process_events(0.2)
    assert controller.session.ply == 0 and controller.can_move()


def test_result_of_a_superseded_search_for_the_same_position_is_ignored(
    controller: GameController,
) -> None:
    """Same game, same ply, same side to move: only the job id tells the searches apart."""
    engine = scripted(controller, ignore_stop=True)
    controller.new_game(GameSetup(WHITE))
    controller.human_move("e2e4")
    engine.wait_started()  # search A
    controller.undo()
    controller.human_move("e2e4")  # search B for the identical position (queued behind A)
    engine.release("a7a6")  # A finishes: must be dropped
    engine.wait_started()  # B starts
    process_events(0.2)
    assert ucis(controller) == ["e2e4"] and thinking(controller)
    engine.release("c7c5")  # B's move is the one that counts
    wait_until(lambda: controller.session.ply == 2)
    assert ucis(controller) == ["e2e4", "c7c5"]


def test_settings_change_restarts_the_running_search(controller: GameController) -> None:
    engine = scripted(controller, ignore_stop=True)
    controller.new_game(GameSetup(WHITE))
    controller.human_move("e2e4")
    engine.wait_started()
    deeper = EngineSettings(mode=SearchMode.MOVETIME, movetime_ms=500, hash_mb=2)
    controller.apply_engine_settings(deeper)
    assert thinking(controller)
    engine.release("a7a6")  # old search (old limits): dropped
    engine.wait_started()  # the new search, with the new limits
    assert engine.limits[-1] == SearchLimits(movetime=500)
    engine.release("e7e5")
    wait_until(lambda: controller.session.ply == 2)
    assert ucis(controller) == ["e2e4", "e7e5"]


def test_reviewing_history_while_the_engine_moves(controller: GameController) -> None:
    engine = scripted(controller)
    controller.new_game(GameSetup(WHITE))
    controller.human_move("e2e4")
    engine.wait_started()
    engine.release("e7e5")
    wait_until(lambda: controller.session.ply == 2)
    controller.human_move("g1f3")
    engine.wait_started()
    controller.go_first()
    assert controller.reviewing and controller.display_ply == 0
    engine.release("b8c6")
    wait_until(lambda: controller.session.ply == 4)
    # The live game advanced; the review cursor stayed where the user put it.
    assert controller.display_ply == 0 and controller.reviewing
    assert controller.board_state().pieces == tuple(Position().board)
    assert not controller.board_state().legal_moves  # no moves from a historical board
    assert not controller.human_move("d2d4")
    controller.go_next()
    assert controller.display_ply == 1
    controller.go_live()
    assert not controller.reviewing and controller.can_move()
    controller.go_next()  # already live: stays live
    assert controller.display_ply == 4 and not controller.reviewing
    controller.set_display_ply(-5)
    assert controller.display_ply == 0


def test_shutdown_during_a_long_search(qapp: QApplication) -> None:
    controller = GameController(EngineSettings(mode=SearchMode.MOVETIME, movetime_ms=60_000))
    controller.new_game(GameSetup(BLACK))
    wait_until(lambda: controller.runner.running_job() is not None)
    time.sleep(0.2)
    start = time.perf_counter()
    controller.shutdown()
    assert time.perf_counter() - start < 1.5
