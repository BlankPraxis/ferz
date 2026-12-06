"""Command-line interface, terminal play and the public package API."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

import ferz
from ferz import BLACK, WHITE, Engine, Position, SearchLimits
from ferz.cli import main
from ferz.play import play_game


def test_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f"ferz {ferz.__version__}"


def test_perft_and_divide(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["perft", "--depth", "3"]) == 0
    assert "Nodes: 8902" in capsys.readouterr().out
    assert main(["perft", "--depth", "2", "--divide", "--moves", "e2e4"]) == 0
    out = capsys.readouterr().out
    assert "e7e5: 29" in out and "Nodes: 600" in out  # e4 is blocked after 1...e5


def test_analyze(capsys: pytest.CaptureFixture[str]) -> None:
    fen = "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"
    assert main(["analyze", "--fen", fen, "--depth", "3"]) == 0
    out = capsys.readouterr().out
    assert "bestmove d1d8" in out and "mate 1" in out
    assert main(["analyze", "--depth", "2", "--moves", "e2e4"]) == 0
    assert "bestmove" in capsys.readouterr().out
    assert main(["analyze", "--fen", "7k/6Q1/6K1/8/8/8/8/8 b - - 0 1"]) == 0
    assert "checkmate" in capsys.readouterr().out


def test_analyze_with_movetime_and_nodes(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["analyze", "--movetime", "200"]) == 0
    assert main(["analyze", "--nodes", "500"]) == 0
    assert capsys.readouterr().out.count("bestmove") == 2


@pytest.mark.parametrize(
    "argv",
    [
        ["analyze", "--fen", "bad fen"],
        ["analyze", "--moves", "e2e5"],
        ["perft", "--depth", "1", "--fen", "8/8/8/8/8/8/8/8 w - - 0 1"],
    ],
)
def test_bad_input_exits_with_error(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(argv) == 2
    assert capsys.readouterr().err.startswith("error:")


def test_rejects_non_positive_limits(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["analyze", "--depth", "0"])
    assert exc.value.code == 2


def test_benchmark_command(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["benchmark", "--depth", "2"]) == 0
    assert "nps" in capsys.readouterr().out


# ------------------------------------------------------------------ terminal play


def _scripted(lines: list[str]) -> Iterator[str]:
    yield from lines


def _run_play(
    lines: list[str], *, color: int = WHITE, fen: str | None = None
) -> tuple[int, list[str]]:
    feed = _scripted(lines)
    output: list[str] = []

    def read(prompt: str) -> str:
        try:
            return next(feed)
        except StopIteration:
            raise EOFError from None

    code = play_game(
        Position(fen) if fen else Position(),
        human_color=color,
        limits=SearchLimits(depth=2),
        unicode=False,
        engine=Engine(hash_mb=1),
        read=read,
        write=output.append,
    )
    return code, output


def test_play_accepts_moves_and_commands() -> None:
    code, out = _run_play(["help", "moves", "e2e5", "e2e4", "fen", "undo", "d2d4", "quit"])
    text = "\n".join(out)
    assert code == 0
    assert "Commands:" in text
    assert "Illegal move: 'e2e5'" in text
    assert text.count("Engine plays") == 2
    assert "Goodbye." in text


def test_play_as_black_engine_moves_first_and_resign() -> None:
    code, out = _run_play(["resign"], color=BLACK)
    text = "\n".join(out)
    assert code == 0
    assert text.index("Engine plays") < text.index("You resigned")
    assert "Result 1-0" in text
    assert out[2].startswith("1 R N B K Q")  # board shown from Black's side


def test_play_detects_checkmate_and_promotion_shortcut() -> None:
    # "a7a8" without a piece letter promotes to a queen, which is checkmate here.
    code, out = _run_play(["a7a8"], fen="7k/P7/6K1/8/8/8/8/8 w - - 0 1")
    assert code == 0
    assert any("You win by checkmate. Result 1-0" in line for line in out)


def test_play_handles_end_of_input() -> None:
    code, out = _run_play([], fen="7k/8/6K1/8/8/8/8/R7 b - - 0 1", color=BLACK)
    # Black (human) has no input: EOF ends the game gracefully.
    assert code == 0
    assert "Goodbye." in out[-1]


def test_play_reports_engine_mate() -> None:
    # Human (black) to move; only move Kg8, then the engine mates with Ra8.
    code, out = _run_play(["h8g8"], fen="7k/8/6K1/8/8/8/8/R7 b - - 0 1", color=BLACK)
    assert code == 0
    assert any("The engine wins by checkmate" in line for line in out)


# ------------------------------------------------------------------ entry points


def test_python_dash_m_and_console_script() -> None:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    out = subprocess.run(
        [sys.executable, "-m", "ferz", "--version"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert out.returncode == 0 and out.stdout.strip() == f"ferz {ferz.__version__}"
    script = Path(sys.executable).with_name("ferz.exe" if os.name == "nt" else "ferz")
    if script.exists():  # installed in the venv by "pip install -e"
        out = subprocess.run(
            [str(script), "perft", "--depth", "2"], capture_output=True, text=True, check=False
        )
        assert out.returncode == 0 and "Nodes: 400" in out.stdout


def test_public_api_example() -> None:
    position = Position.starting()
    position.push_uci("e2e4")
    position.push_uci("e7e5")
    result = Engine().search(position, limits=SearchLimits(depth=3))
    assert result.best_move in position.legal_moves()
    assert result.depth == 3
    assert result.principal_variation[0] == result.best_move
    assert isinstance(ferz.evaluate(position), int)
    assert ferz.perft(Position(), 2) == 400
    assert set(ferz.__all__) >= {"Position", "Engine", "SearchLimits", "SearchResult"}
