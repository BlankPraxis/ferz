"""New Game dialog: colour, opponent strength preset and start position (with FEN check)."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from ferz.core.constants import BLACK, WHITE
from ferz.core.fen import FenError
from ferz.core.position import InvalidPositionError, Position
from ferz.gui.dialogs import plain_buttons
from ferz.gui.settings import PRESETS, EngineSettings, GameSetup, preset_name

CUSTOM = "Custom"


class NewGameDialog(QDialog):
    def __init__(
        self,
        engine: EngineSettings,
        human_color: int | None = WHITE,
        fen: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("New game")
        self.setModal(True)
        self.setMinimumWidth(460)
        self._engine = engine
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)

        layout.addWidget(_heading("Play as"))
        colours = QHBoxLayout()
        self.colour_group = QButtonGroup(self)
        self.colour_buttons: dict[int | None, QPushButton] = {}
        for value, text in ((WHITE, "White"), (None, "Random"), (BLACK, "Black")):
            button = QPushButton(text)
            button.setCheckable(True)
            button.setObjectName("segment")
            self.colour_group.addButton(button)
            self.colour_buttons[value] = button
            colours.addWidget(button)
        self.colour_buttons[human_color].setChecked(True)
        layout.addLayout(colours)

        layout.addSpacing(6)
        layout.addWidget(_heading("Opponent"))
        self.preset = QComboBox()
        for name, preset in PRESETS.items():
            self.preset.addItem(f"{name} — {preset.describe()}", name)
        self.preset.addItem(f"{CUSTOM} — {engine.describe()} (from Settings)", CUSTOM)
        current = preset_name(engine) or CUSTOM
        self.preset.setCurrentIndex(self.preset.findData(current))
        layout.addWidget(self.preset)
        hint = QLabel("Presets only change the search limit. Everything else is in Settings.")
        hint.setObjectName("faint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        layout.addSpacing(6)
        layout.addWidget(_heading("Start position"))
        self.standard = QRadioButton("Standard starting position")
        self.custom = QRadioButton("From FEN")
        self.fen = QLineEdit()
        self.fen.setPlaceholderText("e.g. 4k3/8/8/8/8/8/4P3/4K3 w - - 0 1")
        self.fen_error = QLabel()
        self.fen_error.setObjectName("error")
        self.fen_error.setWordWrap(True)
        layout.addWidget(self.standard)
        layout.addWidget(self.custom)
        layout.addWidget(self.fen)
        layout.addWidget(self.fen_error)
        if fen:
            self.custom.setChecked(True)
            self.fen.setText(fen)
        else:
            self.standard.setChecked(True)
        self.standard.toggled.connect(self._validate)
        self.fen.textChanged.connect(self._on_fen_edited)

        buttons = QDialogButtonBox()
        self.start = buttons.addButton("Start game", QDialogButtonBox.ButtonRole.AcceptRole)
        self.start.setObjectName("primary")
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        plain_buttons(buttons)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addSpacing(8)
        layout.addWidget(buttons)
        self._validate()

    def _on_fen_edited(self) -> None:
        if self.fen.text().strip() and not self.custom.isChecked():
            self.custom.setChecked(True)
        self._validate()

    def _validate(self) -> None:
        self.fen.setEnabled(self.custom.isChecked())
        error = ""
        if self.custom.isChecked():
            text = self.fen.text().strip()
            if not text:
                error = "Enter a FEN, or choose the standard position."
            else:
                try:
                    Position.from_fen(text)
                except (FenError, InvalidPositionError) as exc:
                    error = str(exc)
        self.fen_error.setText(error)
        self.fen_error.setVisible(bool(error))
        self.start.setEnabled(not error)

    def setup(self) -> GameSetup:
        colour = next(c for c, b in self.colour_buttons.items() if b.isChecked())
        fen = self.fen.text().strip() if self.custom.isChecked() else None
        return GameSetup(colour, fen or None)

    def engine_settings(self) -> EngineSettings:
        """The chosen preset's search limit applied to the current engine settings."""
        name = self.preset.currentData()
        if name == CUSTOM or name not in PRESETS:
            return self._engine
        preset = PRESETS[name]
        return replace(
            self._engine,
            mode=preset.mode,
            depth=preset.depth,
            movetime_ms=preset.movetime_ms,
            nodes=preset.nodes,
        )


def _heading(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("heading")
    return label
