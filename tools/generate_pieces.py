"""Generate ferz's original chess-piece artwork (``src/ferz/gui/assets/pieces/*.svg``).

The twelve SVGs are derived from one set of hand-written outlines so that both colours stay
consistent. The artwork is original to this project and covered by its MIT licence.

Usage::

    .venv/bin/python tools/generate_pieces.py
"""

from __future__ import annotations

from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "src" / "ferz" / "gui" / "assets" / "pieces"

# Shared plinth used by every piece except the pawn (which has a smaller one).
BASE = "M10.5 39.5h24v-1.9c0-1.8-1.4-3.1-3.1-3.1H13.6c-1.7 0-3.1 1.4-3.1 3.1z"
SMALL_BASE = "M12.5 39.5h20v-1.7c0-1.7-1.3-3-3-3h-14c-1.7 0-3 1.3-3 3z"

# Each piece: filled outline paths, then detail strokes (drawn in the contrasting colour).
PIECES: dict[str, tuple[list[str], list[str]]] = {
    "P": (
        [
            SMALL_BASE,
            "M22.5 8.2a4.9 4.9 0 0 0-3.2 8.6c-1.6.6-2.6 1.7-2.6 3 0 1.1.7 2 1.9 2.6"
            "-.4 4.4-1.9 8.4-3.9 12.4h15.6c-2-4-3.5-8-3.9-12.4 1.2-.6 1.9-1.5 1.9-2.6"
            " 0-1.3-1-2.4-2.6-3a4.9 4.9 0 0 0-3.2-8.6z",
        ],
        [],
    ),
    "N": (
        [
            BASE,
            "M23.4 8.6c-.8-1.4-2.2-2.5-3.3-2.7l.4 2.7c-4.6 1.3-8.6 5.3-10 10.4l-1.9 5.6"
            "c-.5 1.6.3 3.2 1.9 3.7 1.4.5 2.7-.1 3.6-1.1l1.7-1.9c1.4-.3 2.8-1 3.9-2.1"
            ".5 3-1 5.6-3.3 7.9l-2.8 3.4h17.9c.9-6.7 1.4-13.2-.2-17.9-1.6-4.9-4.8-7.6-7.9-8z",
        ],
        [
            "M18.3 15.4a1 1 0 1 1 0 .01",  # eye
            "M11.6 24.6l.9-.5",  # nostril
            "M27.3 11.9c2.2 3.4 2.9 8.6 2.3 14.6",  # mane
            "M16.9 22.6c.9-.8 1.6-2 1.9-3.3",  # jaw
        ],
    ),
    "B": (
        [
            BASE,
            "M18.6 30.2c-.4 1.7-1.3 3.1-2.6 4.3h13c-1.3-1.2-2.2-2.6-2.6-4.3z",
            "M16.9 27.3h11.2a1.45 1.45 0 0 1 0 2.9H16.9a1.45 1.45 0 0 1 0-2.9z",
            "M22.5 10.3c-4.7 3.6-7.6 7.7-7.6 11.6 0 2.8 1.6 4.6 3.6 5.4h8c2-.8 3.6-2.6"
            " 3.6-5.4 0-3.9-2.9-8-7.6-11.6z",
            "M22.5 5.3a2.5 2.5 0 1 0 0 5 2.5 2.5 0 1 0 0-5z",
        ],
        ["M25.3 14.2l-4.6 5.6"],
    ),
    "R": (
        [
            BASE,
            "M12.3 14.3V8.6h4.2v2.6h3.4V8.6h5.2v2.6h3.4V8.6h4.2v5.7l-2.6 2.5v12.7l2.3 5H12.6"
            "l2.3-5V16.8z",
        ],
        ["M14.9 16.8h15.2", "M14.9 29.5h15.2"],
    ),
    "Q": (
        [
            BASE,
            "M12 34.5l-.6-2.3h22.2l-.6 2.3z",
            "M11.4 32.2l-2.6-17.6 5.4 8.4 1.4-11.6 4.6 10.6 2.3-12.2 2.3 12.2 4.6-10.6 1.4 11.6"
            " 5.4-8.4-2.6 17.6z",
            "M8.8 10.4a2.1 2.1 0 1 0 0 4.2 2.1 2.1 0 1 0 0-4.2z",
            "M15.6 7.2a2.1 2.1 0 1 0 0 4.2 2.1 2.1 0 1 0 0-4.2z",
            "M22.5 5.8a2.1 2.1 0 1 0 0 4.2 2.1 2.1 0 1 0 0-4.2z",
            "M29.4 7.2a2.1 2.1 0 1 0 0 4.2 2.1 2.1 0 1 0 0-4.2z",
            "M36.2 10.4a2.1 2.1 0 1 0 0 4.2 2.1 2.1 0 1 0 0-4.2z",
        ],
        ["M12.6 28.8c6.6-1.4 13.2-1.4 19.8 0"],
    ),
    "K": (
        [
            BASE,
            "M12 34.5l-.6-2.4h22.2l-.6 2.4z",
            "M11.4 32.1c-3.9-3.6-5.4-9.6-1.8-12.4 3.9-3 9.1-.2 12.9 5.4 3.8-5.6 9-8.4 12.9-5.4"
            " 3.6 2.8 2.1 8.8-1.8 12.4z",
            "M22.5 13.4c-2.3 0-3.6 2-3.6 4.4 0 2.6 1.6 5.3 3.6 7.3 2-2 3.6-4.7 3.6-7.3"
            " 0-2.4-1.3-4.4-3.6-4.4z",
            "M21.3 4.2h2.4v2.4h2.4V9h-2.4v4.4h-2.4V9h-2.4V6.6h2.4z",
        ],
        ["M12.6 28.7c6.6-1.4 13.2-1.4 19.8 0"],
    ),
}

COLOURS = {
    # prefix: (fill, outline, detail)
    "w": ("#f8f7f3", "#1d1d1f", "#1d1d1f"),
    "b": ("#2f3033", "#101011", "#dcdcd8"),
}


def piece_svg(letter: str, colour: str) -> str:
    fill, outline, detail = COLOURS[colour]
    shapes, details = PIECES[letter]
    body = "\n".join(f'    <path d="{d}"/>' for d in shapes)
    lines = "\n".join(f'    <path d="{d}"/>' for d in details)
    detail_group = (
        f'  <g fill="none" stroke="{detail}" stroke-width="1.3" stroke-linecap="round"'
        f' stroke-linejoin="round">\n{lines}\n  </g>\n'
        if details
        else ""
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 45 45">\n'
        f'  <g fill="{fill}" stroke="{outline}" stroke-width="1.5" stroke-linejoin="round">\n'
        f"{body}\n  </g>\n{detail_group}</svg>\n"
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for colour in COLOURS:
        for letter in PIECES:
            (OUT / f"{colour}{letter}.svg").write_text(piece_svg(letter, colour), encoding="utf-8")
    print(f"wrote {len(COLOURS) * len(PIECES)} pieces to {OUT}")


if __name__ == "__main__":
    main()
