"""How analysis results are presented (pure Python, no Qt): bar mapping and review texts.

Every number shown here comes from a :class:`~ferz.analysis.MoveAnalysis` or a stored search
evaluation; nothing is estimated for display.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Final

from ferz.analysis import Score
from ferz.core.constants import WHITE
from ferz.gui.session import AnalysisState, MoveRecord

BAR_SCALE_CP: Final = 400.0
BAR_MIN_SHARE: Final = 0.05  # a non-mate score never fills the bar completely


def white_share(score: Score) -> float:
    """Fraction of the evaluation bar given to White for a White-relative ``score``.

    ``0.5 + 0.5 * tanh(cp / 400)``, kept within [0.05, 0.95]; a forced mate fills the bar.
    So +1.00 gives 0.62, +3.00 gives 0.82 and ±6.00 or more reaches the limit. This is a
    display mapping of the evaluation, not a calibrated winning probability.
    """
    if score.mate is not None:
        return 1.0 if score.mate > 0 else 0.0
    share = 0.5 + 0.5 * math.tanh(score.cp / BAR_SCALE_CP)
    return min(1.0 - BAR_MIN_SHARE, max(BAR_MIN_SHARE, share))


def move_label(record: MoveRecord) -> str:
    """``"12. Nf3"`` for White's move, ``"12… Nc6"`` for Black's."""
    dots = "." if record.color == WHITE else "…"
    return f"{record.move_number}{dots} {record.san}"


@dataclass(frozen=True, slots=True)
class ReviewText:
    """Content of the move review panel (and, condensed, of a move's tooltip)."""

    title: str
    quality: str | None = None  # classification key when analysed
    headline: str = ""
    reason: str = ""
    rows: tuple[tuple[str, str], ...] = field(default_factory=tuple)
    note: str = ""


_STATE_TEXT: Final = {
    AnalysisState.PENDING: "Waiting for analysis…",
    AnalysisState.ANALYZING: "Analysing…",
    AnalysisState.UNAVAILABLE: "Analysis unavailable for this move.",
    AnalysisState.CANCELLED: "Not analysed (analysis was switched off).",
}


def review_text(record: MoveRecord) -> ReviewText:
    title = move_label(record)
    a = record.analysis
    if a is None or record.analysis_state is not AnalysisState.COMPLETE:
        state = record.analysis_state
        headline = _STATE_TEXT.get(state, "Not analysed.") if state else "Not analysed."
        return ReviewText(title, headline=headline)
    best = a.best_for_white().format()
    played = a.played_for_white().format()
    rows = [("Played", f"{a.move_san}   {played}")]
    if not a.is_engine_choice:
        rows.append(("Best", f"{a.best_san}   {best}"))
    if a.cpl is not None and not a.is_engine_choice:
        rows.append(("Loss", f"{a.cpl} cp"))
    rows.append(("Depth", str(a.depth)))
    note = "Low confidence: the searches disagreed." if a.low_confidence else ""
    return ReviewText(
        title,
        quality=a.classification.value,
        headline=a.classification.label,
        reason=a.reason[:1].upper() + a.reason[1:],
        rows=tuple(rows),
        note=note,
    )


def move_tooltip(record: MoveRecord) -> str:
    text = review_text(record)
    lines = [
        f"{text.title} — {text.headline}" if text.quality else f"{text.title}: {text.headline}"
    ]
    if text.reason:
        lines.append(text.reason)
    lines.extend(f"{label}: {value}" for label, value in text.rows)
    if text.note:
        lines.append(text.note)
    if text.quality:
        lines.append("Evaluations are from White's point of view.")
    return "\n".join(lines)
