"""UCI protocol tests against a real subprocess (``python -m ferz``)."""

from __future__ import annotations

import contextlib
import queue
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator

import chess
import chess.engine
import pytest

from ferz.core.position import Position

ENGINE_CMD = [sys.executable, "-m", "ferz"]
UCI_PREFIXES = ("id ", "option ", "uciok", "readyok", "info ", "bestmove ")


class UciClient:
    def __init__(self) -> None:
        self.proc = subprocess.Popen(
            ENGINE_CMD,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        self.lines: queue.Queue[str] = queue.Queue()
        self.transcript: list[str] = []
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.lines.put(line.rstrip("\n"))

    def send(self, command: str) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(command + "\n")
        self.proc.stdin.flush()

    def read_until(self, predicate: Callable[[str], bool], timeout: float = 10.0) -> list[str]:
        deadline = time.monotonic() + timeout
        out: list[str] = []
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"no matching line; got {out}")
            line = self.lines.get(timeout=remaining)
            self.transcript.append(line)
            out.append(line)
            if predicate(line):
                return out

    def drain(self, wait: float) -> list[str]:
        """Collect whatever arrives within ``wait`` seconds."""
        out: list[str] = []
        deadline = time.monotonic() + wait
        while (remaining := deadline - time.monotonic()) > 0:
            try:
                line = self.lines.get(timeout=remaining)
            except queue.Empty:
                break
            self.transcript.append(line)
            out.append(line)
        return out

    def bestmove(self, timeout: float = 10.0) -> tuple[str, list[str]]:
        lines = self.read_until(lambda line: line.startswith("bestmove"), timeout)
        return lines[-1].split()[1], lines

    def close(self) -> int:
        if self.proc.poll() is None:
            with contextlib.suppress(BrokenPipeError, OSError):
                self.send("quit")
        return self.proc.wait(timeout=10)


@pytest.fixture
def uci() -> Iterator[UciClient]:
    client = UciClient()
    client.send("uci")
    client.read_until(lambda line: line == "uciok")
    yield client
    client.close()
    for line in client.transcript:
        assert line.startswith(UCI_PREFIXES), f"non-UCI output: {line!r}"


def test_handshake() -> None:
    client = UciClient()
    client.send("uci")
    lines = client.read_until(lambda line: line == "uciok")
    assert lines[0].startswith("id name ferz")
    assert any(line.startswith("id author ") for line in lines)
    assert "option name Hash type spin default 16 min 1 max 4096" in lines
    assert "option name Clear Hash type button" in lines
    client.send("isready")
    assert client.read_until(lambda line: line == "readyok")
    assert client.close() == 0


def test_position_startpos_moves_and_go_depth(uci: UciClient) -> None:
    uci.send("position startpos moves e2e4 e7e5 g1f3")
    uci.send("go depth 3")
    move, lines = uci.bestmove()
    infos = [line for line in lines if line.startswith("info depth")]
    assert [int(line.split()[2]) for line in infos] == [1, 2, 3]
    for line in infos:
        assert " score cp " in line and " pv " in line and " nodes " in line
    position = Position()
    for m in ("e2e4", "e7e5", "g1f3"):
        position.push_uci(m)
    assert move in position.legal_moves()
    # Every PV must be legal from the position.
    for line in infos:
        pv = line.split(" pv ")[1].split()
        check = position.copy()
        for m in pv:
            check.push_uci(m)


def test_position_fen_and_mate_score(uci: UciClient) -> None:
    uci.send("position fen 6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1")
    uci.send("go depth 3")
    move, lines = uci.bestmove()
    assert move == "d1d8"
    assert any(" score mate 1 " in line for line in lines)


def test_go_movetime_nodes_and_clock(uci: UciClient) -> None:
    uci.send("position startpos")
    start = time.monotonic()
    uci.send("go movetime 300")
    move, _ = uci.bestmove()
    assert time.monotonic() - start < 1.5
    assert move in Position().legal_moves()
    uci.send("go nodes 500")
    assert uci.bestmove()[0] in Position().legal_moves()
    start = time.monotonic()
    uci.send("go wtime 3000 btime 3000 winc 100 binc 100 movestogo 20")
    assert uci.bestmove()[0] in Position().legal_moves()
    assert time.monotonic() - start < 2.5


def test_go_infinite_waits_for_stop_and_stays_responsive(uci: UciClient) -> None:
    uci.send("position startpos")
    uci.send("go infinite")
    early = uci.drain(0.5)
    assert not any(line.startswith("bestmove") for line in early)
    uci.send("isready")
    uci.read_until(lambda line: line == "readyok", timeout=2.0)
    # Even after a shallow search would have finished, no bestmove without "stop".
    later = uci.drain(0.3)
    assert not any(line.startswith("bestmove") for line in later)
    start = time.monotonic()
    uci.send("stop")
    move, _ = uci.bestmove(timeout=3.0)
    assert time.monotonic() - start < 1.0
    assert move in Position().legal_moves()


def test_infinite_search_of_trivial_position_still_waits_for_stop(uci: UciClient) -> None:
    # Mate in 1 completes the search quickly; bestmove must still wait for "stop".
    uci.send("position fen 6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1")
    uci.send("go infinite")
    lines = uci.drain(0.5)
    assert not any(line.startswith("bestmove") for line in lines)
    uci.send("stop")
    assert uci.bestmove()[0] == "d1d8"


def test_new_go_stops_previous_search_and_each_go_gets_one_bestmove(uci: UciClient) -> None:
    uci.send("position startpos")
    uci.send("go infinite")
    uci.send("go depth 2")  # protocol misuse: the infinite search is stopped first
    uci.send("isready")
    lines = uci.read_until(lambda line: line == "readyok")
    lines += uci.drain(1.0)
    bestmoves = [line for line in lines if line.startswith("bestmove")]
    assert len(bestmoves) == 2  # one per accepted "go", in order
    # The second search's info lines all come after the first search's bestmove.
    first = lines.index(bestmoves[0])
    assert any(line.startswith("info depth 2") for line in lines[first:])
    uci.send("stop")  # nothing is running: no extra bestmove
    assert not any(line.startswith("bestmove") for line in uci.drain(0.5))


def test_terminal_positions_give_null_bestmove(uci: UciClient) -> None:
    uci.send("position fen 7k/6Q1/6K1/8/8/8/8/8 b - - 0 1")
    uci.send("go depth 3")
    move, lines = uci.bestmove()
    assert move == "0000"
    assert any("score mate 0" in line for line in lines)
    uci.send("position fen 7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    uci.send("go movetime 100")
    assert uci.bestmove()[0] == "0000"


def test_setoption_and_ucinewgame(uci: UciClient) -> None:
    uci.send("setoption name Hash value 32")
    uci.send("setoption name Clear Hash")
    uci.send("setoption name Move Overhead value 50")
    uci.send("setoption name Nonexistent value 1")
    uci.send("ucinewgame")
    uci.send("isready")
    lines = uci.read_until(lambda line: line == "readyok")
    assert any("unknown option" in line for line in lines)
    uci.send("go depth 2")
    assert uci.bestmove()[0] in Position().legal_moves()


def test_errors_are_reported_without_crashing(uci: UciClient) -> None:
    uci.send("position fen not/a/valid/fen w - - 0 1")
    uci.send("position startpos moves e2e4 e2e4")
    uci.send("frobnicate")
    uci.send("isready")
    lines = uci.read_until(lambda line: line == "readyok")
    assert any(line.startswith("info string error") for line in lines)
    assert any("illegal move e2e4" in line for line in lines)
    assert any("unknown command" in line for line in lines)
    # The legal prefix of the move list was applied: black to move after 1. e4.
    uci.send("go depth 1")
    move, _ = uci.bestmove()
    after_e4 = Position()
    after_e4.push_uci("e2e4")
    assert move in after_e4.legal_moves()


def test_quit_during_search_exits_promptly() -> None:
    client = UciClient()
    client.send("uci")
    client.read_until(lambda line: line == "uciok")
    client.send("go infinite")
    time.sleep(0.3)
    start = time.monotonic()
    client.send("quit")
    assert client.proc.wait(timeout=5) == 0
    assert time.monotonic() - start < 3.0


def test_go_perft_extension(uci: UciClient) -> None:
    uci.send("position startpos")
    uci.send("go perft 2")
    lines = uci.read_until(lambda line: line.startswith("Nodes searched"))
    assert lines[-1] == "Nodes searched: 400"
    # perft output is not UCI; remove it from the transcript check.
    uci.transcript = [line for line in uci.transcript if line not in lines]


def test_python_chess_engine_client() -> None:
    """The engine works with python-chess's UCI client (a real-world GUI-style consumer)."""
    with chess.engine.SimpleEngine.popen_uci(ENGINE_CMD) as engine:
        assert engine.id["name"].startswith("ferz")
        board = chess.Board()
        for _ in range(6):
            result = engine.play(board, chess.engine.Limit(time=0.1))
            assert result.move is not None and result.move in board.legal_moves
            board.push(result.move)
        info = engine.analyse(board, chess.engine.Limit(depth=3))
        assert info["depth"] == 3
        assert "score" in info and "pv" in info
        mate_board = chess.Board("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1")
        info = engine.analyse(mate_board, chess.engine.Limit(depth=3))
        assert info["score"].white() == chess.engine.Mate(1)
        engine.configure({"Hash": 8})
