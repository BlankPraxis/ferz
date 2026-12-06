"""Where preferences live: a per-user INI file managed by ``QSettings``.

The JSON document from :mod:`ferz.gui.preferences` is stored under one key of
``QSettings(IniFormat, UserScope, "ferz", "ferz")``:

* Linux: ``~/.config/ferz/ferz.ini`` (``$XDG_CONFIG_HOME`` if set)
* Windows: ``%APPDATA%\\ferz\\ferz.ini``
* macOS: ``~/Library/Preferences/ferz/ferz.ini`` (Qt's IniFormat location)

Nothing is ever written next to the installed package.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QSettings

from ferz.gui.preferences import from_json, to_json
from ferz.gui.settings import Preferences

log = logging.getLogger(__name__)

KEY = "preferences/json"


class PreferenceStore:
    def __init__(self, settings: QSettings | None = None) -> None:
        self._settings = settings or QSettings(
            QSettings.Format.IniFormat, QSettings.Scope.UserScope, "ferz", "ferz"
        )

    @property
    def location(self) -> str:
        return self._settings.fileName()

    def load(self) -> tuple[Preferences, list[str]]:
        """Saved preferences (defaults where missing or invalid) and what was wrong."""
        raw = self._settings.value(KEY)
        preferences, warnings = from_json(raw if isinstance(raw, str) else None)
        if raw is not None and not isinstance(raw, str):
            warnings.append("saved settings have an unexpected type; using defaults")
        for warning in warnings:
            log.warning("preferences (%s): %s", self.location, warning)
        return preferences, warnings

    def save(self, preferences: Preferences) -> bool:
        """Write ``preferences``; returns False (and logs) if the file could not be written."""
        self._settings.setValue(KEY, to_json(preferences))
        self._settings.sync()
        ok = self._settings.status() == QSettings.Status.NoError
        if not ok:
            log.error("could not save preferences to %s", self.location)
        return ok
