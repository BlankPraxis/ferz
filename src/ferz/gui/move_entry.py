"""Typed move entry, so a game can be played from the keyboard (pure Python; no Qt).

The text is matched against the position's legal moves, never parsed into a move by rules of
its own: a move is accepted if it equals the UCI form of a legal move (``g1f3``, ``e7e8q``) or
its SAN as ferz writes it (``Nf3``, ``exd5``, ``O-O``, ``e8=Q``). Check and annotation marks
and the zero spelling of castling (``0-0``) are tolerated.
"""

from __future__ import annotations

from ferz.core.position import Position

_DECORATION = "+#!?"


def _normal_san(text: str) -> str:
    return text.rstrip(_DECORATION).replace("0", "O").replace("=", "")


def resolve_move(position: Position, text: str) -> tuple[str | None, str]:
    """``(uci, "")`` for the legal move ``text`` names, else ``(None, reason)``."""
    entry = text.strip()
    if not entry:
        return None, "Type a move such as e4, Nf3, O-O or g1f3."
    legal = position.legal_moves()
    if entry.lower() in legal:
        return entry.lower(), ""
    wanted = _normal_san(entry)
    matches = [uci for uci in legal if _normal_san(position.san(uci)) == wanted]
    if len(matches) == 1:
        return matches[0], ""
    if not legal:
        return None, "There are no legal moves in this position."
    return None, f"“{entry}” is not a legal move here."
