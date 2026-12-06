"""ferz — a pure-Python UCI chess engine.

Quick start::

    from ferz import Engine, Position, SearchLimits

    position = Position.starting()
    position.push_uci("e2e4")
    result = Engine().search(position, SearchLimits(depth=5))
    print(result.best_move, result.score, result.principal_variation)
"""

from ferz.core.constants import BLACK, STARTING_FEN, WHITE
from ferz.core.fen import FenError
from ferz.core.perft import perft, perft_divide
from ferz.core.position import (
    IllegalMoveError,
    InvalidPositionError,
    Outcome,
    Position,
    Termination,
)
from ferz.evaluation.evaluator import evaluate
from ferz.search.engine import Engine
from ferz.search.limits import SearchInfo, SearchLimits, SearchResult
from ferz.search.search import SearchConfig

__version__ = "0.2.0"

__all__ = [
    "BLACK",
    "STARTING_FEN",
    "WHITE",
    "Engine",
    "FenError",
    "IllegalMoveError",
    "InvalidPositionError",
    "Outcome",
    "Position",
    "SearchConfig",
    "SearchInfo",
    "SearchLimits",
    "SearchResult",
    "Termination",
    "__version__",
    "evaluate",
    "perft",
    "perft_divide",
]
