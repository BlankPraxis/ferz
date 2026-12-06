"""Top-level application window: board column on the left, game sidebar on the right."""

from __future__ import annotations

import time
from dataclasses import replace

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ferz import __version__
from ferz.core.constants import BLACK, WHITE
from ferz.core.fen import FenError
from ferz.core.position import InvalidPositionError
from ferz.gui import theme
from ferz.gui.analysis_view import move_label, move_tooltip, review_text
from ferz.gui.app import LaunchOptions
from ferz.gui.clock import format_clock
from ferz.gui.controller import GameController
from ferz.gui.dialogs.game_over_dialog import GameOverChoice, GameOverDialog
from ferz.gui.dialogs.new_game_dialog import NewGameDialog
from ferz.gui.dialogs.settings_dialog import SettingsDialog
from ferz.gui.move_entry import resolve_move
from ferz.gui.preferences_store import PreferenceStore
from ferz.gui.runner import Priority
from ferz.gui.session import AnalysisState, GameResult, MoveRecord
from ferz.gui.settings import EngineSettings, GameSetup, Preferences
from ferz.gui.sound import Sound, SoundPlayer, sound_for_san
from ferz.gui.widgets.board import BoardWidget
from ferz.gui.widgets.board_area import BoardArea
from ferz.gui.widgets.eval_bar import EvalBar
from ferz.gui.widgets.icons import nav_icon
from ferz.gui.widgets.move_list import MoveCell, MoveListView
from ferz.gui.widgets.player_panel import PlayerPanel
from ferz.gui.widgets.review_panel import ReviewPanel

SIDEBAR_WIDTH = 380
LOW_TIME_S = 20.0  # a running clock below this is shown in the warning colour
COLOR_NAMES = {WHITE: "White", BLACK: "Black"}


class MainWindow(QMainWindow):
    def __init__(
        self,
        options: LaunchOptions,
        controller: GameController | None = None,
        store: PreferenceStore | None = None,
        sound: SoundPlayer | None = None,
    ) -> None:
        super().__init__()
        self.sound = sound or SoundPlayer()
        self._sound_key: tuple[int, int, bool] | None = None  # (game id, ply, game over)
        self.setWindowTitle("ferz — Chess")
        self.setMinimumSize(QSize(900, 620))
        self.resize(1320, 880)
        self.store = store or PreferenceStore()
        self.preferences, self.settings_warnings = self.store.load()
        settings = self.preferences.engine
        if options.limits is not None:  # command-line limits apply to this run only
            settings = settings.with_limits(options.limits)
        self.controller = controller or GameController(
            settings, parent=self, analysis=self.preferences.analysis
        )
        self.confirmations = True  # tests switch modal dialogs off

        self._build_ui()
        self._build_menus()
        self.controller.changed.connect(self.refresh)
        self.controller.search_info.connect(lambda _info: self._refresh_thinking())
        self.controller.game_over.connect(self._on_game_over)
        self.controller.error.connect(self._show_error)
        self._thinking_timer = QTimer(self)
        self._thinking_timer.setInterval(200)
        self._thinking_timer.timeout.connect(self._refresh_thinking)
        self._clock_display_timer = QTimer(self)
        self._clock_display_timer.setInterval(100)
        self._clock_display_timer.timeout.connect(self._refresh_clocks)

        colour = None if options.random_color else options.player_color
        if colour is None and not options.random_color:
            colour = WHITE
        self.controller.new_game(GameSetup(colour, options.fen))
        self._apply_appearance(reorient=True)
        self.refresh()
        if self.settings_warnings:
            QTimer.singleShot(0, self._report_settings_warnings)

    # ------------------------------------------------------------------ construction

    def _build_ui(self) -> None:
        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(20, 14, 20, 18)
        root.setSpacing(20)

        self.top_panel = PlayerPanel()
        self.bottom_panel = PlayerPanel()
        self.board = BoardWidget()
        self.board.move_requested.connect(self.controller.human_move)
        self.board.animation_started.connect(self._on_animation_started)
        self.eval_bar = EvalBar()
        self.board_area = BoardArea(self.board, self.top_panel, self.bottom_panel, self.eval_bar)
        root.addWidget(self.board_area, stretch=1)

        self.sidebar = QFrame()
        self.sidebar.setObjectName("card")
        self.sidebar.setFixedWidth(SIDEBAR_WIDTH)
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(18, 16, 18, 18)
        side.setSpacing(12)
        self.sidebar_layout = side

        title_row = QHBoxLayout()
        title = QLabel("Game")
        title.setObjectName("title")
        title_row.addWidget(title)
        title_row.addStretch(1)
        side.addLayout(title_row)
        self.title_row = title_row

        self.status = QLabel()
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        side.addWidget(self.status)

        self.review_banner = QPushButton()
        self.review_banner.setObjectName("banner")
        self.review_banner.setToolTip("Return to the current position (End)")
        self.review_banner.clicked.connect(self.controller.go_live)
        self.review_banner.hide()
        side.addWidget(self.review_banner)

        self.history_slot = QVBoxLayout()  # move list, navigation, review of the shown move
        self.history_slot.setSpacing(8)
        moves_heading = QLabel("Moves")
        moves_heading.setObjectName("heading")
        self.history_slot.addWidget(moves_heading)
        self.move_list = MoveListView()
        self.move_list.setMinimumHeight(140)
        self.move_list.ply_selected.connect(self.controller.set_display_ply)
        self.history_slot.addWidget(self.move_list, stretch=1)
        nav = QHBoxLayout()
        nav.setSpacing(6)
        self.nav_buttons: dict[str, QPushButton] = {}
        for key, tip, slot in (
            ("first", "Start position (Home)", self.controller.go_first),
            ("previous", "Previous move (←)", self.controller.go_previous),
            ("next", "Next move (→)", self.controller.go_next),
            ("last", "Current position (End)", self.controller.go_live),
        ):
            button = QPushButton()
            button.setObjectName("nav")
            button.setIcon(nav_icon(key, theme.COLORS.text, theme.COLORS.text_faint))
            button.setIconSize(QSize(22, 22))
            button.setToolTip(tip)
            button.setAccessibleName(tip.split(" (")[0])
            button.clicked.connect(slot)
            nav.addWidget(button)
            self.nav_buttons[key] = button
        self.history_slot.addLayout(nav)
        self.review_panel = ReviewPanel()
        self.history_slot.addWidget(self.review_panel)
        side.addLayout(self.history_slot, stretch=1)

        grid = QGridLayout()
        grid.setSpacing(8)
        self.flip_button = QPushButton("Flip board")
        self.flip_button.setToolTip("Flip the board (F)")
        self.flip_button.clicked.connect(self.flip_board)
        self.undo_button = QPushButton("Undo")
        self.undo_button.setToolTip("Take back your last move (Ctrl+Z)")
        self.undo_button.clicked.connect(self.controller.undo)
        self.resign_button = QPushButton("Resign")
        self.resign_button.clicked.connect(self.resign)
        self.draw_button = QPushButton("Claim draw")
        self.draw_button.setToolTip("Fifty-move rule or threefold repetition")
        self.draw_button.clicked.connect(self.controller.claim_draw)
        grid.addWidget(self.flip_button, 0, 0)
        grid.addWidget(self.undo_button, 0, 1)
        grid.addWidget(self.resign_button, 1, 0)
        grid.addWidget(self.draw_button, 1, 1)
        side.addLayout(grid)
        self.new_game_button = QPushButton("New game")
        self.new_game_button.setObjectName("primary")
        self.new_game_button.setToolTip("Start a new game (Ctrl+N)")
        self.new_game_button.clicked.connect(self.new_game)
        side.addWidget(self.new_game_button)
        version = QLabel(f"ferz {__version__}")
        version.setObjectName("faint")
        side.addWidget(version, alignment=Qt.AlignmentFlag.AlignRight)

        root.addWidget(self.sidebar)
        self.setCentralWidget(central)

    def _action(self, text: str, shortcut: str | None, slot: object) -> QAction:
        act = QAction(text, self)
        if shortcut:
            act.setShortcut(QKeySequence(shortcut))
        act.triggered.connect(slot)
        self.addAction(act)  # shortcuts work even while a menu is closed
        return act

    def _build_menus(self) -> None:
        game = self.menuBar().addMenu("&Game")
        self.new_game_action = self._action("&New game…", "Ctrl+N", self.new_game)
        self.rematch_action = self._action("&Rematch", "Ctrl+Shift+N", self.rematch)
        self.settings_action = self._action("&Settings…", "Ctrl+,", self.open_settings)
        self.undo_action = self._action("&Undo move", "Ctrl+Z", self.controller.undo)
        self.type_move_action = self._action("&Type a move…", "Ctrl+M", self.type_move)
        self.draw_action = self._action("&Claim draw", None, self.controller.claim_draw)
        self.resign_action = self._action("Re&sign", None, self.resign)
        quit_action = self._action("&Quit", "Ctrl+Q", self.close)
        for act in (self.new_game_action, self.rematch_action):
            game.addAction(act)
        game.addSeparator()
        game.addAction(self.settings_action)
        game.addSeparator()
        for act in (
            self.type_move_action,
            self.undo_action,
            self.draw_action,
            self.resign_action,
        ):
            game.addAction(act)
        game.addSeparator()
        game.addAction(quit_action)

        self.view_menu = self.menuBar().addMenu("&View")
        self.flip_action = self._action("&Flip board", "F", self.flip_board)
        self.view_menu.addAction(self.flip_action)
        self.view_menu.addSeparator()
        for text, key, slot in (
            ("Start position", "Home", self.controller.go_first),
            ("Previous move", "Left", self.controller.go_previous),
            ("Next move", "Right", self.controller.go_next),
            ("Current position", "End", self.controller.go_live),
        ):
            self.view_menu.addAction(self._action(text, key, slot))

        analysis = self.menuBar().addMenu("&Analysis")
        self.analysis_menu = analysis
        self.analyse_action = self._action("&Rate moves automatically", None, self._toggle_analysis)
        self.analyse_action.setCheckable(True)
        self.both_sides_action = self._action("Rate &both sides", None, self._toggle_both_sides)
        self.both_sides_action.setCheckable(True)
        self.analyse_all_action = self._action(
            "Rate &all unrated moves", None, self.controller.analyse_all
        )
        self.reanalyse_action = self._action("Re-&rate the shown move", "Ctrl+R", self._reanalyse)
        for act in (self.analyse_action, self.both_sides_action):
            analysis.addAction(act)
        analysis.addSeparator()
        analysis.addAction(self.analyse_all_action)
        analysis.addAction(self.reanalyse_action)

        help_menu = self.menuBar().addMenu("&Help")
        help_menu.addAction(self._action("&Keyboard shortcuts", "F1", self._show_shortcuts))
        help_menu.addAction(self._action("&About ferz", None, self._show_about))

    # ------------------------------------------------------------------ refresh

    def _panels(self) -> tuple[PlayerPanel, PlayerPanel]:
        """(human panel, engine panel) for the current orientation."""
        bottom_colour = BLACK if self.board.flipped else WHITE
        if bottom_colour == self.controller.session.human_color:
            return self.bottom_panel, self.top_panel
        return self.top_panel, self.bottom_panel

    def _play_sounds(self) -> None:
        """Sound for what changed in the live game since the last refresh (D25).

        A new move plays its sound (from its SAN), a new game the start sound, and the end of
        a game the end sound. Undo, history review and settings changes are silent.
        """
        session = self.controller.session
        key = (session.game_id, session.ply, session.result is not None)
        previous, self._sound_key = self._sound_key, key
        a = self.preferences.appearance
        if previous is None or previous == key or not a.sound_enabled:
            return
        volume = a.sound_volume
        if key[0] != previous[0]:
            if session.ply == 0:
                self.sound.play(Sound.START, volume)
            return
        if key[1] > previous[1]:
            self.sound.play(sound_for_san(session.records[-1].san), volume)
            if key[2] and not previous[2]:  # the move ended the game
                QTimer.singleShot(180, lambda: self.sound.play(Sound.END, volume))
        elif key[2] and not previous[2]:  # resignation, flag fall or a claimed draw
            self.sound.play(Sound.END, volume)

    def refresh(self) -> None:
        self._play_sounds()
        c = self.controller
        session = c.session
        show_ratings = c.analysis_settings.show_ratings
        state = c.board_state()
        self.board.set_state(state if show_ratings else replace(state, badge=None))

        human_panel, engine_panel = self._panels()
        human_panel.set_player("You", COLOR_NAMES[session.human_color], engine=False)
        engine_panel.set_player(
            "ferz", f"{c.settings.describe()} · {COLOR_NAMES[session.engine_color]}", engine=True
        )
        self._refresh_thinking()

        result = session.result
        if result is not None:
            prefix = "Draw" if result.winner is None else result.headline
            text = f"{prefix} — {result.reason.value}"
        elif c.thinking:
            text = "ferz is thinking…"
        elif session.is_human_turn:
            text = "Your move" + (" — you are in check" if session.position.in_check() else "")
        else:
            text = "ferz to move"
        self.status.setText(text)
        record = c.displayed_record()
        shown = f"Last move {move_label(record)}" if record else "Start position"
        self.board.setAccessibleDescription(f"{text}. {shown}. Press Ctrl+M to type a move.")

        if c.reviewing:
            ply = c.display_ply
            where = move_label(session.records[ply - 1]) if ply else "the start position"
            self.review_banner.setText(f"Reviewing {where} — back to game")
            self.review_banner.show()
        else:
            self.review_banner.hide()

        records = session.records
        first_side = records[0].color if records else session.side_to_move
        first_number = records[0].move_number if records else session.position.fullmove
        self.move_list.move_model.set_moves(
            [move_cell(r, show_ratings) for r in records], first_side, first_number
        )
        self.move_list.show_ply(c.display_ply, follow=not c.reviewing)
        at_start = c.display_ply == 0
        for key, enabled in (
            ("first", not at_start),
            ("previous", not at_start),
            ("next", c.reviewing),
            ("last", c.reviewing),
        ):
            self.nav_buttons[key].setEnabled(enabled)

        record = c.displayed_record()
        self.review_panel.setVisible(show_ratings)
        self.review_panel.set_text(review_text(record) if record is not None else None, "")
        self._refresh_clocks()
        self._refresh_evaluation()
        settings = c.analysis_settings
        self.analyse_action.setChecked(settings.enabled)
        self.both_sides_action.setChecked(settings.both_sides)
        self.both_sides_action.setEnabled(settings.enabled)
        self.analyse_all_action.setEnabled(bool(records))
        self.reanalyse_action.setEnabled(record is not None)

        active = session.is_active
        can_undo = c.can_undo()
        can_claim = session.is_human_turn and session.can_claim_draw()
        for widget, enabled in (
            (self.undo_button, can_undo),
            (self.undo_action, can_undo),
            (self.resign_button, active),
            (self.resign_action, active),
            (self.draw_button, can_claim),
            (self.draw_action, can_claim),
            (self.type_move_action, c.can_move()),
        ):
            widget.setEnabled(enabled)

    def _refresh_thinking(self) -> None:
        c = self.controller
        human_panel, engine_panel = self._panels()
        since = c.thinking_since()
        if since is not None:
            elapsed = time.monotonic() - since
            depth = f" · depth {c.last_info.depth}" if c.last_info is not None else ""
            engine_panel.set_status(f"Thinking… {elapsed:.1f} s{depth}", active=True)
            if not self._thinking_timer.isActive():
                self._thinking_timer.start()
        else:
            engine_panel.set_status(None)
            self._thinking_timer.stop()
        human_panel.set_status("Your move" if c.can_move() else None)
        self._refresh_evaluation()

    def _refresh_evaluation(self) -> None:
        view = self.controller.displayed_evaluation()
        self.eval_bar.set_flipped(self.board.flipped)
        self.eval_bar.set_view(view)
        if view.result is not None:
            text = view.result
        elif view.score is not None:
            text = f"Eval {view.score.format()} · depth {view.depth}"
        else:
            text = "Evaluating…" if view.pending else ""
        self.review_panel.evaluation.setText(text)

    # ------------------------------------------------------------------ actions

    def _toggle_analysis(self, checked: bool) -> None:
        settings = self.controller.analysis_settings
        self.controller.apply_analysis_settings(replace(settings, enabled=checked))

    def _toggle_both_sides(self, checked: bool) -> None:
        settings = self.controller.analysis_settings
        self.controller.apply_analysis_settings(replace(settings, both_sides=checked))

    def _reanalyse(self) -> None:
        self.controller.reanalyse(self.controller.display_ply)

    def _refresh_clocks(self) -> None:
        clock = self.controller.clock
        human_panel, engine_panel = self._panels()
        if clock is None:
            human_panel.set_clock(None)
            engine_panel.set_clock(None)
            self._clock_display_timer.stop()
            return
        session = self.controller.session
        for panel, color in (
            (human_panel, session.human_color),
            (engine_panel, session.engine_color),
        ):
            left = clock.remaining(color)
            running = clock.running == color
            panel.set_clock(format_clock(left), running, running and left < LOW_TIME_S)
        if clock.running is None:
            self._clock_display_timer.stop()
        elif not self._clock_display_timer.isActive():
            self._clock_display_timer.start()

    # ------------------------------------------------------------------ preferences

    def current_preferences(self) -> Preferences:
        """Preferences as in effect now (including a clock change waiting for the next game)."""
        c = self.controller
        return replace(
            self.preferences,
            engine=c.next_game_settings or c.settings,
            analysis=c.analysis_settings,
        )

    def apply_preferences(self, preferences: Preferences) -> str:
        """Apply and save ``preferences``; returns a short message on what happened."""
        current = self.current_preferences()
        reorient = preferences.appearance.orientation != current.appearance.orientation
        self.preferences = preferences
        notes = []
        if preferences.analysis != current.analysis:
            self.controller.apply_analysis_settings(preferences.analysis)
        self._apply_appearance(reorient)  # after analysis: it decides the bar's visibility
        engine_changed = preferences.engine != current.engine
        if engine_changed and self.controller.apply_engine_settings(preferences.engine):
            notes.append("The clock change applies when the next game starts.")
        if not self.store.save(preferences):
            notes.append(f"Could not save the settings to {self.store.location}.")
        self.refresh()
        return " ".join(["Applied and saved.", *notes]) if notes else "Applied and saved."

    def _on_animation_started(self, duration_ms: int) -> None:
        # With a game clock the engine's time is running: only analysis waits for the slide.
        c = self.controller
        priority = Priority.GAMEPLAY if c.clock is None else Priority.ANALYSIS
        c.runner.defer_starts(duration_ms / 1000, priority)

    def _apply_appearance(self, reorient: bool = False) -> None:
        a = self.preferences.appearance
        board = self.board
        board.set_board_theme(a.board_theme)
        board.show_coordinates = a.show_coordinates
        board.show_legal_moves = a.show_legal_moves
        board.highlight_last_move = a.highlight_last_move
        board.highlight_check = a.highlight_check
        board.animation_ms = a.move_animation.duration_ms
        # Keep engine work from starting while a move slides (D24); the margin covers the
        # time between the search ending and the GUI thread showing its move.
        self.controller.runner.settle_s = (
            (board.animation_ms + 40) / 1000 if board.animation_ms else 0
        )
        board.update()
        if reorient:
            board.set_flipped(a.flipped_for(self.controller.session.human_color))
        self.eval_bar.setVisible(self.controller.analysis_settings.show_eval_bar)
        self.board_area.relayout()

    def open_settings(self) -> None:
        dialog = SettingsDialog(
            self.current_preferences(),
            self.store.location,
            self._confirm_hash,
            self,
            sound_problem="" if self.sound.available else self.sound.hint,
        )
        dialog.applied.connect(lambda p: dialog.show_message(self.apply_preferences(p)))
        dialog.test_sound_requested.connect(lambda volume: self.sound.play(Sound.MOVE, volume))
        dialog.clear_hash_requested.connect(self.controller.clear_hash)
        self.settings_dialog = dialog  # reachable from tests while open
        dialog.exec()

    def _confirm_hash(self, size_mb: int) -> bool:
        if not self.confirmations:
            return True
        answer = QMessageBox.question(
            self,
            "Large hash table",
            f"Allocate a {size_mb} MB hash table? This much memory is reserved at once.",
        )
        return answer == QMessageBox.StandardButton.Yes

    def _report_settings_warnings(self) -> None:
        if self.confirmations and self.settings_warnings:
            QMessageBox.warning(
                self,
                "ferz",
                "Some saved settings could not be used and were reset to their defaults:\n\n"
                + "\n".join(f"• {w}" for w in self.settings_warnings[:8]),
            )

    def flip_board(self) -> None:
        self.board.set_flipped(not self.board.flipped)
        self.refresh()

    def new_game(self) -> None:
        if not self._confirm_abandon("Start a new game?"):
            return
        session = self.controller.session
        c = self.controller
        dialog = NewGameDialog(c.next_game_settings or c.settings, session.human_color, None, self)
        if dialog.exec() != NewGameDialog.DialogCode.Accepted:
            return
        self.start_game(dialog.setup(), dialog.engine_settings())

    def start_game(self, setup: GameSetup, engine: EngineSettings | None = None) -> None:
        if engine is not None and engine != self.controller.settings:
            self.controller.apply_engine_settings(engine)
        try:
            self.controller.new_game(setup)
        except (FenError, InvalidPositionError) as exc:
            self._show_error(f"Invalid start position: {exc}")
            return
        self.board.set_flipped(
            self.preferences.appearance.flipped_for(self.controller.session.human_color)
        )
        if engine is not None and engine != self.preferences.engine:
            # The opponent chosen for a new game becomes the remembered default.
            self.preferences = replace(self.preferences, engine=self.controller.settings)
            self.store.save(self.preferences)
        self.refresh()

    def rematch(self) -> None:
        if self._confirm_abandon("Restart this game from the beginning?"):
            self.controller.restart()

    def type_move(self) -> None:
        """Play a move typed in SAN or UCI (keyboard-only play)."""
        prompt = "Your move (for example e4, Nf3, O-O or g1f3):"
        label, text = prompt, ""
        while self.controller.can_move():
            text, ok = QInputDialog.getText(self, "Type a move", label, text=text)
            if not ok:
                return
            error = self.play_typed_move(text)
            if not error:
                return
            label = f"{error}\n\n{prompt}"

    def play_typed_move(self, text: str) -> str:
        """Play ``text`` if it names a legal move; returns why not otherwise ("" on success)."""
        if self.controller.reviewing:
            return "You are looking at an earlier position: press End to return to the game."
        if not self.controller.can_move():
            return "It is not your move."
        uci, error = resolve_move(self.controller.session.position, text)
        if uci is None:
            return error
        self.board.cancel_interaction()
        return "" if self.controller.human_move(uci) else "The move could not be played."

    def resign(self) -> None:
        if not self.controller.session.is_active:
            return
        if self.confirmations:
            answer = QMessageBox.question(self, "Resign", "Resign this game?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.controller.resign()

    def _confirm_abandon(self, question: str) -> bool:
        session = self.controller.session
        if not self.confirmations or not session.is_active or session.ply == 0:
            return True
        answer = QMessageBox.question(
            self, "ferz", f"{question}\nThe current game has not finished."
        )
        return answer == QMessageBox.StandardButton.Yes

    def _on_game_over(self, result: GameResult) -> None:
        self.refresh()
        if self.confirmations:
            QTimer.singleShot(250, lambda: self._show_game_over(result))

    def _show_game_over(self, result: GameResult) -> None:
        if self.controller.session.result != result:
            return  # undone or replaced in the meantime
        dialog = GameOverDialog(result, self.controller.session.human_color, self)
        dialog.exec()
        if dialog.choice is GameOverChoice.NEW_GAME:
            self.new_game()
        elif dialog.choice is GameOverChoice.RESTART:
            self.controller.restart()

    def _show_error(self, message: str) -> None:
        if self.confirmations:
            QMessageBox.warning(self, "ferz", message)

    def _show_shortcuts(self) -> None:
        QMessageBox.information(
            self,
            "Keyboard shortcuts",
            "Ctrl+N  New game\nCtrl+Shift+N  Rematch\nCtrl+M  Type a move\nCtrl+Z  Undo move\n"
            "F  Flip board\n"
            "←  /  →  Previous / next move\nHome  /  End  Start / current position\n"
            "Esc  Cancel selection or promotion\nF1  This help\nCtrl+Q  Quit",
        )

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "About ferz",
            f"<b>ferz {__version__}</b><br>A chess engine written in pure Python.<br><br>"
            "Desktop interface built with Qt (PySide6, LGPLv3). Piece artwork is original "
            "to ferz.",
        )

    def closeEvent(self, event: QCloseEvent) -> None:
        self._thinking_timer.stop()
        self._clock_display_timer.stop()
        self.controller.shutdown()
        self.sound.close()
        super().closeEvent(event)


def move_cell(record: MoveRecord, show_ratings: bool = True) -> MoveCell:
    """The move list cell of ``record``: SAN plus its rating (or a pending marker)."""
    if not show_ratings:
        return MoveCell(record.san)
    a = record.analysis
    state = record.analysis_state
    pending = state in (AnalysisState.PENDING, AnalysisState.ANALYZING)
    quality = a.classification.value if a is not None and state is AnalysisState.COMPLETE else None
    tooltip = move_tooltip(record) if state is not None else ""
    return MoveCell(record.san, quality, pending, tooltip)
