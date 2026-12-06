"""Saving and loading :class:`Preferences` as JSON (pure Python; the Qt store is separate).

The format is a JSON object ``{"schema": 1, "appearance": {...}, "engine": {...}, ...}`` with
plain values only (numbers, booleans, strings; enums by value). Loading never trusts the data:

* anything that is not valid JSON, or not an object, gives the defaults;
* each field is checked on its own (type, then the dataclass's own validation) and falls back
  to its default if it is wrong, so one bad value does not reset everything;
* unknown keys (from a newer version, or typos) are ignored;
* every fallback is reported in the returned list of warnings.

No code is ever executed from the data (no pickle, no ``eval``).
"""

from __future__ import annotations

import dataclasses
import enum
import json
from typing import Any, Final

from ferz.gui.settings import (
    AnalysisSettings,
    AppearanceSettings,
    EngineSettings,
    Preferences,
    TimeControl,
)
from ferz.search.search import SearchConfig

SCHEMA_VERSION: Final = 1


# Nested dataclasses that may appear as field values, by their type.
_NESTED: Final[dict[type, type]] = {TimeControl: TimeControl, SearchConfig: SearchConfig}


def to_dict(preferences: Preferences) -> dict[str, Any]:
    def encode(value: object) -> object:
        if dataclasses.is_dataclass(value) and not isinstance(value, type):
            return {f.name: encode(getattr(value, f.name)) for f in dataclasses.fields(value)}
        if isinstance(value, enum.Enum):
            return value.value
        return value

    data = encode(preferences)
    assert isinstance(data, dict)
    return {"schema": SCHEMA_VERSION, **data}


def to_json(preferences: Preferences) -> str:
    return json.dumps(to_dict(preferences), indent=2, sort_keys=True)


def from_json(text: str | None) -> tuple[Preferences, list[str]]:
    """Parse saved preferences; returns (preferences, warnings). Never raises."""
    if not text:
        return Preferences(), []
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as exc:
        return Preferences(), [f"saved settings are not valid JSON ({exc}); using defaults"]
    return from_dict(data)


def from_dict(data: object) -> tuple[Preferences, list[str]]:
    warnings: list[str] = []
    if not isinstance(data, dict):
        return Preferences(), ["saved settings are not an object; using defaults"]
    schema = data.get("schema")
    if schema != SCHEMA_VERSION:
        warnings.append(
            f"settings schema {schema!r} (expected {SCHEMA_VERSION}); reading what fits"
        )
    sections: dict[str, object] = {}
    for f in dataclasses.fields(Preferences):
        default = f.default if f.default is not dataclasses.MISSING else None
        assert default is not None
        sections[f.name] = _load(type(default), default, data.get(f.name), f.name, warnings)
    return Preferences(**sections), warnings  # type: ignore[arg-type]


def _load[T](cls: type[T], default: T, raw: object, path: str, warnings: list[str]) -> T:
    """Rebuild a dataclass from ``raw`` field by field, keeping ``default`` where invalid."""
    if raw is None:
        return default
    if not isinstance(raw, dict):
        warnings.append(f"{path}: expected an object; using defaults")
        return default
    value = default
    for f in dataclasses.fields(cls):  # type: ignore[arg-type]
        if f.name not in raw:
            continue
        current = getattr(default, f.name)
        name = f"{path}.{f.name}"
        candidate = _convert(current, raw[f.name], name, warnings)
        if candidate is _INVALID:
            warnings.append(f"{name}: invalid value {raw[f.name]!r}; using {_show(current)}")
            continue
        try:
            value = dataclasses.replace(value, **{f.name: candidate})  # type: ignore[type-var]
        except (ValueError, TypeError) as exc:
            warnings.append(f"{name}: {exc}; using {_show(current)}")
    return value


_INVALID: Final = object()


def _convert(current: object, raw: object, name: str, warnings: list[str]) -> object:
    """``raw`` converted to the type of ``current``, or ``_INVALID``."""
    kind = type(current)
    if kind in _NESTED:
        return _load(kind, current, raw, name, warnings)
    if isinstance(current, enum.Enum):
        try:
            return type(current)(raw)
        except ValueError:
            return _INVALID
    if isinstance(current, bool):
        return raw if isinstance(raw, bool) else _INVALID
    if isinstance(current, int):
        return raw if isinstance(raw, int) and not isinstance(raw, bool) else _INVALID
    if isinstance(current, str):
        return raw if isinstance(raw, str) else _INVALID
    return _INVALID


def _show(value: object) -> str:
    return repr(value.value) if isinstance(value, enum.Enum) else repr(value)


__all__ = [
    "SCHEMA_VERSION",
    "AnalysisSettings",
    "AppearanceSettings",
    "EngineSettings",
    "from_dict",
    "from_json",
    "to_dict",
    "to_json",
]
