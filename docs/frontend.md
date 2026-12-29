# Frontend

The frontend is a React 18 + TypeScript single-page app built with Vite 5.
Chess rules on the client side use chess.js. The main file is
`src/frontend/src/App.tsx`; the rest is split into components, hooks, utilities
and the OwnBoard workspace.

## 1. Top-level views

`App.tsx` keeps a `view` state with six values:

| View | Meaning |
| --- | --- |
| `play` | Game setup, live game (computer, two person, online) and post-game card |
| `analysis` | Import page with PGN / FEN and Search Account tabs |
| `review` | Move-by-move game review page |
| `summary` | Game Analysis summary page |
| `ownboard` | OwnBoard analysis workspace |
| `settings` | Settings page |

The app header has navigation for Play, Analyse, OwnBoard and Settings. The
Back button uses the current view and game state to choose where to go. If a
game is in progress, the app asks before leaving.

## 2. Play

### 2.1 Setup

The Play setup has two steps:

1. **Mode:** Play Computer, Play Two Person, or Play Online.
2. **Options:** clock, side, strength or online options, then start.

Clock presets:

- No clock
- Bullet: 30 sec, 1+0, 1+1, 2+1
- Blitz: 3+0, 3+2, 5+0, 5+5, 10+0
- Rapid: 10+0, 10+5, 15+10, 30+0, 30+20
- Daily: 1, 3 or 7 days per move
- Custom: minutes (0-180), seconds (0-59), increment (0-180)

Play Computer adds:

- side choice: White or Black,
- Stockfish target Elo from 100 to 3190 in steps of 10,
- a note that below 1320 the app weakens move choice further and that ratings
  are approximate.

Play Online only shows Rapid, Classical and Daily presets plus custom, because
Lichess rejects Bullet and Blitz for third-party board apps. The online setup
also has:

- Casual or Rated,
- side: White, Random or Black,
- optional opponent rating range (600 to 3500),
- connected Lichess profile with ratings,
- the last 10 Lichess games with a Refresh button,
- a fair-play note: engine help and analysis are off during online play.

If no Lichess token is connected, the setup shows the three steps to create a
token with the `board:play` scope and a button to open Settings.

### 2.2 Live board

`ChessBoard.tsx` draws the board, pieces, arrows, last move and legal marks.
`Square.tsx` handles one square and `ChessPiece.tsx` renders a piece image
from `/pieces/<set>/<color><type>.svg`.

Board features:

- drag and drop, or click a piece and click a target square,
- legal move dots (can be turned off in Settings),
- last move highlight (can be turned off),
- coordinates (can be turned off),
- piece landing animation (can be turned off),
- promotion picker for queen, rook, bishop or knight,
- flip board,
- Undo,
- input lock while the computer is thinking in Play Computer.

Clocks:

- Tick every 100 ms.
- Pause while a dialog is open, while previewing an earlier position, or
  after the game ends.
- Increment is added after a move; Daily games reset the clock to the base
  time per move.
- Snapshots are saved so Undo restores the earlier clocks.
- In local and computer games, a flag fall ends the game. In online games the
  Lichess clock is authoritative.

### 2.3 Play Computer

- When it is Stockfish's turn, the app calls `POST /api/analyze` with the
  current FEN, depth 15 and the chosen Elo, after a 180 ms pause.
- Each request is tagged with the game revision and FEN. A late answer is
  discarded if the player moved, undid or reset.
- If Stockfish is missing, the app shows an error and a Retry action.
- If the returned move is not legal, the app shows an error instead of
  applying it.

### 2.4 Play Online

- Moves are sent to Lichess as soon as the player makes them on the board.
  The move shows at once; if Lichess rejects it, the board returns to the last
  Lichess state and shows the reason.
- The frontend long-polls `GET /api/online/session?since=<seq>&timeout=20`.
  The backend holds the request until Lichess sends an event or the timeout
  ends.
- The game screen shows offers, draw and takeback accept/decline buttons,
  Abort, Resign, Offer draw, Claim win when available, and the connected
  account names.
- Fair play: engine help and analysis are hidden while an online game runs.
- See [Online Play and Accounts](online-accounts.md) for the backend side.

### 2.5 Game end and post-game

When a game ends, a result dialog and a post-game card appear. The card has:

- Analysis depth control (default 20) and Reanalyse,
- **Game Analysis** to start a game review of the finished game,
- **Stop Analysis** while a review runs,
- **See Previous Analysis** if a review for that game already exists,
- progress display.

The finished game can be stepped through with Back and Next. The clock stays
paused during preview. A finished game review opens on the summary page.

## 3. Analyse

The Analyse page has two tabs.

### 3.1 PGN / FEN

- A text box accepts a complete PGN game or a single FEN position.
- Analysis depth can be changed before running; default 20.
- **Game Analysis** starts the review. **Stop Analysis** cancels it.
- A single FEN is sent to `POST /api/analyze`; a PGN goes to
  `POST /api/review-game`.
- After a single-position analysis, the board shows the position with the
  EnginePanel. After a game review, the app opens the Game Analysis summary.

### 3.2 Search Account

`AccountSearch.tsx` lets the user pick Chess.com or Lichess, type a public
username, and load the profile and games. Games load page by page, newest
first. Each game row shows players, result, date/time control and opening.
The user can:

- open a game in a preview board,
- step through moves with Back and Next,
- run Game Analysis on the game,
- stop a running analysis,
- return to the game in the account list,
- reopen the previous analysis for that game.

The list is cached on the backend for a short time; pages have a Refresh
option that forces a new fetch.

## 4. Game Analysis summary and review

### 4.1 Summary page

The summary page shows:

- a preview board for the game,
- game accuracy for White and Black,
- analyzed depth and total plies,
- counts of each move label for both sides,
- filter buttons by side and label,
- accuracy by phase (opening, middlegame, endgame) when available,
- **Start Review** to enter move-by-move mode.

The review integrity check from the backend is respected: if the label counts
do not match the move count, the summary does not mark results as ready.

### 4.2 Move-by-move review page

The review page has three areas:

- **Board column:** board, eval bar (win chance), first/previous/next/last
  buttons, move counter.
- **Explainer column:** **Get AI explanation** button and the
  `ReviewInsightPanel` with the move, label, Stockfish evaluation, best move
  and the AyBot card.
- **Side column:** coach perspective menu (White, Black, Both), arrows menu,
  move list with labels, and the Opening panel.

Review behaviour:

- Arrow keys step through the review (filters are respected). On the move
  list, Home/End-style first and last buttons are also present.
- Press **G** in review mode to request an AI explanation when the stored
  explanation mode is `ai`.
- Best-move arrows: up to three green shades for the engine lines. A red
  threat arrow shows the opponent's concrete threat. Arrows show only for the
  side whose turn it is in the reviewed position.
- The eval bar uses the White expected score from Stockfish.
- The Opening panel shows the deepest opening recognised in the game, split
  into name and variation.
- The reviewer can filter the move list by label or color; navigation uses
  only the matching moves.
- Moving to any position plays the sound of the move that leads there. The
  starting position is silent.

`ReviewInsightPanel.tsx`:

- In `stockfish` explanation mode it shows the deterministic brain text from
  the review item (`brainWhy` or `brainSummary`).
- In `ai` explanation mode the button calls `POST /api/explain-move` with
  `{ item, playerLevel: 'intermediate', enableLlm: true, refresh: true }`.
  It shows "AyBot is thinking..." while waiting and an error text on failure.
- The panel always shows the grade, evaluation and recommended move.

## 5. OwnBoard

OwnBoard is a separate analysis workspace. Files are under
`src/frontend/src/ownboard/`.

| File | Role |
| --- | --- |
| `OwnBoard.tsx` | Layout, toolbar, board, PGN panels, arrows menu |
| `useOwnBoard.ts` | Tree, moves, variations, comments, NAGs, FEN edit, PGN |
| `useOwnBoardEngine.ts` | Calls `/api/ownboard/analyze`, debounces, stops |
| `useOpeningRecognition.ts` | Calls `/api/ownboard/opening` |
| `EnginePanel.tsx` | MultiPV lines, click a line to play its first move |
| `EvalBar.tsx` | Win-chance bar for the side to move |
| `ExplorerPanel.tsx` | Masters and Lichess explorer with filters and cache |
| `MoveTree.tsx` | Variation tree navigation and editing |
| `PositionPanel.tsx` | FEN editor and piece palette |
| `api.ts` | Typed calls to `/api/ownboard/*` |

Key behaviour:

- The tree is saved in browser local storage under `aychess.ownboard.v1`.
- Each move node keeps SAN, UCI, FEN, ply, parent, children, comment and
  annotation (NAG).
- Comments and NAGs survive PGN import and export.
- The root can be the standard start position or a custom FEN. Castling
  rights are pruned when the king or rook is not on its start square.
- Edit mode pauses engine analysis. It is also paused when the game is over.
- The right panel has three tabs: Explorer, Engine, Position.
- The engine panel requests MultiPV 1 to 5 (default 3) at depth 18 by default,
  but asks Stockfish for at least 3 lines so the board arrows always have the
  full set. Stop calls `/api/ownboard/stop`.
- PGN import parses through `/api/ownboard/pgn/parse`; export builds PGN via
  `/api/ownboard/pgn/export`. Copy puts the PGN on the clipboard.
- Perspective options include side to move, White, Black and a manual flip.
  Arrows can show 1 to 3 engine lines and a threat arrow.
- Clicking a node in the tree or move list updates the board and plays the
  sound of the move that leads to that node.
- Reset is a two-step action to prevent accidental loss.

## 6. Settings

Settings are stored in browser local storage under `aychess.settings.v1` and
also sent to the backend `settings.json`. On startup the frontend loads the
backend copy, because the port changes each launch and browser storage is
tied to the old origin.

Cards on the Settings page:

1. **Appearance** - board theme and piece set.
   - Themes: Classic, Tournament, Blue, Walnut, Midnight.
   - Piece sets: Classic (cburnett), Staunty, Anarcandy, California, Maestro,
     Merida.
2. **Board display** - board coordinates, legal move markers, last move
   highlight, piece move animation.
3. **Sound** - on/off, volume 0 to 100 in steps of 5, and Test buttons for
   Move, Capture, Check, Checkmate and Analysis complete.
4. **Lichess API** - token input (hidden), Connect, connected state with
   username, Reset token. The card tells the user to create a token at
   `lichess.org/account/oauth/token` with the `board:play` scope.
5. **AI explanation model** - Local or Connect an API.
   - Local shows "Ready offline", "Model file missing" or "No model selected".
     **Select model (.gguf)** opens the native Windows file picker (only
     `.gguf` files). **Clear** removes the saved path. If the saved file was
     moved or deleted, a warning names the path and asks the user to select
     the file again or Clear. AyChess does not scan folders.
   - Connect an API shows the provider list with connected marks, key input,
     Reset key and the console link for the selected provider.
   - Step 2 picks the provider and the model. The model picker has search and
     All / Free / Paid filters. Models load from the provider's own model list
     for the connected key. A model counts as Free when its name has `free`
     or `:free`; all Groq and Gemini models count as Free.
   - Keys are never shown again after saving.
6. **SQLite database** - shows path, size and cached explanation count.
   Buttons: Clear cached AI explanations, Reset database (with confirm).
7. **Reset settings** - Reset to defaults for theme, pieces, helpers and
   sound. This does not delete keys or the database.

## 7. Settings model (`appSettings.ts`)

Default values:

| Setting | Default |
| --- | --- |
| boardTheme | classic |
| pieceSet | cburnett |
| showCoordinates | true |
| showLegalMoves | true |
| showLastMove | true |
| pieceAnimation | true |
| soundEnabled | true |
| soundVolume | 100 |
| lichessConnected | false |
| lichessUsername | "" |
| explanationMode | stockfish |

`explanationMode` is `stockfish` or `ai`. It controls whether the review panel
shows deterministic coach text or asks for an AI rewrite. A legacy
`stockfishExplanation: false` value is migrated to `ai`.

Settings are saved to local storage and sent to `PUT /api/settings`. The
backend protects the Lichess token and AI selection fields from being changed
by this generic endpoint.

## 8. Hooks and state

`useChessGame.ts`:

- wraps chess.js for legal moves, FEN, history, promotions, undo,
- supports loading a FEN, PGN or move list,
- has preview mode (step through a finished or imported game without
  changing the live game) and live revisions used to reject late engine
  answers.

`useEngine.ts`:

- `checkConnection` calls `/api/health` and repeats every 30 seconds,
- `analyse` calls `/api/analyze` with abort support,
- `reviewGame` calls `/api/review-game` and reads NDJSON events; it throws on
  `error`, handles `cancelled`, and returns the `final` event,
- `stopReview` calls `/api/review-game/stop` with `keepalive`,
- `stopAnalysis` aborts the fetch and asks `/api/analyze/stop` to free the
  engine,
- `calculateAccuracy` calls `/api/accuracy`.

`App.tsx` holds separate review state slots for PGN/FEN (`pgnReview`) and
account games (`accountReview`), so an account analysis does not overwrite a
PGN analysis and vice versa. It also holds the online session refs, clocks,
setup state, dialogs, keyboard listeners and the selected review source.

## 9. Sound system

`utils/gameAudio.ts` uses the Web Audio API. Sounds are synthesized; there
are no audio files. Five sounds exist:

| Sound | When |
| --- | --- |
| move | quiet move |
| capture | move with `x` in SAN |
| check | move ending in `+` |
| mate | move ending in `#` |
| complete | game review finishes |

Rules:

- `prepareGameAudio()` is called from the Start Game click to unlock audio in
  WebView2.
- Live play plays a sound when a move lands. Undo is silent.
- Moving back or forward in a preview, review or OwnBoard plays the sound of
  the move that leads to the shown position. The starting position is silent.
- PGN loading and analysis do not trigger live-play sounds.
- Settings can disable sound and set volume. Test buttons call the same
  functions.

## 10. Keyboard and pointer helpers

- Left and Right arrow keys step a review or preview when focus is not in a
  text field (`utils/boardKeys.ts` listens at window capture phase).
- In review mode, **G** requests an AI explanation when AI mode is on.
- **Escape** closes the perspective and arrows menus.
- In OwnBoard, clicking outside a menu closes it.

## 11. Branding and piece assets

- Static assets come from `src/frontend/public/` in development and from
  `dist/frontend/` in the build.
- Branding: logo, mark, AyBot avatar, Chess.com and Lichess icons, avatars.
- Pieces: six sets, each with 12 SVG files, plus the default set at
  `/pieces/wB.svg` style paths.
- `public/pieces/CREDITS.txt` lists piece authors and licences. The cburnett
  set includes its attribution and GPL-2.0 text.
