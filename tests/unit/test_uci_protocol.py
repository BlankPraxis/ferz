"""In-process tests of the UCI command handler (parsing, options, worker lifecycle)."""

from __future__ import annotations

import io
import threading
import time

import pytest

from ferz.protocols.uci import UciProtocol
from ferz.search.engine import Engine


class Collector(io.TextIOBase):
    """Thread-safe line collector used as the protocol's output stream."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self._buffer = ""
        self._cond = threading.Condition()

    def write(self, text: str) -> int:
        with self._cond:
            self._buffer += text
            while "\n" in self._buffer:
                line, self._buffer = self._buffer.split("\n", 1)
                self.lines.append(line)
            self._cond.notify_all()
        return len(text)

    def wait_for(self, prefix: str, timeout: float = 10.0) -> str:
        deadline = time.monotonic() + timeout
        with self._cond:
            while True:
                for line in self.lines:
                    if line.startswith(prefix):
                        return line
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(prefix)
                self._cond.wait(remaining)


@pytest.fixture
def proto() -> tuple[UciProtocol, Collector]:
    out = Collector()
    return UciProtocol(output=out, engine=Engine(hash_mb=1)), out


def test_parse_go_combinations(proto: tuple[UciProtocol, Collector]) -> None:
    uci, out = proto
    limits = uci._parse_go(
        "wtime 1000 btime 2000 winc 10 binc 20 movestogo 5 depth 7 nodes 99 movetime 50".split()
    )
    assert (limits.wtime, limits.btime, limits.winc, limits.binc) == (1000, 2000, 10, 20)
    assert (limits.movestogo, limits.depth, limits.nodes, limits.movetime) == (5, 7, 99, 50)
    assert uci._parse_go(["infinite"]).infinite
    assert uci._parse_go(["ponder", "wtime", "100"]).infinite
    assert uci._parse_go(["mate", "3"]).mate == 3
    # Invalid values are dropped instead of crashing; negative increments clamp to 0.
    limits = uci._parse_go("depth 0 winc -5 movestogo 0".split())
    assert limits.depth is None and limits.winc == 0 and limits.movestogo is None
    limits = uci._parse_go("searchmoves e2e4 d2d4 depth 2".split())
    assert limits.depth == 2
    assert any("searchmoves is not supported" in line for line in out.lines)


def test_setoption_variants(proto: tuple[UciProtocol, Collector]) -> None:
    uci, out = proto
    uci.handle("setoption name Hash value 2")
    assert uci.engine.hash_mb == 2
    uci.handle("setoption name Move Overhead value 75")
    assert uci.engine.move_overhead_ms == 75
    uci.handle("setoption name Move Overhead value 99999")
    uci.handle("setoption name Hash value 0")
    uci.handle("setoption name Clear Hash")
    uci.handle("setoption bogus")
    errors = [line for line in out.lines if line.startswith("info string")]
    assert len(errors) == 3  # overhead out of range, hash out of range, malformed


def test_position_commands(proto: tuple[UciProtocol, Collector]) -> None:
    uci, out = proto
    uci.handle("position startpos moves e2e4 c7c5")
    assert uci.position.fen().startswith("rnbqkbnr/pp1ppppp/8/2p5/4P3/8")
    uci.handle("position fen 8/8/8/8/8/8/8/K6k w - - 0 1 moves a1a2")
    assert uci.position.fen() == "8/8/8/8/8/8/K7/7k b - - 1 1"
    uci.handle("position")
    uci.handle("position nonsense")
    assert sum("malformed position" in line for line in out.lines) == 2
    uci.handle("ucinewgame")
    assert uci.position.fen().startswith("rnbqkbnr/pppppppp")


def test_debug_commands(proto: tuple[UciProtocol, Collector]) -> None:
    uci, out = proto
    uci.handle("d")
    uci.handle("eval")
    uci.handle("debug on")
    uci.handle("register later")
    uci.handle("ponderhit")
    uci.handle("   ")
    assert any(line.startswith("Fen: rnbqkbnr") for line in out.lines)
    assert any(line.startswith("Key: ") for line in out.lines)
    assert any("static eval" in line for line in out.lines)


def test_go_and_stop_lifecycle(proto: tuple[UciProtocol, Collector]) -> None:
    uci, out = proto
    uci.handle("go infinite")
    out.wait_for("info depth 1")
    assert uci.searching
    uci.handle("stop")
    assert uci._worker is None
    assert out.wait_for("bestmove ").split()[1] in uci.position.legal_moves()
    assert uci.handle("quit") is False


def test_run_loop_until_eof(proto: tuple[UciProtocol, Collector]) -> None:
    uci, out = proto
    uci.run(io.StringIO("uci\nisready\ngo depth 2\n"))  # EOF acts like quit after the search
    assert "uciok" in out.lines and "readyok" in out.lines
    assert any(line.startswith("bestmove") for line in out.lines)


def test_search_errors_still_produce_bestmove(proto: tuple[UciProtocol, Collector]) -> None:
    uci, out = proto

    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("boom")

    uci.engine.search = broken  # type: ignore[method-assign, assignment]
    uci.handle("go depth 3")
    line = out.wait_for("bestmove ")
    assert line.split()[1] in uci.position.legal_moves()
    assert any("search error: boom" in entry for entry in out.lines)
