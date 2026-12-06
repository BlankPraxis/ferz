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

## Board (`src/ferz/gui/widgets/board.py`)

The board is one custom-painted `QWidget`. It is not built from 64 child widgets.

- **Geometry:** the board is the largest square with whole-pixel squares that fits the widget,
  and it is centred. Corners are rounded (6 px). All coordinate maths lives in the Qt-free
  `ferz.gui.geometry`, which `tests/unit/test_gui_geometry.py` tests.
- **Squares:** a1 is a dark square. With White at the bottom, a8 is at the top-left; flipping
  puts h1 at the top-left.
- **Coordinates:** drawn inside the edge squares. File letters sit at the bottom-right of the
  bottom row and rank numbers at the top-left of the left column. Each label uses the
  opposite square colour.
- **Overlays, in paint order:**
  - last move: a yellow tint on both squares;
  - selected piece: a stronger yellow tint;
  - drop target while dragging: a white outline;
  - check: a red radial glow behind the king;
  - pieces;
  - legal-move hints: a dot on empty squares and a ring around capturable pieces;
  - promotion chooser: the board is dimmed, and four round buttons run from the promotion
    square towards the centre, in the order Q, N, R, B;
  - move-quality badge: a coloured circle with the symbol, overhanging the top-right corner
    of the destination square and clamped inside the widget.
- **Pieces:**
  - original SVGs (D16), rendered once per pixel size and device-pixel ratio and then cached
    as pixmaps;
  - the cache is bounded and cleared when it grows past 96 entries, which happens while
    resizing;
  - pixmaps are rendered at device resolution, so they stay sharp under Windows display
    scaling.

### Interaction

- **Click to move:**
  - click a piece that has legal moves, then click a highlighted destination;
  - clicking another friendly piece moves the selection to it;
  - clicking any other square, clicking the selected piece again, a right-click or Esc
    clears the selection.
- **Drag and drop:**
  - press a piece and move it past the platform drag distance;
  - the piece follows the pointer at 108 % size, and its origin square is drawn empty;
  - dropping on a legal destination makes the move;
  - dropping back on the origin keeps the piece selected;
  - dropping anywhere else, including outside the board, returns the piece.
- **Promotion:** the move is not sent until a piece is chosen in the chooser. Esc, or a click
  outside the chooser, cancels it.
- **Cursors:** an open hand over movable pieces, a closed hand while dragging, and a
  pointing hand over legal destinations.
- **Legality:** the widget can only send moves from `BoardState.legal_moves`, which come from
  `Position.legal_moves()`. When the game shows a different position, the board drops any
  selection, drag or chooser in progress.
- **Typed moves (Phase 15):** Game > Type a move… (Ctrl+M) accepts SAN as ferz writes it
  (`Nf3`, `exd5`, `O-O`, `e8=Q`; `0-0`, check marks and `!?` tolerated) or UCI (`g1f3`). The
  text is matched against the legal moves; a refused entry reopens the prompt with the
  reason. This makes the game playable without a mouse; the board's accessible description
  states whose move it is and the last move.
- **Animation (Phase 15, D24):** pieces slide to their new squares with an ease-out curve:
  Fast 110 ms, Normal 180 ms (default), Slow 300 ms, or Instant. Castling slides king and
  rook; a captured piece fades out underneath; history steps and undo slide too, and jumps of
  more than four pieces do not. Moves made by drag-and-drop do not slide again; a click
  during a slide completes it at once.
- **Coordinates** are at least 10 px high, so they stay legible on small boards.
- **Sounds (D25):**
  - a wooden placement for a move, a harder clack for a capture, two landings for castling;
  - a placement with a short bell for check, a rising chime for promotion, and soft chords
    for a new game and the end of a game.
  - Settings > Sound has an on/off switch, a volume slider with a test button, and the
    install hint when no audio player exists.

## Layout (Phase 11)

- **Board column** (`widgets/board_area.py`):
  - the engine's strip above the board and yours below;
  - the strips swap when the board is flipped;
  - the strips take the board's exact width, and the evaluation bar (Phase 13) takes its
    height;
  - the board side is a multiple of 8 px, centred in the column.
- **Player strips:**
  - avatar, name and detail: the engine's search limit and colour, or your colour;
  - a status pill: "Thinking… 1.4 s · depth 5" (accent green) for the engine, and
    "Your move" (muted) for you.
- **Sidebar:** a fixed 380 px card containing, from top to bottom:
  - the title;
  - the game status line;
  - a review banner, shown only while reviewing history: "Reviewing 12. Nf3 — back to
    game" (White's moves use `.`, Black's `…`); clicking it returns to the live game;
  - the history area: a "Moves" heading, the move table (number, White, Black; SAN; the
    displayed move highlighted on a raised rounded cell; a right-hand slot per move for the
    Phase 13 quality badge) and four navigation buttons (start, previous, next, current)
    with icons painted at runtime;
  - the action buttons Flip board, Undo, Resign and Claim draw, disabled when unavailable;
  - the primary **New game** button.
- **Menus:**
  - Game: New game (Ctrl+N), Rematch (Ctrl+Shift+N), Settings (Ctrl+,), Undo (Ctrl+Z),
    Claim draw, Resign, Quit (Ctrl+Q);
  - View: Flip board (F), Start position (Home), Previous move (←), Next move (→),
    Current position (End);
  - Analysis: Rate moves automatically, Rate both sides, Rate all unrated moves, Re-rate the
    shown move (Ctrl+R);
  - Help: Keyboard shortcuts (F1), About.
- **Confirmations:** abandoning an unfinished game (New game, Rematch) and resigning both ask
  first.
- **Game-over dialog:**
  - "You won" / "ferz won" / "Draw", the result (1-0 / 0-1 / ½-½) and the reason;
  - Review game, Rematch, or New game.
- **New Game dialog:**
  - colour: White / Random / Black;
  - opponent preset: Quick (depth 3), Standard (depth 6), Deep (3 s per move), or Custom,
    which uses the current Settings;
  - start position: standard, or FEN with live validation. "Start game" is disabled while
    the FEN is invalid.

## Analysis display (Phase 13)

- **Move list:** each rated move has a round badge at the right of its cell, with the
  classification symbol in white on the classification colour (★ Best, ✓ Excellent, ✓ Good
  in a muted green, ?! Inaccuracy, ? Mistake, ?? Blunder). A move waiting for analysis shows a
  faint ring. The tooltip gives the classification, reason, played and best move with
  evaluations (White's view), loss and depth.
- **Board:** the badge of the *displayed* move overhangs its destination square (one badge
  at most; none at the start position).
- **Review panel** (below the navigation buttons):
  - badge, move ("3. Bc4"), classification word in its colour, and the evaluation of the
    displayed position ("Eval -2.81 · depth 6");
  - the reason ("316 centipawns worse than the best move");
  - Played / Best / Loss / Depth rows (Best and Loss only when the move was not the
    engine's);
  - "Low confidence…" when the searches disagreed.
- **Evaluation bar** (26 px, left of the board, the board's height):
  - White's share is on White's side of the board (bottom, or top when flipped), with a thin
    accent midline;
  - the magnitude is printed at the end of the side that is better (the sign is implied by
    the position, the full signed value is in the review panel and tooltip; ten pawns or more
    use one decimal);
  - transitions are animated over 280 ms;
  - an unknown evaluation dims the bar and shows "…" or "-".

Screenshots taken on WSLg during development confirmed:
- ratings, badges, panel and bar agree for live and reviewed positions;
- the bar is correct with the board flipped.

## Settings and clocks (Phase 14)

- **Settings dialog** (Game > Settings…, Ctrl+,): four tabs, each ending with a faint note
  saying when its changes apply.
  - **Board:** colours (Meadow, Walnut, Slate), orientation (your colour or White at the
    bottom), piece movement (animation speed or Instant), coordinates, legal-move hints,
    last-move and check highlights.
  - **Opponent:** search limit (fixed depth, time per move, node count, game clock) with
    the matching fields; Quick / Standard / Deep preset buttons, explained underneath; hash
    with a Clear hash button and a red memory note above 512 MB; move overhead.
  - **Analysis:** rate moves automatically, depth, rate the engine's moves too, show
    ratings, show the evaluation bar.
  - **Advanced:** experimental search-feature switches for the opponent, Enable all, and the
    path of the settings file.
  - **Buttons:** Restore defaults (fills the dialog only), Cancel, Apply (applies and saves),
    OK (Apply and close). Button icons are removed for a text-only, calm look.
  - A hash above 512 MB asks for confirmation before it is applied.
- **Inputs:** checkboxes and radio buttons have themed indicators (accent fill and an original
  white check mark, `assets/icons/check.svg`); spin boxes and combo boxes share the input
  style.
- **Clocks:** a rounded time box at the right of each player strip ("4:59", "1:02:03", tenths
  under ten seconds). The running clock is light with dark text; under 20 s it turns red.

