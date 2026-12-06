"""ferz desktop application (optional; requires the ``gui`` extra, i.e. PySide6).

Nothing outside this package imports it: the engine, the CLI's other commands and the UCI front end
work without Qt installed. ``ferz.cli`` imports :mod:`ferz.gui.app` lazily for ``ferz gui``.

Module map (see ``docs/GUI_ARCHITECTURE.md``):

* ``app``          — process setup (display environment, QApplication, theme) and ``run_gui``
* ``main_window``  — top-level window: layout, menus, shortcuts; wires widgets to the controller
* ``controller``   — game orchestration on the GUI thread (moves, engine turns, analysis, clocks)
* ``session``      — pure-Python game record: live position, move records, outcome (no Qt)
* ``runner``       — the single background thread that runs every engine search
* ``settings``     — validated preferences, persistence through ``QSettings``
* ``theme``        — colours, fonts and the application style sheet
* ``widgets/``     — board, evaluation bar, move list, panels
* ``dialogs/``     — new game, settings, game over
"""
