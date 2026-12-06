"""Command-line interface (``ferz`` executable and ``python -m ferz``).

Without a subcommand the program speaks UCI on stdin/stdout, so it can be registered directly
in chess GUIs.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Sequence

from ferz import __version__
from ferz.core.constants import BLACK, WHITE
from ferz.core.fen import FenError
from ferz.core.perft import perft, perft_divide
from ferz.core.position import IllegalMoveError, InvalidPositionError, Position
from ferz.play import play_game
from ferz.protocols.uci import UciProtocol
from ferz.search.engine import Engine
from ferz.search.limits import SearchInfo, SearchLimits


def _supports_unicode(stream: object) -> bool:
    encoding = getattr(stream, "encoding", None) or ""
    try:
        "♔♚·".encode(encoding or "ascii")
    except (UnicodeEncodeError, LookupError):
        return False
    return True


def _load_position(fen: str | None, moves: Sequence[str]) -> Position:
    position = Position.from_fen(fen) if fen else Position.starting()
    for move in moves:
        position.push_uci(move)
    return position


def _limits_from_args(args: argparse.Namespace) -> SearchLimits:
    if args.depth is None and args.movetime is None and args.nodes is None:
        return SearchLimits(depth=args.default_depth)
    return SearchLimits(depth=args.depth, movetime=args.movetime, nodes=args.nodes)


def _format_score(score: int, mate: int | None) -> str:
    if mate is not None:
        return f"mate {mate}"
    return f"{score / 100:+.2f}"


# ---------------------------------------------------------------------------------- commands


def cmd_uci(_args: argparse.Namespace) -> int:
    UciProtocol().run()
    return 0


def cmd_perft(args: argparse.Namespace) -> int:
    position = _load_position(args.fen, args.moves)
    start = time.perf_counter()
    if args.divide:
        divide = perft_divide(position, args.depth)
        for move, count in divide.items():
            print(f"{move}: {count}")
        total = sum(divide.values())
        print()
    else:
        total = perft(position, args.depth)
    elapsed = time.perf_counter() - start
    rate = total / elapsed if elapsed > 0 else 0.0
    print(f"Nodes: {total}")
    print(f"Time: {elapsed:.3f} s ({rate:,.0f} nodes/s)")
    return 0


def cmd_analyze(args: argparse.Namespace) -> int:
    position = _load_position(args.fen, args.moves)
    print(position.to_text(unicode=_supports_unicode(sys.stdout)))
    print(f"FEN: {position.fen()}")
    engine = Engine(hash_mb=args.hash)

    def show(info: SearchInfo) -> None:
        print(
            f"depth {info.depth:>2}  score {_format_score(info.score, info.mate):>8}  "
            f"nodes {info.nodes:>9,}  nps {info.nps:>7,}  time {info.time:6.2f}s  "
            f"pv {' '.join(info.pv)}"
        )

    result = engine.search(position, _limits_from_args(args), on_info=show)
    if result.best_move is None:
        outcome = position.outcome()
        print(f"No legal moves: {outcome.termination.value if outcome else 'game over'}")
        return 0
    print(f"bestmove {result.best_move}  score {_format_score(result.score, result.mate)}")
    return 0


def cmd_benchmark(args: argparse.Namespace) -> int:
    """Fixed-depth search over a few positions; prints a node count and nodes per second."""
    positions = [
        Position.starting(),
        Position("r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"),
        Position("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"),
        Position("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1"),
    ]
    total_nodes = 0
    total_time = 0.0
    for position in positions:
        engine = Engine(hash_mb=16)
        result = engine.search(position, SearchLimits(depth=args.depth))
        total_nodes += result.nodes
        total_time += result.time
        print(
            f"{position.fen():<75} depth {result.depth} nodes {result.nodes:>8,} "
            f"best {result.best_move}"
        )
    print(
        f"Total: {total_nodes:,} nodes in {total_time:.2f} s = {total_nodes / total_time:,.0f} nps"
    )
    return 0


def cmd_play(args: argparse.Namespace) -> int:
    try:
        position = _load_position(args.fen, [])
    except (FenError, InvalidPositionError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    human = WHITE if args.color == "white" else BLACK
    if args.color == "random":
        human = int(time.time_ns() % 2)
    unicode = _supports_unicode(sys.stdout) and not args.ascii
    return play_game(
        position,
        human_color=human,
        limits=_limits_from_args(args),
        unicode=unicode,
        show_stats=not args.quiet,
    )


GUI_INSTALL_HINT = """\
The graphical interface needs the optional Qt dependency (PySide6). Install it with:
    python -m pip install "ferz[gui]"
or, from a source checkout of ferz:
    python -m pip install ".[gui]"
"""


def cmd_gui(args: argparse.Namespace) -> int:
    """Launch the desktop application. Qt is imported only here (it is an optional extra)."""
    if args.fen:
        Position.from_fen(args.fen)  # invalid FEN: reported by main() before Qt starts
    try:
        from ferz.gui.app import LaunchOptions, load_qt, run_gui

        load_qt()
    except ImportError as exc:
        missing = exc.name or ""
        if not missing.startswith(("PySide6", "shiboken6")):
            raise
        print(f"error: cannot start the graphical interface: {exc}", file=sys.stderr)
        print(GUI_INSTALL_HINT, file=sys.stderr, end="")
        return 3
    color = {"white": WHITE, "black": BLACK, "random": None}.get(args.color or "")
    limits = None
    if args.depth is not None or args.movetime is not None or args.nodes is not None:
        limits = SearchLimits(depth=args.depth, movetime=args.movetime, nodes=args.nodes)
    options = LaunchOptions(
        fen=args.fen,
        player_color=color,
        random_color=args.color == "random",
        limits=limits,
    )
    return run_gui(options)


# ---------------------------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ferz",
        description="ferz: a pure-Python chess engine. Without a command, speaks UCI.",
    )
    parser.add_argument("--version", action="version", version=f"ferz {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="command")

    p_uci = sub.add_parser("uci", help="run the UCI protocol on stdin/stdout (default)")
    p_uci.set_defaults(func=cmd_uci)

    def add_position_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("--fen", help="start from this FEN instead of the initial position")
        p.add_argument("--moves", nargs="*", default=[], help="UCI moves to play first")

    def add_limit_args(p: argparse.ArgumentParser, default_depth: int) -> None:
        p.add_argument("--depth", type=int, help=f"search depth (default {default_depth})")
        p.add_argument("--movetime", type=int, help="milliseconds per move")
        p.add_argument("--nodes", type=int, help="node limit per move")
        p.set_defaults(default_depth=default_depth)

    p_play = sub.add_parser("play", help="play a game against the engine in the terminal")
    p_play.add_argument(
        "--color", choices=["white", "black", "random"], default="white", help="your colour"
    )
    p_play.add_argument("--fen", help="start from this FEN")
    p_play.add_argument("--ascii", action="store_true", help="ASCII pieces instead of Unicode")
    p_play.add_argument("--quiet", action="store_true", help="hide engine statistics")
    add_limit_args(p_play, default_depth=5)
    p_play.set_defaults(func=cmd_play)

    p_gui = sub.add_parser(
        "gui",
        help="open the desktop application (needs the optional 'gui' extra)",
        description="Open the desktop application. Options given here override the saved "
        "settings for the first game only; use the in-app settings for everything else.",
    )
    p_gui.add_argument(
        "--color", choices=["white", "black", "random"], help="your colour in the first game"
    )
    p_gui.add_argument("--fen", help="start the first game from this FEN")
    p_gui.add_argument("--depth", type=int, help="engine search depth")
    p_gui.add_argument("--movetime", type=int, help="engine milliseconds per move")
    p_gui.add_argument("--nodes", type=int, help="engine node limit per move")
    p_gui.set_defaults(func=cmd_gui)

    p_an = sub.add_parser("analyze", help="search a position and print the analysis")
    add_position_args(p_an)
    add_limit_args(p_an, default_depth=6)
    p_an.add_argument("--hash", type=int, default=64, help="hash table size in MB")
    p_an.set_defaults(func=cmd_analyze)

    p_perft = sub.add_parser("perft", help="count leaf nodes of the move tree")
    add_position_args(p_perft)
    p_perft.add_argument("--depth", type=int, required=True)
    p_perft.add_argument("--divide", action="store_true", help="show counts per root move")
    p_perft.set_defaults(func=cmd_perft)

    p_bench = sub.add_parser("benchmark", help="fixed-depth search speed benchmark")
    p_bench.add_argument("--depth", type=int, default=5)
    p_bench.set_defaults(func=cmd_benchmark)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        return cmd_uci(args)
    for name in ("depth", "movetime", "nodes"):
        value = getattr(args, name, None)
        if value is not None and value < 1:
            parser.error(f"--{name} must be positive")
    try:
        return int(args.func(args))
    except (FenError, InvalidPositionError, IllegalMoveError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
