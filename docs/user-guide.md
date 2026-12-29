# AyChess v1.0 User Guide

This guide explains how to install and use AyChess v1.0.

## 1. Install

1. Open the GitHub **Releases** page of the repository.
2. Download `AyChess-v1.0.0.zip`.
3. Unzip it to any folder.
4. Open the `dist` folder and double-click `AyChess.exe`.

The app needs Microsoft Edge WebView2 Runtime. It is already installed on
Windows 10 and Windows 11. If AyChess does not open, install WebView2 from
Microsoft and try again.

No Python, Node.js or Stockfish install is needed. The zip includes the exe,
the built frontend, `stockfish.exe` and the source code.

## 2. Play

Choose **Play** in the top bar. Then pick a mode.

### 2.1 Play Computer

1. Pick a clock or choose **No time limit**.
2. Pick your side: White or Black.
3. Set the Stockfish target Elo (100 to 3190). Lower values are easier.
4. Press **Start game**.

Drag a piece or click a piece and then click its target square. A promotion
asks which piece you want. Use **Undo** to take back a move.

### 2.2 Play Two Person

Two players share one board. Pick a clock and press **Start game**.

### 2.3 Play Online

Play Online uses your Lichess account.

1. Go to `https://lichess.org/account/oauth/token`.
2. Create a personal API token with the **board:play** scope.
3. In AyChess open **Settings -> Lichess API**, paste the token and press
   **Connect**.
4. Go back to **Play -> Play Online**.
5. Pick a time control (Rapid, Classical or Daily, or Custom), Casual or
   Rated, your side and an optional opponent rating range.
6. Press **Find opponent**.

While searching you can press **Cancel search**. During the game you can
offer a draw, offer a takeback, accept or decline offers, Abort, Resign or
Claim a win when Lichess offers it. Recent Lichess games appear on the setup
page and can be refreshed.

Fair play: engine help and analysis are off while an online game runs. Bullet
and Blitz are not offered because Lichess does not allow them for
third-party board apps.

### 2.4 After a game

When the game ends, a card offers **Game Analysis** (with a depth setting) and
**See Previous Analysis** if you already reviewed that game. You can also
step through the finished game with Back and Next. The clock stays paused
during preview.

## 3. Analyse

Choose **Analyse** in the top bar. There are two tabs.

### 3.1 PGN / FEN

Paste a complete PGN game or a single FEN position. Set the analysis depth if
you want (default 20). Press **Game Analysis**. Press **Stop Analysis** to
cancel.

- A FEN position gets a single-position Stockfish analysis with an engine
  panel.
- A PGN game gets a full Game Analysis summary, then a move-by-move review.

### 3.2 Search Account

Type a public username on Chess.com or Lichess. The app loads the profile and
public games. Pick a game to preview it with Back and Next, or press **Game
Analysis** to review it. Use **Load more** to get older games.

## 4. Game Analysis and review

The summary shows:

- accuracy for White and Black,
- number of moves for each label,
- filters by color and label,
- accuracy by opening, middlegame and endgame when available,
- **Start Review** to open the move-by-move page.

The ten move labels are:

| Label | Meaning |
| --- | --- |
| Brilliant | Special, strong move, often a sound sacrifice |
| Great | Very strong, often the only good move |
| Best | Stockfish's top choice |
| Excellent | Almost as good as best |
| Good | Reasonable move with small loss |
| Book | Established opening theory |
| Inaccuracy | Small loss |
| Mistake | Serious loss |
| Miss | Missed a real winning chance |
| Blunder | Large loss |

In the review page:

- use **Previous** and **Next** or the Left and Right arrow keys to step
  through moves,
- use the filter in the summary to show only certain moves or one side,
- use the **Coach perspective** menu to show White, Black or Both,
- green arrows show the best moves; a red arrow shows the opponent's threat,
- the eval bar shows who is ahead,
- the AyBot note states capture exchanges with the real net result (for
  example `Bxe5 dxe5 Nxe5` wins a pawn, not a knight),
- press **Get AI explanation** (or the **G** key in AI mode) to ask the coach
  for a richer explanation of the current move,
- the **Opening** panel shows the deepest opening found in the game.

Moves that need a closer look are analysed again at a deeper depth. A label
can stay provisional until that check finishes. If a move could not be
analysed, it shows Unavailable and a retry option.

## 5. OwnBoard

**OwnBoard** is a free analysis workspace:

- **Move tree** - make moves, add variations, add comments and annotations
  (NAGs), click any node to jump to it.
- **Position editor** - edit a FEN, place pieces from the palette, validate
  the position.
- **Engine** - MultiPV lines (1 to 5) with SAN; click a line to play its first
  move. Stop cancels the search.
- **Explorer** - masters games and Lichess rated games with rating, speed and
  year filters.
- **Opening** - recognised opening name, ECO code and book moves.
- **PGN** - import a PGN into the tree, export the tree as PGN and copy it.
- **Arrows** - show 1 to 3 engine lines and a threat arrow on the board.

Your OwnBoard tree is saved in the app's browser storage. Export a PGN if you
want to keep a permanent copy.

## 6. Coach and AI explanations

Every reviewed move has a short note from the built-in chess coach (AyBot).
It uses only Stockfish facts and board facts, so it does not invent tactics.

For richer text you can choose **Settings -> AI explanation model**:

- **Local** - runs offline from a GGUF file that you pick yourself. Press
  **Select model (.gguf)** and choose any `.gguf` file on your computer. AyChess
  saves only the file path. It does not scan folders and does not copy the
  model. Press **Clear** to remove the saved path. If you move or delete the
  file, the app warns that the model file is missing. A local 4B model needs
  about 3 GB of RAM. The model file is not included in the zip. You can also
  set `AYCHESS_MODEL_PATH` to a full `.gguf` file path.
- **Connect an API** - connect a key from one of six providers:
  Google Gemini, Groq, OpenRouter, OpenAI, Anthropic Claude or DeepSeek.
  Then pick a model from the provider's list.

API keys are encrypted with Windows DPAPI and saved in
`%APPDATA%\AyChess\ai_keys.dat`. They are never shown again after saving.
Use **Reset key** to remove one.

## 7. Settings

- **Appearance** - 5 board themes and 6 piece sets.
- **Board display** - coordinates, legal move markers, last move highlight,
  piece animation.
- **Sound** - on/off, volume and Test buttons for Move, Capture, Check,
  Checkmate and Analysis complete.
- **Lichess API** - connect or reset the Lichess token.
- **AI explanation model** - Local (Select model / Clear) or Connect an API.
  The API model picker has a search box and All / Free / Paid filters.
- **SQLite database** - see cache size and count, clear cached AI
  explanations, or reset the database.
- **Reset settings** - reset theme, pieces, board helpers and sound. This
  does not delete keys or the cache.

## 8. Where data is stored

AyChess keeps settings, keys and cache in:

```text
%APPDATA%\AyChess
```

- `settings.json` - settings and Lichess token.
- `ai_keys.dat` - encrypted AI API keys.
- `aychess.db` - cached AI explanations.

Nothing personal is stored in the app folder or the zip. To remove all saved
data, close the app and delete `%APPDATA%\AyChess`.

## 9. Troubleshooting

**The app does not open.** Install or repair Microsoft Edge WebView2 Runtime.
Check that `dist/AyChess.exe` is next to the `dist/frontend` folder.

**Stockfish is not found.** Use the release zip, which includes
`stockfish.exe` in the project root. For source runs, put `stockfish.exe` in
the project root or set `STOCKFISH_PATH`.

**Lichess explorer rates are missing.** Connect a Lichess API token in
Settings. The masters explorer and local opening names work without one.

**Play Online says no account.** Connect a token with the **board:play** scope
in Settings. Create a new token if the old one lacks that scope.

**Game search returns no games.** Check the username spelling and that the
profile is public.

**An AI explanation fails.** Check the key, internet connection and provider
credit/quota. The built-in coach note still works. A local model can fail if
the file is missing or the computer does not have enough RAM.

**Antivirus warns about the exe.** `AyChess.exe` is an unsigned PyInstaller
build and can trigger a false warning. Run it only if you trust the source,
or build it yourself with `build/build_exe.py`.

**I want a fresh start.** Close AyChess and delete `%APPDATA%\AyChess`. This
removes settings, keys, the Lichess token and the explanation cache.
