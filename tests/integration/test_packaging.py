"""Build the distributions and install them into fresh virtual environments (slow).

The core install runs offline (``--no-index``): ferz has no runtime dependencies. The GUI
install needs PySide6 from the package index (or pip's cache); when that cannot be reached the
test is skipped, not failed.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tarfile
import venv
import zipfile
from pathlib import Path

import pytest

import ferz

ROOT = Path(__file__).resolve().parents[2]
PIECES = {f"{c}{p}.svg" for c in "wb" for p in "KQRBNP"}
ICONS = {"ferz.svg", "check.svg"}
SOUNDS = {
    f"{name}.wav" for name in ("move", "capture", "castle", "check", "promote", "start", "end")
}
NETWORK_ERRORS = ("No matching distribution", "Could not find a version", "connection", "resolve")

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def dist(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("dist")
    build = subprocess.run(
        [sys.executable, "-m", "build", "--no-isolation", "--outdir", str(out)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert build.returncode == 0, build.stderr
    return out


def wheel_of(dist: Path) -> Path:
    return next(dist.glob(f"ferz-{ferz.__version__}-*.whl"))


class Env:
    """A fresh virtual environment, used from a directory outside the repository."""

    def __init__(self, root: Path) -> None:
        venv.create(root / "venv", with_pip=True)
        bin_dir = root / "venv" / ("Scripts" if os.name == "nt" else "bin")
        self.dir = root / "venv"
        self.python = bin_dir / ("python.exe" if os.name == "nt" else "python")
        self.ferz = bin_dir / ("ferz.exe" if os.name == "nt" else "ferz")
        self.workdir = root / "elsewhere"  # nothing importable from the checkout
        self.workdir.mkdir()
        self.env = {**os.environ, "XDG_CONFIG_HOME": str(root / "config")}
        self.env.pop("PYTHONPATH", None)

    def pip(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(self.python), "-m", "pip", "install", "--disable-pip-version-check", *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def run(self, args: list[str], stdin: str | None = None, code: int = 0) -> str:
        proc = subprocess.run(
            args,
            cwd=self.workdir,
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
            env=self.env,
            timeout=300,
        )
        assert proc.returncode == code, proc.stdout + proc.stderr
        return proc.stdout + proc.stderr


def test_wheel_contents_and_metadata(dist: Path) -> None:
    with zipfile.ZipFile(wheel_of(dist)) as wheel:
        names = set(wheel.namelist())
        meta_name = next(n for n in names if n.endswith(".dist-info/METADATA"))
        metadata = wheel.read(meta_name).decode()
    assets = "ferz/gui/assets"
    assert {n.rsplit("/", 1)[1] for n in names if n.startswith(f"{assets}/pieces/")} == PIECES
    assert {n.rsplit("/", 1)[1] for n in names if n.startswith(f"{assets}/icons/")} == ICONS
    assert {n.rsplit("/", 1)[1] for n in names if n.startswith(f"{assets}/sounds/")} == SOUNDS
    assert "ferz/py.typed" in names
    assert not any("__pycache__" in n or n.endswith(".pyc") for n in names)
    assert not any(n.startswith(("tests/", "docs/", "benchmarks/")) for n in names)
    assert f"Version: {ferz.__version__}" in metadata
    assert "Provides-Extra: gui" in metadata
    requires = [line for line in metadata.splitlines() if line.startswith("Requires-Dist:")]
    # Every requirement is behind an extra: a plain install pulls in nothing.
    assert requires and all("extra ==" in line for line in requires)
    assert any("pyside6-essentials" in line.lower() and "gui" in line for line in requires)


def test_sdist_contents(dist: Path) -> None:
    sdist = next(dist.glob(f"ferz-{ferz.__version__}.tar.gz"))
    with tarfile.open(sdist) as tar:
        names = {name.split("/", 1)[1] for name in tar.getnames() if "/" in name}
    for required in (
        "README.md",
        "CHANGELOG.md",
        "LICENSE",
        "pyproject.toml",
        "src/ferz/gui/assets/icons/check.svg",
        "src/ferz/gui/assets/pieces/wK.svg",
        "src/ferz/gui/assets/sounds/move.wav",
        "tools/generate_sounds.py",
        "docs/images/gui-game.png",
        "tests/gui/conftest.py",
    ):
        assert required in names, required


def test_core_wheel_installs_and_runs_in_isolation(
    dist: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    env = Env(tmp_path_factory.mktemp("core"))
    install = env.pip("--no-index", str(wheel_of(dist)))
    assert install.returncode == 0, install.stderr
    run, ferz_exe = env.run, str(env.ferz)
    assert run([ferz_exe, "--version"]).startswith(f"ferz {ferz.__version__}")
    assert "Nodes: 8902" in run([ferz_exe, "perft", "--depth", "3"])
    uci = run([ferz_exe], stdin="uci\nisready\ngo depth 3\n")
    assert "uciok" in uci and "readyok" in uci and "bestmove " in uci
    code = (
        "import sys, ferz; "
        "r = ferz.Engine().search(ferz.Position(), ferz.SearchLimits(depth=3)); "
        "assert r.best_move; assert 'chess' not in sys.modules; "
        "print(ferz.__file__)"
    )
    assert str(env.dir) in run([str(env.python), "-c", code])
    # Without the gui extra, `ferz gui` explains how to get it (exit code 3).
    assert 'pip install "ferz[gui]"' in run([ferz_exe, "gui"], code=3)


GUI_SMOKE = """
import sys, time
from ferz import SearchLimits
from ferz.gui import app as gapp
gapp.prepare_qt_environment()
app = gapp.create_application(["ferz"])
from PySide6.QtCore import QCoreApplication, QSettings
from ferz.gui.main_window import MainWindow
from ferz.gui.widgets.board import PieceRenderer
renderer = PieceRenderer()
for piece in [t | c << 3 for t in range(1, 7) for c in (0, 1)]:
    assert not renderer.pixmap(piece, 64, 1.0).isNull()
from ferz.gui.sound import SoundPlayer
silent = SoundPlayer(which=lambda _: None)
w = MainWindow(gapp.LaunchOptions(limits=SearchLimits(depth=1)), sound=silent)
w.confirmations = False
w.show()
c = w.controller
assert c.human_move("e2e4")
end = time.monotonic() + 60
while c.session.ply < 2 and time.monotonic() < end:
    QCoreApplication.processEvents()
    time.sleep(0.01)
assert c.session.ply == 2, "the engine did not reply"
assert not w.grab().isNull()
print("settings:", w.store.location)
w.close()
print("gui ok", sys.modules["PySide6"].__file__)
"""


def test_gui_wheel_installs_and_runs_in_isolation(
    dist: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    env = Env(tmp_path_factory.mktemp("gui"))
    install = env.pip(f"{wheel_of(dist)}[gui]")
    if install.returncode != 0 and any(e in install.stderr for e in NETWORK_ERRORS):
        pytest.skip(f"PySide6 is not available from the package index: {install.stderr[-300:]}")
    assert install.returncode == 0, install.stderr
    env.env["QT_QPA_PLATFORM"] = "offscreen"
    out = env.run([str(env.python), "-c", GUI_SMOKE])
    assert "gui ok" in out and str(env.dir) in out
    if sys.platform.startswith("linux"):  # elsewhere Qt uses the platform's own location
        # Preferences go to the per-user config directory, never next to the package.
        assert str(env.env["XDG_CONFIG_HOME"]) in out
    help_text = env.run([str(env.ferz), "gui", "--help"])
    assert "--color" in help_text
    # The engine interfaces are unchanged by the extra.
    assert "bestmove " in env.run([str(env.ferz)], stdin="uci\nisready\ngo depth 2\n")
