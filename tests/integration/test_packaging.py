"""Build the wheel and install it into a fresh virtual environment (slow, offline)."""

from __future__ import annotations

import os
import subprocess
import sys
import venv
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.slow
def test_wheel_installs_and_runs_in_isolation(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    build = subprocess.run(
        [sys.executable, "-m", "build", "--wheel", "--no-isolation", "--outdir", str(dist)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert build.returncode == 0, build.stderr
    wheel = next(dist.glob("ferz-*.whl"))

    env_dir = tmp_path / "venv"
    venv.create(env_dir, with_pip=True)
    bin_dir = env_dir / ("Scripts" if os.name == "nt" else "bin")
    python = bin_dir / ("python.exe" if os.name == "nt" else "python")
    install = subprocess.run(
        [str(python), "-m", "pip", "install", "--no-index", str(wheel)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert install.returncode == 0, install.stderr

    workdir = tmp_path / "elsewhere"  # not the repository: nothing importable from the checkout
    workdir.mkdir()
    ferz_exe = bin_dir / ("ferz.exe" if os.name == "nt" else "ferz")

    def run(args: list[str], stdin: str | None = None) -> str:
        proc = subprocess.run(
            args, cwd=workdir, input=stdin, capture_output=True, text=True, check=False
        )
        assert proc.returncode == 0, proc.stderr
        return proc.stdout

    assert run([str(ferz_exe), "--version"]).startswith("ferz ")
    assert "Nodes: 8902" in run([str(ferz_exe), "perft", "--depth", "3"])
    uci = run([str(ferz_exe)], stdin="uci\nisready\ngo depth 3\n")
    assert "uciok" in uci and "readyok" in uci and "bestmove " in uci
    code = (
        "import sys, ferz; "
        "r = ferz.Engine().search(ferz.Position(), ferz.SearchLimits(depth=3)); "
        "assert r.best_move; assert 'chess' not in sys.modules; "
        "print(ferz.__file__)"
    )
    location = run([str(python), "-c", code]).strip()
    assert str(env_dir) in location
