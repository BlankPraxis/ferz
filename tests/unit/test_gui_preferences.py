"""Preferences: JSON round trip and defensive loading (pure Python; no Qt needed)."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from ferz import SearchConfig, SearchLimits
from ferz.gui.preferences import SCHEMA_VERSION, from_dict, from_json, to_dict, to_json
from ferz.gui.settings import (
    AnalysisSettings,
    AppearanceSettings,
    EngineSettings,
    MoveAnimation,
    Orientation,
    Preferences,
    SearchMode,
    TimeControl,
)

CUSTOM = Preferences(
    AppearanceSettings("walnut", False, False, True, False, Orientation.WHITE, MoveAnimation.FAST),
    EngineSettings(
        mode=SearchMode.CLOCK,
        depth=9,
        movetime_ms=1500,
        nodes=5000,
        hash_mb=128,
        move_overhead_ms=0,
        time_control=TimeControl(5400, 30, 40),
        features=replace(SearchConfig(), null_move=False, aspiration=False),
    ),
    AnalysisSettings(False, 4, False, False, True),
)


@pytest.mark.parametrize("prefs", [Preferences(), CUSTOM])
def test_round_trip(prefs: Preferences) -> None:
    text = to_json(prefs)
    assert json.loads(text)["schema"] == SCHEMA_VERSION
    assert from_json(text) == (prefs, [])


def test_values_are_plain_json() -> None:
    data = to_dict(CUSTOM)
    assert data["engine"]["mode"] == "clock" and data["appearance"]["orientation"] == "white"
    assert data["appearance"]["move_animation"] == "fast"
    assert data["engine"]["time_control"] == {
        "initial_s": 5400,
        "increment_s": 30,
        "moves_per_period": 40,
    }
    assert data["engine"]["features"]["null_move"] is False


@pytest.mark.parametrize("text", [None, ""])
def test_nothing_saved_gives_defaults_silently(text: str | None) -> None:
    assert from_json(text) == (Preferences(), [])


@pytest.mark.parametrize("text", ["{not json", "[1, 2]", "42", '"text"', "null"])
def test_corrupted_documents_give_defaults_with_a_warning(text: str) -> None:
    prefs, warnings = from_json(text)
    assert prefs == Preferences()
    assert warnings


def test_each_bad_field_falls_back_on_its_own() -> None:
    data = to_dict(CUSTOM)
    data["engine"]["depth"] = 99  # out of range
    data["engine"]["hash_mb"] = True  # a bool is not a number here
    data["engine"]["mode"] = "turbo"  # unknown enum value
    data["engine"]["time_control"]["initial_s"] = 1  # below the minimum
    data["appearance"]["board_theme"] = "neon"  # unknown theme
    data["appearance"]["show_coordinates"] = 1  # an int is not a bool here
    data["analysis"]["depth"] = "6"  # a string is not a number
    prefs, warnings = from_dict(data)
    default_engine, default_tc = EngineSettings(), TimeControl()
    assert prefs.engine.depth == default_engine.depth
    assert prefs.engine.hash_mb == default_engine.hash_mb
    assert prefs.engine.mode is default_engine.mode
    assert prefs.engine.time_control.initial_s == default_tc.initial_s
    assert prefs.appearance.board_theme == "meadow" and prefs.appearance.show_coordinates
    assert prefs.analysis.depth == AnalysisSettings().depth
    # Everything valid was kept.
    assert prefs.engine.time_control.moves_per_period == 40
    assert prefs.engine.features.null_move is False
    assert prefs.appearance.orientation is Orientation.WHITE
    assert prefs.analysis.enabled is False
    assert len(warnings) == 7


def test_unknown_keys_and_other_schema_versions() -> None:
    data = to_dict(CUSTOM)
    data["schema"] = SCHEMA_VERSION + 1
    data["window"] = {"x": 3}  # a section this version does not know
    data["engine"]["__class__"] = "os.system"  # keys never select code
    data["engine"]["ponder"] = True
    prefs, warnings = from_dict(data)
    assert prefs == CUSTOM
    assert len(warnings) == 1 and "schema" in warnings[0]


def test_sections_of_the_wrong_shape() -> None:
    prefs, warnings = from_dict({"schema": SCHEMA_VERSION, "engine": [1], "analysis": None})
    assert prefs == Preferences()
    assert warnings == ["engine: expected an object; using defaults"]


# --------------------------------------------------------------------------- settings model


def test_time_control_validation_and_description() -> None:
    assert TimeControl(300, 2).describe() == "5+2"
    assert TimeControl(90, 0).describe() == "1.5+0"
    assert TimeControl(5400, 30, 40).describe() == "40 moves / 90 min +30 s"
    for bad in ({"initial_s": 5}, {"increment_s": -1}, {"moves_per_period": 101}):
        with pytest.raises(ValueError):
            TimeControl(**bad)


def test_clock_mode_limits() -> None:
    clock = EngineSettings(mode=SearchMode.CLOCK, time_control=TimeControl(180, 3))
    assert clock.uses_clock and clock.describe() == "Clock 3+3"
    with pytest.raises(ValueError):
        clock.limits()
    assert clock.clock_limits(60_000, 0, 12) == SearchLimits(
        wtime=60_000, btime=1, winc=3000, binc=3000, movestogo=12
    )


def test_appearance() -> None:
    with pytest.raises(ValueError):
        AppearanceSettings(board_theme="neon")
    player, white = AppearanceSettings(), AppearanceSettings(orientation=Orientation.WHITE)
    assert player.flipped_for(1) and not player.flipped_for(0)
    assert not white.flipped_for(1)
