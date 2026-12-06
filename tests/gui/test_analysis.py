"""Move analysis in the application: scheduling, stale results, preemption, display.

Gameplay uses the scripted engine (replies decided by the test). Analysis uses the real engine
at a small depth, except where a blocking stand-in makes preemption deterministic.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from ferz import WHITE, Engine, Position, SearchLimits, SearchResult
from ferz.analysis import Classification, MoveAnalysis, Score
from ferz.gui.app import LaunchOptions
from ferz.gui.controller import EvalView, GameController
from ferz.gui.main_window import MainWindow
from ferz.gui.session import AnalysisState
from ferz.gui.settings import AnalysisSettings, EngineSettings, GameSetup, SearchMode
from ferz.gui.widgets.eval_bar import EvalBar
from ferz.gui.widgets.move_list import QUALITY_ROLE
from tests.gui.conftest import process_events, wait_until
from tests.gui.test_controller import FAST, ScriptedEngine

QUICK = AnalysisSettings(depth=3)


@pytest.fixture
def engine() -> ScriptedEngine:
    return ScriptedEngine()


@pytest.fixture
def controller(qapp: QApplication, engine: ScriptedEngine) -> Iterator[GameController]:
    c = GameController(FAST, analysis=QUICK)
    c._engine = engine  # type: ignore[assignment]
    c.new_game(GameSetup(WHITE))
    yield c
    c.shutdown()


def settled(c: GameController) -> bool:
    return not c.analysis.busy and not c.analysis.queued()


def exchange(c: GameController, engine: ScriptedEngine, human: str, reply: str) -> None:
    target = c.session.ply + 2
    assert c.human_move(human)
    engine.wait_started()
    engine.release(reply)
    wait_until(lambda: c.session.ply == target)


class BlockingEngine:
    """Analysis engine whose first search runs until stopped; later ones are real."""

    def __init__(self) -> None:
        self.real = Engine(hash_mb=4)
        self.blocking = threading.Event()
        self.blocked = 0

    def new_game(self) -> None:
        self.real.new_game()

    def search(
        self,
        position: Position,
        limits: SearchLimits | None = None,
        *,
        on_info: Callable[[object], None] | None = None,
        stop_event: threading.Event | None = None,
    ) -> SearchResult:
        if self.blocked == 0 and stop_event is not None:
            self.blocked += 1
            self.blocking.set()
            stop_event.wait(10)
            return SearchResult(None, 0, None, 0, 0, [], 0, 0.0, 0, True)
        return self.real.search(position, limits, stop_event=stop_event)


class GatedEngine:
    """Analysis engine that holds every search until the test opens the gate, ignoring stop
    requests, so that a result is guaranteed to arrive after the game has changed."""

    def __init__(self) -> None:
        self.real = Engine(hash_mb=4)
        self.gate = threading.Event()
        self.waiting = threading.Event()

    def new_game(self) -> None:
        self.real.new_game()

    def search(
        self,
        position: Position,
        limits: SearchLimits | None = None,
        *,
        on_info: Callable[[object], None] | None = None,
        stop_event: threading.Event | None = None,
    ) -> SearchResult:
        self.waiting.set()
        assert self.gate.wait(10)
        return self.real.search(position, limits)


# ------------------------------------------------------------------------------ lifecycle


def test_moves_get_rated_by_real_searches(
    controller: GameController, engine: ScriptedEngine
) -> None:
    exchange(controller, engine, "e2e4", "e7e5")
    records = controller.session.records
    wait_until(lambda: settled(controller))
    for record in records:
        assert record.analysis_state is AnalysisState.COMPLETE
        a = record.analysis
        assert isinstance(a, MoveAnalysis)
        assert a.move == record.uci and a.mover == record.color and a.depth == 3
        assert a.classification in Classification
    # Evaluations of the start position and of both later positions were recorded.
    assert set(controller.session.evaluations) == {0, 1, 2}


def test_late_result_for_a_taken_back_move_is_dropped(
    controller: GameController, engine: ScriptedEngine
) -> None:
    exchange(controller, engine, "e2e4", "e7e5")
    old = list(controller.session.records)
    controller.undo()  # takes both moves back while their analysis may still run
    exchange(controller, engine, "d2d4", "d7d5")
    wait_until(lambda: settled(controller))
    for record in controller.session.records:
        assert record.analysis is not None and record.analysis.move == record.uci
    for record in old:
        assert not controller.session.owns(record)


def test_result_arriving_after_undo_is_not_applied(
    controller: GameController, engine: ScriptedEngine
) -> None:
    gated = GatedEngine()
    controller.analysis.engine = gated  # type: ignore[assignment]
    exchange(controller, engine, "e2e4", "e7e5")
    assert gated.waiting.wait(5)  # the analysis of 1. e4 is running and will not stop early
    process_events()
    old, reply = controller.session.records
    assert old.analysis_state is AnalysisState.ANALYZING
    assert reply.analysis_state is AnalysisState.PENDING
    controller.undo()
    assert controller.session.ply == 0
    gated.gate.set()  # its (now stale) result arrives
    wait_until(lambda: not controller.analysis.busy)
    process_events(0.2)
    assert controller.session.evaluations == {}  # nothing from the old line was recorded
    assert old.analysis is None
    exchange(controller, engine, "d2d4", "d7d5")
    wait_until(lambda: settled(controller))
    first = controller.session.records[0]
    assert first.analysis is not None and first.analysis.move == "d2d4"


def test_result_arriving_after_a_new_game_is_not_applied(
    controller: GameController, engine: ScriptedEngine
) -> None:
    gated = GatedEngine()
    controller.analysis.engine = gated  # type: ignore[assignment]
    exchange(controller, engine, "e2e4", "e7e5")
    assert gated.waiting.wait(5)
    controller.new_game(GameSetup(WHITE, "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"))
    gated.gate.set()
    wait_until(lambda: not controller.analysis.busy)
    process_events(0.2)
    assert controller.session.evaluations == {}


def test_new_game_discards_queued_analysis(
    controller: GameController, engine: ScriptedEngine
) -> None:
    exchange(controller, engine, "e2e4", "e7e5")
    controller.new_game(GameSetup(WHITE))
    assert not controller.analysis.queued() and not controller.analysis.busy
    process_events(0.3)
    assert controller.session.records == [] and controller.session.evaluations == {}


def test_gameplay_preempts_analysis_which_then_resumes(
    controller: GameController, engine: ScriptedEngine
) -> None:
    blocking = BlockingEngine()
    controller.analysis.engine = blocking  # type: ignore[assignment]
    controller.apply_analysis_settings(AnalysisSettings(enabled=False))
    exchange(controller, engine, "e2e4", "e7e5")
    controller.apply_analysis_settings(QUICK)  # queues both moves; the first blocks
    assert blocking.blocking.wait(5)
    assert controller.analysis.busy
    # The human moves: the engine's search must start even though analysis is running.
    assert controller.human_move("g1f3")
    engine.wait_started()
    engine.release("b8c6")
    wait_until(lambda: controller.session.ply == 4)
    wait_until(lambda: settled(controller))
    assert blocking.blocked == 1
    assert all(r.analysis_state is AnalysisState.COMPLETE for r in controller.session.records)


def test_switching_analysis_off_and_on(controller: GameController, engine: ScriptedEngine) -> None:
    controller.apply_analysis_settings(AnalysisSettings(enabled=False, depth=3))
    exchange(controller, engine, "e2e4", "e7e5")
    assert all(r.analysis_state is None for r in controller.session.records)
    controller.apply_analysis_settings(QUICK)
    wait_until(lambda: settled(controller))
    assert all(r.analysis_state is AnalysisState.COMPLETE for r in controller.session.records)


def test_cancelling_marks_unfinished_moves(
    controller: GameController, engine: ScriptedEngine
) -> None:
    blocking = BlockingEngine()
    controller.analysis.engine = blocking  # type: ignore[assignment]
    exchange(controller, engine, "e2e4", "e7e5")
    assert blocking.blocking.wait(5)
    controller.apply_analysis_settings(AnalysisSettings(enabled=False, depth=3))
    states = [r.analysis_state for r in controller.session.records]
    assert states == [AnalysisState.CANCELLED, AnalysisState.CANCELLED]


def test_only_the_humans_moves_when_asked(
    controller: GameController, engine: ScriptedEngine
) -> None:
    controller.apply_analysis_settings(AnalysisSettings(depth=3, both_sides=False))
    exchange(controller, engine, "e2e4", "e7e5")
    wait_until(lambda: settled(controller))
    human, reply = controller.session.records
    assert human.analysis_state is AnalysisState.COMPLETE and reply.analysis_state is None


def test_reanalyse_uses_the_current_depth(
    controller: GameController, engine: ScriptedEngine
) -> None:
    exchange(controller, engine, "e2e4", "e7e5")
    wait_until(lambda: settled(controller))
    controller.analysis_settings = AnalysisSettings(depth=4)
    controller.reanalyse(1)
    wait_until(lambda: settled(controller))
    first = controller.session.records[0].analysis
    assert first is not None and first.depth == 4


def test_compatible_gameplay_search_is_reused(qapp: QApplication) -> None:
    """Opponent and analysis both at depth 3: the engine's move is its own best move."""
    settings = EngineSettings(mode=SearchMode.DEPTH, depth=3, hash_mb=4)
    c = GameController(settings, analysis=AnalysisSettings(depth=3))
    try:
        c.new_game(GameSetup(WHITE))
        assert c.human_move("e2e4")
        wait_until(lambda: c.session.ply == 2)
        wait_until(lambda: settled(c))
        reply = c.session.records[1].analysis
        assert reply is not None and reply.is_engine_choice
        assert reply.classification is Classification.BEST and reply.reason == "the engine's choice"
    finally:
        c.shutdown()


def test_incompatible_gameplay_searches_are_not_reused(controller: GameController) -> None:
    result = SearchResult("e7e5", 10, None, 3, 3, ["e7e5"], 100, 0.1, 1000)
    assert controller._reusable_root(result, stopped=False) is None  # FAST is depth 2
    controller.settings = EngineSettings(mode=SearchMode.DEPTH, depth=3, hash_mb=1)
    assert controller._reusable_root(result, stopped=False) is result
    assert controller._reusable_root(result, stopped=True) is None
    controller.settings = EngineSettings(mode=SearchMode.MOVETIME, hash_mb=1)
    assert controller._reusable_root(result, stopped=False) is None


# ------------------------------------------------------------------------------ evaluation


def test_displayed_evaluation_follows_the_review_cursor(
    controller: GameController, engine: ScriptedEngine
) -> None:
    exchange(controller, engine, "e2e4", "e7e5")
    wait_until(lambda: settled(controller))
    evaluations = controller.session.evaluations
    controller.go_first()
    assert controller.displayed_evaluation() == EvalView(evaluations[0].score, evaluations[0].depth)
    controller.go_next()
    assert controller.displayed_evaluation().score == evaluations[1].score
    controller.go_live()
    assert controller.displayed_evaluation().score == evaluations[2].score


def test_finished_positions_show_the_result(controller: GameController) -> None:
    controller.new_game(GameSetup(WHITE, "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"))
    assert controller.human_move("d1d8")
    assert controller.displayed_evaluation() == EvalView(result="1-0")
    wait_until(lambda: settled(controller))
    mate = controller.session.records[0].analysis
    assert mate is not None and mate.classification is Classification.BEST
    assert 1 not in controller.session.evaluations  # a mated position has no score


def test_unknown_evaluation_is_pending_or_unavailable(controller: GameController) -> None:
    assert controller.displayed_evaluation().score is None
    controller.apply_analysis_settings(AnalysisSettings(enabled=False))
    assert controller.displayed_evaluation() == EvalView()


def test_eval_bar_orientation_and_labels(qapp: QApplication) -> None:
    bar = EvalBar()
    bar.resize(26, 400)
    bar.set_view(EvalView(Score(300), 6), animate=False)
    assert bar.target_share == pytest.approx(0.8176, abs=1e-3) and bar.label() == "+3.00"
    bar.set_view(EvalView(Score(0, -2), 6), animate=False)
    assert bar.target_share == 0.0 and bar.label() == "-M2"
    bar.set_view(EvalView(result="½-½"), animate=False)
    assert bar.target_share == 0.5 and bar.label() == "½-½"
    bar.set_view(EvalView(pending=True), animate=False)
    assert bar.target_share == 0.5 and bar.label() == "…"
    bar.set_view(EvalView(Score(0, 1), 3), animate=False)
    # White's share sits on White's side: the bottom normally, the top when flipped.
    image = bar.grab().toImage()
    bar.set_flipped(True)
    bottom, top = image.pixelColor(13, 395), image.pixelColor(13, 5)
    assert bottom.lightness() > 200 and top.lightness() > 200  # mate for White: all white
    # Black is better: White's small share (about 12 %) is at the top when flipped...
    bar.set_view(EvalView(Score(-400), 6), animate=False)
    flipped = bar.grab().toImage()
    assert flipped.pixelColor(13, 30).lightness() > 200
    assert flipped.pixelColor(13, 100).lightness() < 100
    assert flipped.pixelColor(13, 395).lightness() < 100
    # ...and at the bottom in the normal orientation.
    bar.set_flipped(False)
    normal = bar.grab().toImage()
    assert normal.pixelColor(13, 370).lightness() > 200
    assert normal.pixelColor(13, 300).lightness() < 100
    assert normal.pixelColor(13, 5).lightness() < 100


# ---------------------------------------------------------------------------------- window


@pytest.fixture
def window(qapp: QApplication, engine: ScriptedEngine) -> Iterator[MainWindow]:
    c = GameController(FAST, analysis=QUICK)
    c._engine = engine  # type: ignore[assignment]
    w = MainWindow(LaunchOptions(), controller=c)
    w.confirmations = False
    w.show()
    process_events()
    yield w
    w.close()
    c.shutdown()


def test_window_shows_ratings_review_and_evaluation(
    window: MainWindow, engine: ScriptedEngine
) -> None:
    c = window.controller
    exchange(c, engine, "e2e4", "e7e5")
    process_events()
    model = window.move_list.move_model
    wait_until(lambda: settled(c))
    process_events()
    first = c.session.records[0]
    assert first.analysis is not None
    index = model.index(0, 1)
    assert model.data(index, QUALITY_ROLE) == first.analysis.classification.value
    c.set_display_ply(1)
    assert window.review_panel.title.text() == "1. e4"
    assert window.review_panel.headline.text() == first.analysis.classification.label
    assert window.review_panel.evaluation.text().startswith("Eval ")
    assert window.board.state.badge == (first.to_square, first.analysis.classification.value)
    assert window.eval_bar.view.score == c.session.evaluations[1].score
    c.go_first()
    assert window.review_panel.title.text() == "Start position"
    assert window.board.state.badge is None


def test_analysis_menu_controls(window: MainWindow, engine: ScriptedEngine) -> None:
    c = window.controller
    assert window.analyse_action.isChecked() and window.both_sides_action.isChecked()
    window.analyse_action.trigger()
    assert not c.analysis_settings.enabled and not window.both_sides_action.isEnabled()
    exchange(c, engine, "e2e4", "e7e5")
    process_events()
    assert all(r.analysis_state is None for r in c.session.records)
    window.analyse_all_action.trigger()
    wait_until(lambda: settled(c))
    assert all(r.analysis_state is AnalysisState.COMPLETE for r in c.session.records)


@pytest.mark.parametrize(
    ("label", "shown"),
    [("+0.35", "0.35"), ("-1.20", "1.20"), ("+16.32", "16.3"), ("-M2", "M2"), ("M3", "M3"),
     ("1-0", "1-0"), ("½-½", "½-½"), ("0.00", "0.00"), ("…", "…"), ("-", "-")],
)  # fmt: skip
def test_bar_label_is_compact(label: str, shown: str) -> None:
    from ferz.gui.widgets.eval_bar import _compact

    assert _compact(label) == shown
