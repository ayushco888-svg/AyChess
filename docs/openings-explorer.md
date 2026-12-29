# Openings and Explorer

This document covers the local opening database, opening recognition in
Game Review and OwnBoard, the book-move classifier, and the Lichess explorer
integration.

Source files:

- `src/backend/app/services/openings.py`
- `src/backend/app/data/openings.tsv`
- `src/backend/app/services/book.py`
- `src/backend/app/services/explorer.py`
- `src/backend/app/services/opening_ideas.py`
- `src/backend/app/main.py` (OwnBoard routes)
- `src/frontend/src/ownboard/ExplorerPanel.tsx`, `MoveTree.tsx`,
  `OwnBoard.tsx`
- `src/frontend/src/components/ReviewInsightPanel.tsx`
  (`ReviewOpeningPanel`)

## 1. Local opening database

- Data source: `lichess-org/chess-openings`, licence CC0.
- The merged TSV file is `src/backend/app/data/openings.tsv` (about 3,866
  lines in v1.0).
- `OpeningDatabase` loads it lazily once and keeps it in memory.
- Two ideas are kept separate:
  1. **Opening recognition:** the deepest named opening that matches the
     current move sequence or FEN. It returns ECO code, name, matched ply and
     book moves.
  2. **Book continuations:** moves that appear in at least one named opening
     line from the current position.
- A recognised name is not enough to call a played move a Book move in Game
  Review. Book status in review also needs master-game support from the
  explorer (next section).

API:

- `GET /api/ownboard/opening/stats` reports database state.
- `POST /api/ownboard/opening` takes `{moves: [uci...], fen?}` (up to 1200
  moves) and returns recognition and local book continuations.
- The route is also used by the Game Review Opening panel. That panel takes
  the move list of the game, asks once per game for the deepest recognised
  opening, and splits the name at `": "` into opening name and variation.

The frontend panel caches the last recognised opening for the whole game, so
the opening box keeps the name while the user steps through later moves.

## 2. Book-move classification (`book.py`)

Used by the Game Review pipeline before engine analysis.

Primary source: the Lichess masters explorer (real over-the-board master
games). A played move is Book when:

- the move appears in the position's master-game continuations (castling is
  matched in both forms: python-chess `e1g1` / `e1c1` and Lichess `e1h1` /
  `e1a1`; `book.uci_variants()` builds both names), and
- at least 25 master games continued with it
  (`BOOK_MIN_MASTERS_GAMES = 25`), and
- it accounts for at least 0.25% of games played from that position
  (`BOOK_MIN_MASTERS_SHARE = 0.0025`).

Additional rules:

- The book phase covers the opening only. `BOOK_MAX_PLY = 30` caps it.
- The phase continues while the line stays in the master database. It ends
  when the line leaves the database, or at ply 30.
- A single non-book sideline does not automatically end the phase, because
  master databases can be thin on sidelines that are still established
  theory.
- Offline fallback: if the explorer is unreachable, `local_book_lookup()`
  uses the bundled named-opening dataset.

The thresholds are fixed policy, not tuned per game.

## 3. Opening explorer (`explorer.py`)

`explorer.py` talks to the Lichess opening explorer API
(`https://explorer.lichess.org`).

Two sources:

- **Masters:** over-the-board master games. Works without a token.
- **Lichess:** rated online games. Needs a Lichess API token for the rated
  explorer; the token is verified with `/api/account`.

Filters supported by the API and UI:

- `moves`: number of top moves to return (default 12),
- `since` and `until`: year range,
- `ratings`: allowed rating bands (800, 1000, 1200, 1400, 1600, 1800, 2000,
  2200, 2500),
- `speeds`: ultraBullet, bullet, blitz, rapid, classical, correspondence.

Request handling:

- User agent: `AyChess/1.0 (local desktop chess analysis; uses the official
  explorer.lichess.ovh API)`.
- Cache entries: maximum 512. TTL: 900 s for masters, 600 s for Lichess.
- Requests are spaced by at least 0.25 s to stay polite to the upstream API.
- Request timeout is 8 s.
- Lichess castling moves (`e1h1` / `e1a1` and the black forms) are
  normalised to standard UCI (`e1g1` / `e1c1`) before the response is
  returned, so they match board moves.
- Failures return an unavailable structure instead of crashing the workspace.
  `errorKind` can be `invalid_fen`, network error or upstream error, and
  `errorStatus` carries the HTTP status when known.

Normalised response fields:

- `available`, `source`, `fen`, `opening`, `white`, `draws`, `black`,
  `total`, `averageRating`, `moves`, `cached`, `error`, `errorKind`,
  `errorStatus`.
- Each move includes SAN, UCI, result counts and percentages and average
  rating.

Token lookup order in `get_lichess_token()`:

1. Environment: `LICHESS_EXPLORER_TOKEN` or `LICHESS_API_TOKEN`.
2. Settings file (`lichessToken` saved from Settings).
3. Legacy token file.

Connecting or resetting the Lichess token in Settings calls
`clear_explorer_cache()` so old responses are dropped and new requests use the
new token.

Explorer endpoints:

- `POST /api/ownboard/explorer/masters`
- `POST /api/ownboard/explorer/lichess`
- `POST /api/ownboard/explorer/clear-cache`

All validate the FEN first and return a structured error for an invalid
position.

## 4. OwnBoard panels

- **Explorer tab** (`ExplorerPanel.tsx`): switches between Masters and
  Lichess, sets rating/speed/year filters, lists top moves with counts,
  percentages and average rating, and can play a move onto the board. It
  keeps a client-side cache and aborts old requests when the position changes.
- **Engine tab** (`EnginePanel.tsx`): shows MultiPV lines with SAN
  (`pv_san`), scores and depth. Clicking a line plays its first move.
- **Position tab** (`PositionPanel.tsx`): FEN editor and piece palette.
- **Opening recognition** (`useOpeningRecognition.ts`): shows the deepest
  recognised opening and local book continuations for the current node.
- **Eval bar** (`EvalBar.tsx`): win chance for the side to move; clears when
  the position changes until fresh evidence arrives.

## 5. Opening text in the coach

`opening_ideas.py` turns an opening lookup into one plain sentence for Book
moves, for example "Book move: this is the Italian Game. Both sides develop
fast, and White's bishop aims at f7." It looks up the opening before and after
the move in the local database.

## 6. Offline behaviour

| Feature | Without internet | Without Lichess token |
| --- | --- | --- |
| Local opening names and continuations | Works | Works |
| Game Review opening panel | Works | Works |
| Masters explorer | Unavailable (`available: false`) | Works |
| Lichess rated explorer | Unavailable | Unavailable (token needed) |
| Book classification in review | Falls back to local dataset | Masters explorer still works |
| Lichess token connect | Fails with a network error | N/A |

## 7. Credits

- Opening data: [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings), CC0.
- Explorer API: Lichess opening explorer (`explorer.lichess.org`), used with
  the app's own user agent and polite rate limits.
