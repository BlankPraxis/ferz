"""GUI launch plumbing that must work without Qt installed (``ferz.gui.app`` imports no Qt)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from ferz.cli import main
from ferz.gui.app import prepare_qt_environment


def test_wslg_socket_is_used_when_runtime_dir_lacks_it(tmp_path: Path) -> None:
    wslg = tmp_path / "wslg"
    wslg.mkdir()
    (wslg / "wayland-0").touch()
    env = {"WAYLAND_DISPLAY": "wayland-0", "XDG_RUNTIME_DIR": str(tmp_path / "run")}
    assert prepare_qt_environment(env, "linux", str(wslg)) == str(wslg / "wayland-0")
    assert env["WAYLAND_DISPLAY"] == str(wslg / "wayland-0")


@pytest.mark.parametrize(
    ("env", "platform"),
    [
        ({"WAYLAND_DISPLAY": "wayland-0", "QT_QPA_PLATFORM": "xcb"}, "linux"),  # user's choice
        ({"WAYLAND_DISPLAY": "wayland-0"}, "win32"),
        ({}, "linux"),  # no Wayland at all
        ({"WAYLAND_DISPLAY": "/abs/wayland-0"}, "linux"),
    ],
)
def test_environment_left_alone(env: dict[str, str], platform: str, tmp_path: Path) -> None:
    (tmp_path / "wayland-0").touch()
    before = dict(env)
    assert prepare_qt_environment(env, platform, str(tmp_path)) is None
    assert env == before


def test_socket_already_in_runtime_dir(tmp_path: Path) -> None:
    (tmp_path / "wayland-0").touch()
    env = {"WAYLAND_DISPLAY": "wayland-0", "XDG_RUNTIME_DIR": str(tmp_path)}
    assert prepare_qt_environment(env, "linux", str(tmp_path)) is None


def test_gui_without_qt_prints_install_hint(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in list(sys.modules):
        if name.startswith(("PySide6", "shiboken6", "ferz.gui.")) and name != "ferz.gui.app":
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, "PySide6", None)  # makes `import PySide6` fail
    assert main(["gui"]) == 3
    err = capsys.readouterr().err
    assert "pip install" in err and "[gui]" in err


def test_gui_rejects_invalid_fen_before_starting_qt(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["gui", "--fen", "not a fen"]) == 2
    assert "error" in capsys.readouterr().err


def test_core_imports_do_not_load_qt() -> None:
    code = (
        "import sys, ferz, ferz.cli, ferz.play, ferz.protocols.uci, ferz.gui.app; "
        "loaded = [m for m in sys.modules if m.startswith(('PySide6', 'shiboken6'))]; "
        "print(loaded); sys.exit(1 if loaded else 0)"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stdout + proc.stderr
