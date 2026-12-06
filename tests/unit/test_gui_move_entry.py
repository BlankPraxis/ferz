"""Typed move entry: SAN or UCI matched against the legal moves (pure Python; no Qt)."""

from __future__ import annotations

import pytest

from ferz.core.position import Position
from ferz.gui.move_entry import resolve_move


@pytest.mark.parametrize(
    ("fen", "text", "uci"),
    [
        (None, "e4", "e2e4"),
        (None, " Nf3 ", "g1f3"),
        (None, "g1f3", "g1f3"),
        (None, "G1F3", "g1f3"),
        ("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1", "O-O", "e1g1"),
        ("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1", "0-0-0", "e1c1"),
        ("4k3/P7/8/8/8/8/8/4K3 w - - 0 1", "a8=Q", "a7a8q"),
        ("4k3/P7/8/8/8/8/8/4K3 w - - 0 1", "a8N+", "a7a8n"),
        ("4k3/P7/8/8/8/8/8/4K3 w - - 0 1", "a7a8r", "a7a8r"),
        ("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1", "exd5!?", "e4d5"),
        ("4k3/8/8/8/8/8/8/1N2KN2 w - - 0 1", "Nfd2", "f1d2"),
    ],
)
def test_accepted_spellings(fen: str | None, text: str, uci: str) -> None:
    position = Position(fen) if fen else Position()
    assert resolve_move(position, text) == (uci, "")


@pytest.mark.parametrize("text", ["e5", "Nd2", "e2e5", "hello", "bxc3", "Ke2"])
def test_illegal_or_unknown_moves_are_refused(text: str) -> None:
    uci, reason = resolve_move(Position(), text)
    assert uci is None and text in reason


def test_ambiguous_and_empty_input() -> None:
    both = Position("4k3/8/8/8/8/8/8/1N2KN2 w - - 0 1")
    assert resolve_move(both, "Nd2")[0] is None  # ferz writes Nbd2 / Nfd2
    assert resolve_move(Position(), "  ")[0] is None


def test_no_legal_moves() -> None:
    mated = Position("4k3/4Q3/4K3/8/8/8/8/8 b - - 0 1")
    assert resolve_move(mated, "Kd8") == (None, "There are no legal moves in this position.")
