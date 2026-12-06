"""Settings dialog: board, opponent (search limit or clock, hash, overhead), analysis, advanced.

The dialog edits a copy of :class:`Preferences`. Nothing changes until Apply or OK, which emit
:attr:`SettingsDialog.applied`; the window applies and saves. Every control has the same range as
the setting's validation, so the dialog can only produce valid preferences. Each tab states when
its changes take effect.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import fields, replace
from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractButton,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ferz.gui import theme
from ferz.gui.dialogs import plain_buttons
from ferz.gui.settings import (
    ANALYSIS_DEPTH_MAX,
    ANALYSIS_DEPTH_MIN,
    BOARD_THEME_KEYS,
    CLOCK_INCREMENT_MAX_S,
    CLOCK_INITIAL_MAX_S,
    CLOCK_MOVES_MAX,
    DEPTH_MAX,
    HASH_MAX_MB,
    HASH_MIN_MB,
    HASH_WARN_MB,
    OVERHEAD_MAX_MS,
    PRESETS,
    AnalysisSettings,
    AppearanceSettings,
    EngineSettings,
    MoveAnimation,
    Orientation,
    Preferences,
    SearchMode,
    TimeControl,
)
from ferz.search.search import SearchConfig

MODE_LABELS: Final = {
    SearchMode.DEPTH: "Fixed depth",
    SearchMode.MOVETIME: "Time per move",
    SearchMode.NODES: "Node count",
    SearchMode.CLOCK: "Game clock (both players)",
}

ANIMATION_LABELS: Final = {
    MoveAnimation.OFF: "Instant (no animation)",
    MoveAnimation.FAST: "Fast slide",
    MoveAnimation.NORMAL: "Normal slide",
    MoveAnimation.SLOW: "Slow slide",
}

FEATURE_LABELS: Final = {
    "transposition_table": "Transposition table",
    "quiescence": "Quiescence search",
    "pvs": "Principal variation search",
    "aspiration": "Aspiration windows",
    "null_move": "Null-move pruning",
    "late_move_reductions": "Late move reductions",
    "futility": "Futility pruning",
    "late_move_pruning": "Late move pruning",
    "check_extension": "Check extension",
    "killers": "Killer moves",
    "history": "History heuristic",
    "see_pruning": "SEE pruning in quiescence",
}


def _note(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("faint")
    label.setWordWrap(True)
    return label


def _spin(low: int, high: int, suffix: str = "", step: int = 1) -> QSpinBox:
    box = QSpinBox()
    box.setRange(low, high)
    box.setSingleStep(step)
    if suffix:
        box.setSuffix(suffix)
    return box


class SettingsDialog(QDialog):
    applied = Signal(object)  # Preferences
    clear_hash_requested = Signal()
    test_sound_requested = Signal(int)  # volume

    def __init__(
        self,
        preferences: Preferences,
        location: str = "",
        confirm_hash: Callable[[int], bool] | None = None,
        parent: QWidget | None = None,
        sound_problem: str = "",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setModal(True)
        self.setMinimumWidth(580)
        self._confirm_hash = confirm_hash or (lambda size: True)
        self._applied_hash = preferences.engine.hash_mb
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._board_tab(), "Board")
        self.tabs.addTab(self._opponent_tab(), "Opponent")
        self.tabs.addTab(self._analysis_tab(), "Analysis")
        self.tabs.addTab(self._sound_tab(sound_problem), "Sound")
        self.tabs.addTab(self._advanced_tab(location), "Advanced")
        layout.addWidget(self.tabs)
        self.status = _note("")
        layout.addWidget(self.status)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.RestoreDefaults
            | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.Apply
            | QDialogButtonBox.StandardButton.Ok
        )
        restore = self.buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults)
        restore.setText("Restore defaults")
        plain_buttons(self.buttons)
        self.buttons.clicked.connect(self._on_button)
        layout.addWidget(self.buttons)
        self.set_preferences(preferences)

    # ------------------------------------------------------------------ tabs

    def _board_tab(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self.board_theme = QComboBox()
        for key in BOARD_THEME_KEYS:
            self.board_theme.addItem(theme.BOARD_THEMES[key].name, key)
        form.addRow("Board colours", self.board_theme)
        self.orientation = QComboBox()
        self.orientation.addItem("Your colour at the bottom", Orientation.PLAYER)
        self.orientation.addItem("White at the bottom", Orientation.WHITE)
        form.addRow("Orientation", self.orientation)
        self.move_animation = QComboBox()
        for speed, text in ANIMATION_LABELS.items():
            self.move_animation.addItem(text, speed)
        form.addRow("Piece movement", self.move_animation)
        self.show_coordinates = QCheckBox("Show coordinates")
        self.show_legal_moves = QCheckBox("Show legal moves of the selected piece")
        self.highlight_last_move = QCheckBox("Highlight the last move")
        self.highlight_check = QCheckBox("Highlight a king in check")
        for box in (
            self.show_coordinates,
            self.show_legal_moves,
            self.highlight_last_move,
            self.highlight_check,
        ):
            form.addRow(box)
        form.addRow(_note("Board settings apply immediately and never affect the game."))
        return page

    def _sound_tab(self, problem: str) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self.sound_enabled = QCheckBox("Play sounds for moves, captures, checks and game results")
        form.addRow(self.sound_enabled)
        row = QHBoxLayout()
        self.sound_volume = QSlider(Qt.Orientation.Horizontal)
        self.sound_volume.setRange(0, 100)
        self.sound_volume.setSingleStep(5)
        self.sound_volume.setPageStep(10)
        self.sound_volume.setAccessibleName("Sound volume")
        self.volume_label = QLabel()
        self.volume_label.setMinimumWidth(40)
        self.sound_volume.valueChanged.connect(lambda v: self.volume_label.setText(f"{v} %"))
        row.addWidget(self.sound_volume, 1)
        row.addWidget(self.volume_label)
        form.addRow("Volume", row)
        self.test_sound = QPushButton("Play a test sound")
        self.test_sound.clicked.connect(self._request_test_sound)
        test_row = QHBoxLayout()
        test_row.addWidget(self.test_sound)
        test_row.addStretch(1)
        form.addRow("", test_row)
        self.sound_enabled.toggled.connect(self._update_sound_controls)
        self.sound_problem = QLabel(problem)
        self.sound_problem.setObjectName("error")
        self.sound_problem.setWordWrap(True)
        self.sound_problem.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.sound_problem.setVisible(bool(problem))
        self._sound_possible = not problem
        form.addRow(self.sound_problem)
        form.addRow(
            _note(
                "Sound settings apply immediately. The sounds are original to ferz, "
                "synthesised from a model of wooden pieces on a board."
            )
        )
        return page

    def _request_test_sound(self) -> None:
        self.test_sound_requested.emit(self.sound_volume.value())

    def _update_sound_controls(self) -> None:
        on = self.sound_enabled.isChecked()
        self.sound_volume.setEnabled(on)
        self.test_sound.setEnabled(on and self._sound_possible)

    def _opponent_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self.mode = QComboBox()
        for mode, text in MODE_LABELS.items():
            self.mode.addItem(text, mode)
        form.addRow("Search limit", self.mode)
        self.limit_stack = QStackedWidget()
        self.depth_spin = _spin(1, DEPTH_MAX, " plies")
        self.movetime = QDoubleSpinBox()
        self.movetime.setRange(0.05, 600.0)
        self.movetime.setDecimals(2)
        self.movetime.setSingleStep(0.5)
        self.movetime.setSuffix(" s")
        self.nodes = _spin(100, 100_000_000, " nodes", 1000)
        clock = QWidget()
        clock_form = QFormLayout(clock)
        clock_form.setContentsMargins(0, 0, 0, 0)
        self.clock_initial = QDoubleSpinBox()
        self.clock_initial.setRange(10 / 60, CLOCK_INITIAL_MAX_S / 60)
        self.clock_initial.setDecimals(1)
        self.clock_initial.setSuffix(" min")
        self.clock_increment = _spin(0, CLOCK_INCREMENT_MAX_S, " s")
        self.clock_moves = _spin(0, CLOCK_MOVES_MAX, " moves")
        self.clock_moves.setSpecialValueText("Whole game")
        clock_form.addRow("Time per player", self.clock_initial)
        clock_form.addRow("Increment per move", self.clock_increment)
        clock_form.addRow("Time added every", self.clock_moves)
        for widget in (self.depth_spin, self.movetime, self.nodes, clock):
            self.limit_stack.addWidget(widget)
        form.addRow("Limit", self.limit_stack)
        self.mode.currentIndexChanged.connect(self.limit_stack.setCurrentIndex)
        presets = QHBoxLayout()
        self.preset_buttons: dict[str, QPushButton] = {}
        for name, preset in PRESETS.items():
            button = QPushButton(name)
            button.setToolTip(f"Search limit: {preset.describe()}")
            button.clicked.connect(lambda _=False, p=preset: self._use_preset(p))
            presets.addWidget(button)
            self.preset_buttons[name] = button
        form.addRow("Presets", presets)
        described = ", ".join(f"{n} = {p.describe().lower()}" for n, p in PRESETS.items())
        form.addRow(
            _note(f"{described}. Presets only set the search limit; no strength is implied.")
        )

        self.hash = _spin(HASH_MIN_MB, HASH_MAX_MB, " MB")
        self.hash.valueChanged.connect(self._update_hash_warning)
        hash_row = QHBoxLayout()
        hash_row.addWidget(self.hash, 1)
        self.clear_hash = QPushButton("Clear hash")
        self.clear_hash.setToolTip("Forget the positions the opponent has already searched")
        self.clear_hash.clicked.connect(self._on_clear_hash)
        hash_row.addWidget(self.clear_hash)
        form.addRow("Hash table", hash_row)
        self.hash_warning = QLabel()
        self.hash_warning.setObjectName("error")
        self.hash_warning.setWordWrap(True)
        form.addRow(self.hash_warning)
        self.overhead = _spin(0, OVERHEAD_MAX_MS, " ms", 10)
        self.overhead.setToolTip("Time kept in reserve per move in clock games")
        form.addRow("Move overhead", self.overhead)
        layout.addLayout(form)
        layout.addWidget(
            _note(
                "Search limits, hash and overhead apply from the engine's next move; a search "
                "in progress restarts with the new limit. Switching to or from the game clock, "
                "or changing the time control, applies when the next game starts."
            )
        )
        layout.addStretch(1)
        return page

    def _analysis_tab(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self.analysis_enabled = QCheckBox("Rate moves automatically")
        form.addRow(self.analysis_enabled)
        self.analysis_depth = _spin(ANALYSIS_DEPTH_MIN, ANALYSIS_DEPTH_MAX, " plies")
        form.addRow("Analysis depth", self.analysis_depth)
        self.both_sides = QCheckBox("Rate the engine's moves too")
        form.addRow(self.both_sides)
        self.show_ratings = QCheckBox("Show move ratings")
        self.show_eval_bar = QCheckBox("Show the evaluation bar")
        form.addRow(self.show_ratings)
        form.addRow(self.show_eval_bar)
        form.addRow(
            _note(
                "Analysis settings apply immediately. A new depth re-rates every move of the "
                "game. Depth 6 takes about 0.4 s per move; each extra ply roughly doubles it. "
                "Ratings use a fixed depth (not a time budget) so that the searches before and "
                "after a move are comparable."
            )
        )
        return page

    def _advanced_tab(self, location: str) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        heading = QLabel("Experimental: opponent search features")
        heading.setObjectName("heading")
        layout.addWidget(heading)
        layout.addWidget(
            _note(
                "For experiments and testing. Turning features off makes the opponent weaker "
                "and slower. They apply from the engine's next search; move ratings always "
                "use all features."
            )
        )
        self.features: dict[str, QCheckBox] = {}
        grid = QFormLayout()
        for f in fields(SearchConfig):
            box = QCheckBox(FEATURE_LABELS.get(f.name, f.name))
            self.features[f.name] = box
            grid.addRow(box)
        layout.addLayout(grid)
        enable_all = QPushButton("Enable all")
        enable_all.clicked.connect(self._enable_all_features)
        layout.addWidget(enable_all)
        layout.addStretch(1)
        if location:
            layout.addWidget(_note(f"Settings are saved in {location}"))
        return page

    # ------------------------------------------------------------------ values

    def set_preferences(self, preferences: Preferences) -> None:
        a, e, n = preferences.appearance, preferences.engine, preferences.analysis
        self.board_theme.setCurrentIndex(self.board_theme.findData(a.board_theme))
        self.orientation.setCurrentIndex(self.orientation.findData(a.orientation))
        self.move_animation.setCurrentIndex(self.move_animation.findData(a.move_animation))
        self.sound_enabled.setChecked(a.sound_enabled)
        self.sound_volume.setValue(a.sound_volume)
        self.volume_label.setText(f"{a.sound_volume} %")
        self._update_sound_controls()
        self.show_coordinates.setChecked(a.show_coordinates)
        self.show_legal_moves.setChecked(a.show_legal_moves)
        self.highlight_last_move.setChecked(a.highlight_last_move)
        self.highlight_check.setChecked(a.highlight_check)
        self._set_engine(e)
        self.hash.setValue(e.hash_mb)
        self.overhead.setValue(e.move_overhead_ms)
        for name, box in self.features.items():
            box.setChecked(bool(getattr(e.features, name)))
        self.analysis_enabled.setChecked(n.enabled)
        self.analysis_depth.setValue(n.depth)
        self.both_sides.setChecked(n.both_sides)
        self.show_ratings.setChecked(n.show_ratings)
        self.show_eval_bar.setChecked(n.show_eval_bar)
        self._update_hash_warning()

    def _set_engine(self, e: EngineSettings) -> None:
        self.mode.setCurrentIndex(self.mode.findData(e.mode))
        self.limit_stack.setCurrentIndex(self.mode.currentIndex())
        self.depth_spin.setValue(e.depth)
        self.movetime.setValue(e.movetime_ms / 1000)
        self.nodes.setValue(e.nodes)
        self.clock_initial.setValue(e.time_control.initial_s / 60)
        self.clock_increment.setValue(e.time_control.increment_s)
        self.clock_moves.setValue(e.time_control.moves_per_period)

    def _use_preset(self, preset: EngineSettings) -> None:
        self.mode.setCurrentIndex(self.mode.findData(preset.mode))
        if preset.mode is SearchMode.DEPTH:
            self.depth_spin.setValue(preset.depth)
        elif preset.mode is SearchMode.MOVETIME:
            self.movetime.setValue(preset.movetime_ms / 1000)
        elif preset.mode is SearchMode.NODES:
            self.nodes.setValue(preset.nodes)

    def preferences(self) -> Preferences:
        """The preferences shown in the dialog (always valid: controls are range-limited)."""
        appearance = AppearanceSettings(
            board_theme=str(self.board_theme.currentData()),
            show_coordinates=self.show_coordinates.isChecked(),
            show_legal_moves=self.show_legal_moves.isChecked(),
            highlight_last_move=self.highlight_last_move.isChecked(),
            highlight_check=self.highlight_check.isChecked(),
            orientation=self.orientation.currentData(),
            move_animation=self.move_animation.currentData(),
            sound_enabled=self.sound_enabled.isChecked(),
            sound_volume=self.sound_volume.value(),
        )
        features = replace(
            SearchConfig(), **{name: box.isChecked() for name, box in self.features.items()}
        )
        initial_s = max(10, min(CLOCK_INITIAL_MAX_S, round(self.clock_initial.value() * 60)))
        engine = EngineSettings(
            mode=self.mode.currentData(),
            depth=self.depth_spin.value(),
            movetime_ms=max(50, round(self.movetime.value() * 1000)),
            nodes=self.nodes.value(),
            hash_mb=self.hash.value(),
            move_overhead_ms=self.overhead.value(),
            time_control=TimeControl(
                initial_s, self.clock_increment.value(), self.clock_moves.value()
            ),
            features=features,
        )
        analysis = AnalysisSettings(
            enabled=self.analysis_enabled.isChecked(),
            depth=self.analysis_depth.value(),
            both_sides=self.both_sides.isChecked(),
            show_eval_bar=self.show_eval_bar.isChecked(),
            show_ratings=self.show_ratings.isChecked(),
        )
        return Preferences(appearance, engine, analysis)

    # ------------------------------------------------------------------ actions

    def _update_hash_warning(self) -> None:
        size = self.hash.value()
        if size > HASH_WARN_MB:
            # Figures from BENCHMARKS §6: slots are reserved up front, entries use about 0.66 of
            # the nominal size once full, and 128 MB has 2**20 slots.
            self.hash_warning.setText(
                f"{size} MB: the table's slots are reserved at once and it grows to about "
                f"{round(size * 0.66)} MB as it fills. At ferz's speed (6-14 k nodes/s) a "
                "one-minute search visits under a million positions; 128 MB holds about a "
                "million."
            )
            self.hash_warning.show()
        else:
            self.hash_warning.hide()

    def _enable_all_features(self) -> None:
        for box in self.features.values():
            box.setChecked(True)

    def _on_clear_hash(self) -> None:
        self.clear_hash_requested.emit()
        self.status.setText("Hash cleared (after the current search, if one is running).")

    def apply(self) -> bool:
        """Emit the current preferences; False if the user declined a large hash."""
        preferences = self.preferences()
        size = preferences.engine.hash_mb
        if size > HASH_WARN_MB and size != self._applied_hash and not self._confirm_hash(size):
            self.status.setText("Not applied: the hash size was not confirmed.")
            return False
        self._applied_hash = size
        self.applied.emit(preferences)
        return True

    def _on_button(self, button: QAbstractButton) -> None:
        role = self.buttons.standardButton(button)
        if role == QDialogButtonBox.StandardButton.RestoreDefaults:
            self.set_preferences(Preferences())
            self.status.setText("Defaults restored in this dialog; Apply or OK to use them.")
        elif role == QDialogButtonBox.StandardButton.Apply:
            if self.apply():
                self.status.setText("Applied and saved.")
        elif role == QDialogButtonBox.StandardButton.Ok:
            if self.apply():
                self.accept()
        else:
            self.reject()

    def show_message(self, text: str) -> None:
        self.status.setText(text)
