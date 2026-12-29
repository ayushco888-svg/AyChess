# Engine and Game Review

This document covers Stockfish control, position analysis, the full game
review pipeline, move classification, accuracy, and board arrows.

Source files:

- `src/backend/app/services/stockfish_engine.py`
- `src/backend/app/services/game_review.py`
- `src/backend/app/services/classification.py`
- `src/backend/app/services/accuracy.py`
- `src/backend/app/services/book.py`
- `src/backend/app/main.py` (routes)

## 1. Stockfish engine

`StockfishEngine` starts `stockfish.exe` as a subprocess and speaks UCI over
stdin and stdout.

- Startup sends `uci` and waits for options and `uciok`, then sets options and
  `isready`.
- Starts with 2 threads and a 128 MB hash table (set by the main engine
  factory).
- A background reader thread puts stdout lines into a queue.
- `analyse_position(fen, depth, time_ms, multipv, elo, cancel_event)` sends
  `ucinewgame` / `position fen ...` / `go`, waits for `bestmove`, and collects
  all `info` lines.
- `info` parsing keeps depth, selective depth, time, nodes, NpS, score
  (centipawns or mate), WDL when present, and principal variation for each
  MultiPV line.
- `request_stop()` sets a stop flag and sends `stop`. Searches raise
  `AnalysisCancelled` when cancelled.
- `is_alive()` checks the process. The API layer restarts a dead engine when
  needed.
- `get_evaluation_for_side()` converts the UCI side-to-move score for display.

During game review the engine gets MultiPV 3. If the engine crashes or a
search fails, the review stops it and retries once.

## 2. Position analysis (`/api/analyze`)

`POST /api/analyze` analyses one FEN with the given depth (default 15),
optional time, MultiPV and Elo.

- Returns best move in UCI and SAN, main score, principal variation, depth,
  time, nodes, all MultiPV lines, side to move, score for the side to move and
  expected points.
- Mate 0 is normalised to null so the UI never shows "mate in 0".
- A terminal position has no best move and no centipawn evaluation.
- Used by Play Computer (depth 15, chosen Elo) and single FEN analysis in the
  Analyse page.
- Stop is `POST /api/analyze/stop`.

OwnBoard uses `POST /api/ownboard/analyze` with MultiPV 1-5 and returns SAN
for each line plus arrows. See [Backend API](backend-api.md#9-ownboard-api).

## 3. Game review pipeline

`review_pgn_game()` in `game_review.py` runs the review. It streams progress
and returns one final payload.

### Step 1: Parse

- Parse the PGN with python-chess.
- Reject a PGN with no moves or illegal moves. Error text names the first
  issues.
- Walk the mainline once. For each ply record the move, SAN, UCI, side,
  move number, board before and after, and the book status from
  `BookClassifier`.
- The position list includes the starting position plus one position after
  every ply. A game with N plies has N+1 positions.

### Step 2: Book recognition

Before analysis, `BookClassifier` decides if each played move is a book move
(see [Openings and Explorer](openings-explorer.md)). The book phase covers the
opening only and is capped at ply 30. Online masters data is preferred; the
local opening dataset is the fallback.

### Step 3: Analyse all positions

- Send `start` with total plies, white plies, black plies, total moves,
  total positions and depth.
- For each position, get `PositionEvidence` at the review depth (default 20)
  with MultiPV 3.
- Terminal positions (checkmate, stalemate, draw by automatic rules) get
  automatic evidence without calling Stockfish. Draw claims that did not end
  the game are not treated as terminal.
- Cache key is `(FEN, depth, MultiPV)`. The cache holds up to 1024 entries;
  when full it is cleared. Cached values are deep-copied.
- Reject an empty result (no best move or no scored line) so it is not
  cached. Retry once with an engine restart.
- Send `progress` with phase `analysing`, position counter, move counter and
  depth.
- Check the cancel event before each position and during search. Cancel
  raises `ReviewCancelled`.

### Step 4: Preliminary classification

- Build `MoveClassification` records for each ply with the base evidence.
- Some labels need a closer look: Brilliant, Great, Miss, moves close to a
  severity boundary, and later boundary cases.
- At most 32 candidate moves are selected for verification, in priority
  order (Brilliant candidates first).
- Verification uses a deeper depth (base + 2; Brilliant candidates get a
  deeper target), cached by the same key scheme.
- Send `progress` with phase `verifying`.
- A final pass rebuilds the records. If new moves land on a boundary, they
  also get verification (up to 3 passes).
- Each record is marked `final` or `provisional` with a confidence value
  (high, medium, low) and the depth used.
- If analysis fails for one move after retries, the item gets status
  `failed` and an explanation asking the user to retry.

### Step 5: Accuracy and phases

- Convert position evaluations to White's point of view.
- Terminal checkmate positions are scored as mate for the winner.
- `game_accuracy()` computes White accuracy, Black accuracy, per-move
  accuracy and White win chance over time.
- `division_from_boards()` and `phase_accuracies()` split the game into
  opening, middlegame and endgame using the scalachess Divider rules.
- A game needs at least one move from each side before game accuracy is
  shown.

### Step 6: Final payload

The `final` event includes:

- `reviewId`, `depth`, `totalPlies`, `totalMoves`, `whitePlies`, `blackPlies`
- `items`: starting position plus one item per ply
- `accuracy`: white, black, moves, white win percent
- `counts`: label counts for White and Black
- `phases`: phase accuracy data
- `opening`: recognised opening information when available
- `integrity`: check that total plies, unique ply records and classified
  counts match, with lists of duplicate, unclassified, provisional and failed
  plies
- game metadata when present in the PGN (players, result, etc.)

Each item includes:

- identity: `id`, `ply`, `moveNumber`, `side`, `san`, `uci`, `fen`
- display: `evaluation`, `whiteEvaluation`, `whiteMate`,
  `recommendedMove`
- label: `label`, `status`, `confidence`, `analysisDepth`, `explanation`
- accuracy: `whiteExpectedScore`, `whiteExpectedPoints`,
  `expectedPointLoss`, `moveAccuracy`
- evidence: `evidence` (position before), `evidenceAfter` (position after)
- arrows: `bestLines` (top lines) and `threat`
- coach: `brainSummary`, `brainWhy`, `brainBetterMove`, `brainConcepts`,
  `brainConfidence`, `brainVerified`

The frontend summary uses the counts and accuracy. The review page uses the
items, arrows and opening panel. Coach fields are stored so re-navigation is
instant; the `/api/explain-move` path always rebuilds fresh brain text.

## 4. Move classification

`classification.py` turns engine and game facts into exactly one of ten
labels for each played ply:

| Label | Symbol | Meaning (short) |
| --- | --- | --- |
| Brilliant | !! | Strong move, often a sound sacrifice, clearly better than alternatives |
| Great | ! | A move that is uniquely needed or finds a key idea |
| Best | star | Stockfish's top move |
| Excellent | ! | Almost as good as the best move |
| Good | check | Reasonable move with small loss |
| Book | book | Established opening theory |
| Inaccuracy | ?! | Small but real loss |
| Mistake | ? | Serious loss |
| Miss | X | Missed a real winning chance while keeping a playable position |
| Blunder | ?? | Large loss |

Rules are deterministic. Inputs include:

- centipawn loss and winning-chance loss from the mover's view,
- whether the played move is the engine top move and its MultiPV rank,
- gap between the best move and the next distinct candidate,
- material sacrifice check (piece values, what is captured, what is left),
- forced mate situations,
- whether the position is already lost or winning,
- opening book status,
- tactical checks such as forcing checks and terminal results.

Key constants in v1.0:

| Constant | Value |
| --- | --- |
| CP_CEILING | 1000 (10 pawns) |
| WIN_CHANCES_MULTIPLIER | -0.00368208 |
| BLUNDER_WIN_LOSS | 36.0 points |
| MISTAKE_WIN_LOSS | 8.5 points |
| INACCURACY_WIN_LOSS | 7.0 points |
| GOOD_WIN_LOSS | 3.0 points |
| MISS_MIN_BEFORE_WIN | 60.0 |
| MISS_MIN_AFTER_WIN | 3.0 |
| MISS_MIN_GAP_WIN | 5.0 |
| LOST_POSITION_WIN | 15.0 |
| LOST_POSITION_INACCURACY_CP | 200 |
| LOST_POSITION_MISTAKE_CP | 350 |
| LOST_POSITION_GOOD_CP | 120 |
| WINNING_POSITION_WIN | 85.0 |
| WINNING_POSITION_GOOD_CP | 100 |
| BEST_NEAR_MATCH_CP | 15 |

Adjustments apply in already lost or already winning positions so small
errors do not get harsh labels there. Winning chances saturate near 0% and
100%, so:

- When the mover is clearly winning before and after (both at least 85%),
  the move is Best, Excellent or Good, never Inaccuracy or worse. A real
  centipawn concession of 100 or more is Good.
- In an already lost position (below 15%), the centipawn thresholds are
  higher (200 for Inaccuracy, 350 for Mistake), because evaluations move a
  lot there and small drops are not real concessions.

Great requires a unique move below 85% winning chances: either a quiet move
that holds a difficult position, or a forcing move (capture, check,
sacrifice) with a big gap to the next engine line. Routine recaptures, pawn
grabs in decided positions and quiet continuations in winning positions are
not Great. A checkmate is always Best, even inside the opening book.

Labels are independent from accuracy: accuracy is a percentage, labels come
from loss bands and context.

Book moves are decided before engine classification. A played move is Book
when it is established master theory (see
[Openings and Explorer](openings-explorer.md)). Named-opening membership
alone is not enough.

Each `MoveClassification` carries an `evidence` object with engine lines,
played line, candidate gap, sacrifice details, book information, terminal
flag, previous move loss and the fields used for the label. It also has a
deterministic `explanation` string that states the label and reason.

Reason text and coach facts also follow capture exchanges.
`board_facts._see_capture_line()` plays only legal captures on the target
square, and `_exchange_sequences()` keeps lines with at least one recapture.
The net material result goes into the evidence and is used by
`label_reason.py`, the fact sheet and the guard. For example `Bxe5 dxe5 Nxe5`
wins a pawn, so the note does not say the knight is won.

`count_classifications()` checks the invariant: one classification per ply,
split by color, with no duplicates.

## 5. Accuracy calculation

`accuracy.py` mirrors the official Lichess method.

- Convert centipawns to winning chances with the logistic formula. The
  centipawn value is capped at 1000 (mate scores too). The multiplier is
  `-0.00368208`.
- Move accuracy uses the mover's win chance before and after the move with
  the Lichess accuracy formula:

```text
accuracy = A + B * exp(K * (winBefore - winAfter) * 100)
A = 103.1668100711649
K = -0.04354415386753951
B = -3.166924740191411
```

- Values are clamped to 0-100.
- Game accuracy uses the weighted mean and harmonic mean of move accuracies
  over sliding windows, as in lila `AccuracyPercent.scala`. Small samples use
  the single window. A side with no moves has no game accuracy.
- Opening, middlegame and endgame phases use `division_from_boards()` (the
  scalachess Divider rules based on piece count, back-rank pieces and mixed
  material) and `phase_accuracies()`.

The frontend sends evaluations to `/api/accuracy` only for direct accuracy
requests. Game review computes accuracy on the backend as part of the final
payload.

## 6. Arrows and threats

`game_review.py` also builds arrows for Game Review and OwnBoard.

- **Best lines:** the top MultiPV lines at the position, converted to board
  arrows. The frontend shows up to three in shades of green and shows them
  only when it is that side's turn.
- **Threat arrow:** finds the opponent's best concrete threat against the
  side to move. It uses a null-move search (same position with the other side
  to move), a static exchange evaluation (`_see`) and one-move gain checks.
  A threat must be real: mate, a winning capture, or a mate/winning capture
  next move. A won pawn (at least 100 centipawns) is the smallest threat.
- A null move is skipped in check or in terminal positions.
- OwnBoard requests always ask for at least 3 engine lines so arrows have
  enough data even if the user chose fewer visible lines.

## 7. Book classification

`BookClassifier` in `book.py`:

1. Check the position in the Lichess masters explorer.
2. Book requires at least 25 master games with that continuation and a share
   of at least 0.25% (`BOOK_MIN_MASTERS_SHARE = 0.0025`).
3. If the explorer is unreachable, fall back to the bundled named-opening
   dataset (local book lookup).
4. The book phase ends once the line leaves the master database, or at ply
   30. A single non-book sideline does not always end the phase early.
5. Explorer response normalisation converts Lichess castling UCI (`e1h1`,
   `e1a1`) into standard UCI (`e1g1`, `e1c1`), so explorer moves always match
   board moves.

Exact thresholds are fixed policy, not tuned per game.

## 8. Caching and performance

- Game review engine evidence cache: keyed by `(FEN, depth, MultiPV)`,
  maximum 1024 entries, cleared when full.
- Each review cancels cleanly when the client disconnects or calls stop.
- Progress events keep the UI responsive for long games.
- Verification is capped at 32 candidates per review to bound time.
- Late final-pass boundary moves may add a small number of extra deep
  analyses (up to 3 passes).

## 9. Limits

- Stockfish must be present. Without it, review and analysis return 503.
- PGN input is mainline only for review. Variations are parsed by OwnBoard,
  not reviewed.
- The engine uses a single shared singleton, so reviews and position analysis
  take turns on the engine lock.
- Very long games take longer because every position is analysed.
- Ratings and labels are heuristic estimates; they are not a formal rating.
