# GUI design

Design direction for a graphical interface for ferz. **Status: design references only. Nothing
is implemented yet.** Read this document before any GUI work. It records what the references
are for and which decisions are still open.

Neither reference is a pixel-perfect specification. Treat them as direction for aesthetics,
layout and functionality. Improvements are welcome as long as the overall direction holds.

## References

### 1. Visual reference: polished analysis board

![Chess analysis interface used as the visual reference](references/chess-interface-reference.png)

`references/chess-interface-reference.png` (976 × 593) is a screenshot of a third-party
chess-analysis interface. It is the **primary visual reference** for:

- **Overall aesthetic:** a calm, flat, modern look that does not get in the way of the board.
- **Chessboard:**
  - green and cream squares;
  - coordinates drawn inside the edge squares (rank numbers top-left, file letters bottom-right);
  - a highlighted last move, shown as a coloured from/to pair;
  - clean, clearly readable pieces.
- **Arrows:** translucent arrows drawn on the board, for example to show the best move.
- **Evaluation bar:**
  - a vertical white/black bar beside the board;
  - its split point follows the evaluation;
  - the numeric value is printed at the end of the bar.
- **Move history:**
  - numbered rows with the White and Black moves side by side, in SAN;
  - the current move is highlighted;
  - a navigation bar underneath.
- **Move-quality annotations:**
  - small coloured badges next to moves in the history, such as `??` for a blunder and `?!`
    for an inaccuracy;
  - the same badge pinned to the destination square of the move on the board.
- **Engine lines:** a compact list of candidate lines, each with its score, under the analysis
  header.
- **Level of polish:** consistent spacing, rounded controls and restrained colour, with
  colour used for meaning (move quality, highlights) rather than decoration.

**Do not copy** any proprietary asset from it: the logo, branding, product names, icons or
piece artwork. ferz needs its own or properly licensed assets.

### 2. Concept mockup: the ferz interface

![Conceptual mockup of the ferz desktop interface](references/ferz-interface-concept.png)

`references/ferz-interface-concept.png` (1788 × 1247) is a conceptual mockup of the intended
ferz window. It is the reference for **layout, functionality and component placement**:

| Area | Contents |
|---|---|
| Title bar | "ferz — Chess" |
| Top of board column | engine card: name "Ferz", search depth and colour ("Depth 6 · Black"); status pill on the right ("Thinking…" while searching) |
| Left of board | vertical evaluation bar with its numeric value |
| Centre | the board, with coordinates and a last-move highlight |
| Bottom of board column | player label ("You · White") |
| Right panel, top | "Game analysis" header with a settings (gear) button |
| Evaluation card | large evaluation from White's point of view (`+0.35`), current depth and nodes per second |
| Move history | numbered White/Black table in SAN, with a move-quality badge after each move |
| Move review card | selected move with its classification ("2… Nf6 — Best move"), centipawn loss and analysis depth |
| Navigation | first / previous / next / last move buttons |
| Actions | Flip board, Undo, and a prominent **New game** button |

The mockup uses a dark theme: a near-black window, dark grey cards, and a green accent shared
by the board and the primary button.

The mockup is illustrative. Its board position does not match its move list, and the
evaluation bar's number differs from the evaluation card. Take the board contents and numbers
as placeholders, not as data.

## How the references combine

- **Layout and feature set** come from the concept mockup.
- **Visual finish** comes from the visual reference: board styling, arrows, badges and how
  the move list behaves.
- **Features in only one reference:**
  - Board arrows and a list of candidate lines (multi-PV) appear only in reference 1. Both are
    welcome additions.
  - Multi-PV is **not** supported by the engine yet (see README "Known limitations"). It would
    need search work first.

## Constraints from the engine

These follow from how ferz already works and should shape the GUI design:

- **Separation:**
  - A GUI is a front end, like `ferz.play` and `ferz.protocols.uci`.
  - `ferz.core`, `ferz.evaluation` and `ferz.search` must not import it.
  - It should use the public API: `Position`, `Engine`, `SearchLimits`, `SearchInfo`.
- **Dependencies:**
  - ferz has **zero runtime dependencies**.
  - A GUI toolkit is either the standard library (`tkinter`) or an optional extra, for example
    `pip install ferz[gui]`.
  - Either way, the core package must keep installing with no dependencies.
  - See the open decisions below.
- **Responsiveness:**
  - Search is pure Python at roughly 6–14 k nodes/s, so depth 6 can take seconds.
  - All searching, including move-quality analysis, must run off the UI thread.
  - Use `Engine.search(..., on_info=..., stop_event=...)` to stream depth, score and NPS into
    the UI and to cancel on Undo, New game or window close.
- **Score perspective:**
  - Engine scores are relative to the **side to move**.
  - The evaluation bar and card show the score from **White's** point of view, as `+0.35`.
  - Convert at the UI boundary.
  - Mate scores (`SearchResult.mate`) should display as `M3` / `-M3`, not as centipawns.
- **Move notation:**
  - The engine speaks UCI (`g1f3`). The move history in both references uses SAN (`Nf3`).
  - ferz has no SAN formatter yet, so one is needed and must be tested against python-chess
    in the test suite only.
- **Move-quality analysis:**
  - Classify each move by centipawn loss: the evaluation of the best move minus the evaluation
    of the move played, both searched to the same depth.
  - The thresholds and labels must be defined and documented by ferz itself. Suggested label
    set: Best, Good, Inaccuracy `?!`, Mistake `?`, Blunder `??`.
  - Analysing every move costs one or two extra searches per ply. This should be budgeted
    (fixed depth or time) and cached by position hash.

## Decisions taken (Phase 9)

The questions that were open before implementation started are resolved as follows. The
rationale for each is recorded in `docs/DECISIONS.md`.

1. **Toolkit:** PySide6, installed as the optional `gui` extra (D13).
2. **Piece artwork:** original SVGs generated by `tools/generate_pieces.py` and covered by
   the MIT licence (D16).
3. **Move-quality thresholds and analysis budget:** these are defined in Phase 13 and
   documented in `docs/ALGORITHMS.md`. Analysis runs automatically in the background, at a
   lower priority than gameplay (D17).
4. **First version's scope:** follows `docs/ROADMAP.md` phases 10–16. Arrows, multi-PV,
   premoves and variations are deferred.
5. **Entry point:** `ferz gui`, which also works as `python -m ferz gui`.

## Theme

All colours are defined in `src/ferz/gui/theme.py`:

- **Window and cards:** a dark charcoal window (`#1e1f22`) with slightly lighter cards
  (`#28292d`). The text is off-white.
- **Accent:** a single green accent (`#7fa650`), used for primary actions and focus.
- **Board themes:**
  - **Meadow** (default): cream `#ebe9cf` and green `#6f9150`;
  - **Walnut**;
  - **Slate**.
- **Overlays:** move-quality colours and square highlights are translucent, so they work on
  every board theme.
