"""Interactive terminal game against the engine (``ferz play``)."""

from __future__ import annotations

from collections.abc import Callable

from ferz.core.constants import COLOR_NAMES, WHITE
from ferz.core.position import IllegalMoveError, Position
from ferz.search.engine import Engine
from ferz.search.limits import SearchLimits

HELP_TEXT = """Commands:
  <move>   a move in UCI notation, e.g. e2e4, g1f3, e7e8q (e7e8 promotes to a queen)
  moves    list legal moves
  undo     take back your last move (and the engine's reply)
  fen      print the current FEN
  help     show this help
  resign   resign the game
  quit     leave without finishing"""


def _parse_user_move(position: Position, text: str) -> int:
    text = text.strip().lower()
    try:
        return position.parse_uci(text)
    except IllegalMoveError:
        if len(text) == 4:  # allow omitting the promotion piece: promote to a queen
            return position.parse_uci(text + "q")
        raise


def play_game(
    position: Position,
    *,
    human_color: int,
    limits: SearchLimits,
    unicode: bool = True,
    show_stats: bool = True,
    engine: Engine | None = None,
    read: Callable[[str], str] = input,
    write: Callable[[str], None] = print,
) -> int:
    """Run a game in the terminal. Returns a process exit code (0 = finished normally)."""
    engine = engine if engine is not None else Engine(hash_mb=32)
    flip = human_color != WHITE
    write(f"You play {COLOR_NAMES[human_color]}. Type 'help' for commands.")
    while True:
        write("")
        write(position.to_text(unicode=unicode, flip=flip))
        outcome = position.outcome(claim_draw=True)
        if outcome is not None:
            if outcome.winner is None:
                write(f"Draw ({outcome.termination.value}). Result {outcome.result()}")
            else:
                winner = "You win" if outcome.winner == human_color else "The engine wins"
                write(f"{winner} by {outcome.termination.value}. Result {outcome.result()}")
            return 0
        if position.in_check():
            write("Check!")

        if position.side == human_color:
            try:
                text = read("Your move: ").strip()
            except (EOFError, KeyboardInterrupt):
                write("")
                write("Goodbye.")
                return 0
            command = text.lower()
            if not command:
                continue
            if command in ("quit", "exit"):
                write("Goodbye.")
                return 0
            if command == "resign":
                write(f"You resigned. Result {'0-1' if human_color == WHITE else '1-0'}")
                return 0
            if command == "help":
                write(HELP_TEXT)
                continue
            if command == "moves":
                write(" ".join(sorted(position.legal_moves())))
                continue
            if command == "fen":
                write(position.fen())
                continue
            if command == "undo":
                if len(position.move_stack) >= 2:
                    position.pop()
                    position.pop()
                else:
                    write("Nothing to undo.")
                continue
            try:
                move = _parse_user_move(position, command)
            except IllegalMoveError:
                write(f"Illegal move: {text!r}. Type 'moves' to list legal moves.")
                continue
            position.make(move)
            continue

        write("Engine is thinking...")
        result = engine.search(position, limits)
        if result.best_move is None:  # pragma: no cover - outcome() handles terminal positions
            return 0
        position.push_uci(result.best_move)
        write(f"Engine plays {result.best_move}")
        if show_stats:
            if result.mate is not None:
                score = f"mate {result.mate}"
            else:
                # Report from White's point of view, which is easier to read in a game.
                white_score = result.score if position.side != WHITE else -result.score
                score = f"{white_score / 100:+.2f} (White's view)"
            write(
                f"  depth {result.depth}, score {score}, nodes {result.nodes:,}, "
                f"{result.time:.2f}s, pv {' '.join(result.principal_variation)}"
            )
