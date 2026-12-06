"""Universal Chess Interface (UCI) front end.

Threading model (see ``docs/DECISIONS.md`` D9):

* The thread calling ``UciProtocol.run`` reads commands line by line and never blocks on a
  search, so ``isready``, ``stop`` and ``quit`` are answered while the engine thinks.
* ``go`` copies the current position and starts one daemon worker thread. The worker emits
  ``info`` lines per completed iteration and exactly one ``bestmove`` line.
* Before anything that changes engine state (``go``, ``position``, ``ucinewgame``,
  ``setoption``, ``quit``) a running search is stopped and its worker joined, so its
  ``bestmove`` is always printed before any output of the next search.
* All output goes through ``_send``, which holds a lock and flushes after every line.

Non-standard debugging commands: ``d`` (show the board and FEN), ``eval`` (static evaluation)
and ``go perft N`` (perft divide).
"""

from __future__ import annotations

import sys
import threading
import traceback
from typing import Protocol, TextIO

from ferz import __version__
from ferz.core.perft import perft_divide
from ferz.core.position import IllegalMoveError, Position
from ferz.search.engine import Engine
from ferz.search.limits import SearchInfo, SearchLimits, SearchResult
from ferz.search.transposition import MAX_HASH_MB

ENGINE_NAME = f"ferz {__version__}"
ENGINE_AUTHOR = "praxis"

_GO_INT_PARAMS = {
    "depth",
    "nodes",
    "movetime",
    "wtime",
    "btime",
    "winc",
    "binc",
    "movestogo",
    "mate",
}


class Writer(Protocol):
    """Minimal output stream interface (``sys.stdout``, ``io.StringIO``, test collectors)."""

    def write(self, text: str, /) -> int: ...

    def flush(self) -> None: ...


class UciProtocol:
    def __init__(self, output: Writer | None = None, engine: Engine | None = None) -> None:
        self._out: Writer = output if output is not None else sys.stdout
        self._out_lock = threading.Lock()
        self.engine = engine if engine is not None else Engine()
        self.position = Position.starting()
        self._worker: threading.Thread | None = None
        self._stop_event: threading.Event | None = None

    # ------------------------------------------------------------------ I/O

    def _send(self, line: str) -> None:
        with self._out_lock:
            self._out.write(line + "\n")
            self._out.flush()

    def run(self, source: TextIO | None = None) -> None:
        """Process commands until ``quit`` or end of input."""
        source = source if source is not None else sys.stdin
        while True:
            line = source.readline()
            if not line:  # EOF: behave like quit
                self.handle("quit")
                return
            if not self.handle(line):
                return

    def handle(self, line: str) -> bool:
        """Handle one command line. Returns ``False`` after ``quit``."""
        tokens = line.split()
        if not tokens:
            return True
        command, args = tokens[0], tokens[1:]
        try:
            if command == "uci":
                self._cmd_uci()
            elif command == "isready":
                self._send("readyok")
            elif command == "ucinewgame":
                self._stop_search()
                self.engine.new_game()
                self.position = Position.starting()
            elif command == "position":
                self._stop_search()
                self._cmd_position(args)
            elif command == "go":
                self._cmd_go(args)
            elif command == "stop":
                self._stop_search()
            elif command == "ponderhit":
                pass  # pondering is not supported (no Ponder option is advertised)
            elif command == "setoption":
                self._stop_search()
                self._cmd_setoption(args)
            elif command == "quit":
                self._stop_search()
                return False
            elif command in ("debug", "register"):
                pass
            elif command == "d":
                self._send(self.position.to_text())
                self._send(f"Fen: {self.position.fen()}")
                self._send(f"Key: {self.position.hash:016x}")
            elif command == "eval":
                self._send(f"info string static eval {self.engine.evaluate(self.position)} cp")
            else:
                self._send(f"info string unknown command: {command}")
        except Exception as exc:  # keep the protocol alive whatever happens
            self._send(f"info string error: {exc}")
            traceback.print_exc(file=sys.stderr)
        return True

    # ------------------------------------------------------------------ commands

    def _cmd_uci(self) -> None:
        self._send(f"id name {ENGINE_NAME}")
        self._send(f"id author {ENGINE_AUTHOR}")
        self._send(f"option name Hash type spin default 16 min 1 max {MAX_HASH_MB}")
        self._send("option name Clear Hash type button")
        self._send("option name Move Overhead type spin default 30 min 0 max 5000")
        self._send("uciok")

    def _cmd_setoption(self, args: list[str]) -> None:
        # setoption name <name with spaces> [value <value>]
        if not args or args[0] != "name":
            self._send("info string malformed setoption")
            return
        if "value" in args:
            idx = args.index("value")
            name = " ".join(args[1:idx]).lower()
            value = " ".join(args[idx + 1 :])
        else:
            name = " ".join(args[1:]).lower()
            value = ""
        if name == "hash":
            self.engine.set_hash_size(int(value))
        elif name == "clear hash":
            self.engine.clear_hash()
        elif name == "move overhead":
            overhead = int(value)
            if not 0 <= overhead <= 5000:
                raise ValueError("Move Overhead must be between 0 and 5000")
            self.engine.move_overhead_ms = overhead
        else:
            self._send(f"info string unknown option: {name}")

    def _cmd_position(self, args: list[str]) -> None:
        if not args:
            self._send("info string malformed position command")
            return
        if "moves" in args:
            idx = args.index("moves")
            spec, moves = args[:idx], args[idx + 1 :]
        else:
            spec, moves = args, []
        if spec[0] == "startpos":
            position = Position.starting()
        elif spec[0] == "fen":
            position = Position.from_fen(" ".join(spec[1:]))
        else:
            self._send(f"info string malformed position command: {' '.join(args)}")
            return
        for text in moves:
            try:
                position.push_uci(text)
            except IllegalMoveError:
                self._send(f"info string illegal move {text}; ignoring the rest of the moves")
                break
        self.position = position

    def _parse_go(self, args: list[str]) -> SearchLimits:
        values: dict[str, int] = {}
        infinite = False
        i = 0
        while i < len(args):
            token = args[i]
            if token in _GO_INT_PARAMS and i + 1 < len(args):
                values[token] = int(args[i + 1])
                i += 2
                continue
            if token == "infinite":
                infinite = True
            elif token == "ponder":
                infinite = True  # without Ponder support, treat as think-until-stop
            elif token == "searchmoves":
                self._send("info string searchmoves is not supported; searching all moves")
                while i + 1 < len(args) and args[i + 1] not in _GO_INT_PARAMS | {"infinite"}:
                    i += 1
            i += 1
        for key in ("depth", "nodes", "movetime", "movestogo", "mate"):
            if key in values and values[key] < 1:
                del values[key]
        for key in ("winc", "binc"):
            values[key] = max(values.get(key, 0), 0)
        return SearchLimits(infinite=infinite, **values)

    def _cmd_go(self, args: list[str]) -> None:
        self._stop_search()
        if args and args[0] == "perft":
            depth = int(args[1]) if len(args) > 1 else 1
            divide = perft_divide(self.position.copy(), max(depth, 1))
            for move, count in divide.items():
                self._send(f"{move}: {count}")
            self._send("")
            self._send(f"Nodes searched: {sum(divide.values())}")
            return
        limits = self._parse_go(args)
        position = self.position.copy()
        stop = threading.Event()
        self._stop_event = stop
        worker = threading.Thread(
            target=self._search_worker, args=(position, limits, stop), daemon=True
        )
        self._worker = worker
        worker.start()

    def _search_worker(
        self, position: Position, limits: SearchLimits, stop: threading.Event
    ) -> None:
        result: SearchResult | None = None
        try:
            result = self.engine.search(position, limits, on_info=self._send_info, stop_event=stop)
        except Exception as exc:  # never leave the GUI without a bestmove
            self._send(f"info string search error: {exc}")
            traceback.print_exc(file=sys.stderr)
        if limits.infinite:
            stop.wait()  # UCI: in infinite mode, bestmove only after "stop"
        if result is None:
            moves = position.legal_moves()
            best = moves[0] if moves else None
        else:
            best = result.best_move
            if result.depth == 0 and best is None:
                score = "mate 0" if position.in_check() else "cp 0"
                self._send(f"info depth 0 score {score}")
        self._send(f"bestmove {best or '0000'}")

    def _send_info(self, info: SearchInfo) -> None:
        score = f"mate {info.mate}" if info.mate is not None else f"cp {info.score}"
        self._send(
            f"info depth {info.depth} seldepth {info.seldepth} multipv 1 score {score} "
            f"nodes {info.nodes} nps {info.nps} hashfull {info.hashfull} "
            f"time {int(info.time * 1000)} pv {' '.join(info.pv)}"
        )

    def _stop_search(self) -> None:
        """Stop the running search (if any) and wait until it has printed its bestmove."""
        worker = self._worker
        if worker is None:
            return
        if self._stop_event is not None:
            self._stop_event.set()
        worker.join()
        self._worker = None
        self._stop_event = None

    @property
    def searching(self) -> bool:
        return self._worker is not None and self._worker.is_alive()


def main() -> None:
    """Run the UCI loop on stdin/stdout."""
    UciProtocol().run()
