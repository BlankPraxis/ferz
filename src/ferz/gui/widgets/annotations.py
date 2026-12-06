"""Text and symbols for move-quality classifications (paired with colours from ``theme``).

Every classification has a symbol and a word, so the meaning never depends on colour alone.
"""

from __future__ import annotations

from typing import Final

QUALITY_SYMBOLS: Final = {
    "best": "★",
    "excellent": "✓",
    "good": "✓",
    "inaccuracy": "?!",
    "mistake": "?",
    "blunder": "??",
}

QUALITY_LABELS: Final = {
    "best": "Best move",
    "excellent": "Excellent",
    "good": "Good",
    "inaccuracy": "Inaccuracy",
    "mistake": "Mistake",
    "blunder": "Blunder",
}
