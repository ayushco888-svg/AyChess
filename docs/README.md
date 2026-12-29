# AyChess v1.0 Documentation

This folder describes how AyChess v1.0 works. It is written from the v1.0
source code and the release build (`dist/AyChess.exe` + `dist/frontend`).

AyChess is a Windows desktop chess app. It has three parts:

- a native window (pywebview / Microsoft Edge WebView2),
- a local React frontend (TypeScript, Vite, chess.js),
- a local Python backend (FastAPI, python-chess) that controls Stockfish 19.

Everything runs on the user's computer. The app uses the internet only for
Play Online (Lichess), public account search (Chess.com and Lichess), opening
explorer data (Lichess), and AI text from a provider the user connects.

## Documents

| Document | What it covers |
| --- | --- |
| [User Guide](user-guide.md) | Install, play, analyse, review, OwnBoard, settings and fixes. |
| [Architecture](architecture.md) | Processes, startup, ports, request flow, packaging and thread model. |
| [Frontend](frontend.md) | Every screen, board behaviour, clocks, sounds, keyboard keys and local state. |
| [Backend API](backend-api.md) | All HTTP endpoints, request and response shapes, streaming and errors. |
| [Engine and Game Review](engine-review.md) | Stockfish control, position analysis, game review pipeline, move labels, accuracy and arrows. |
| [Coach and AI](coach-ai.md) | Fact sheet, chess brain, board facts, text guard, local model, six API providers, key storage and SQLite cache. |
| [Openings and Explorer](openings-explorer.md) | Local opening database, book-move rules, masters and Lichess explorer, OwnBoard opening data. |
| [Online Play and Accounts](online-accounts.md) | Lichess Board API online play, tokens, game actions, and public account game search. |
| [Data and Storage](data-storage.md) | Files in `%APPDATA%\AyChess`, browser storage, caches and reset paths. |
| [Development](development.md) | Run from source, build the executable, tests, CI, limits and credits. |

## Quick facts (v1.0)

- **Play modes:** Play Computer (Stockfish, target Elo 100 to 3190), Play Two
  Person (one board), Play Online (Lichess Board API).
- **Analysis:** single position (PGN or FEN), public account search (Chess.com
  and Lichess), and full game review with ten move labels.
- **Game review:** Stockfish 19, MultiPV 3, default depth 20, deeper
  verification for candidate moves, Lichess-style accuracy, opening name,
  best-move and threat arrows, and AyBot explanations that state capture
  exchanges with their real net result.
- **OwnBoard:** analysis board, variation tree with comments and NAGs, position
  editor, MultiPV engine panel (up to 5 lines), opening panel, masters and
  Lichess explorer, PGN import and export.
- **Coach:** deterministic chess brain that checks pieces, bishop colour,
  blocked rays and capture exchanges. Optional local GGUF model (pick any
  `.gguf` file in Settings), or one of six API providers: Google Gemini,
  Groq, OpenRouter, OpenAI, Anthropic Claude and DeepSeek.
- **Appearance:** 5 board themes, 6 piece sets, 5 game sounds.
- **Local data:** `%APPDATA%\AyChess\settings.json`, `ai_keys.dat` (Windows
  DPAPI-encrypted keys), and `aychess.db` (SQLite explanation cache).
- **Backend:** 51 HTTP routes, 21 service modules, 12 test files with 161 tests.

## How to read this folder

Start with [Architecture](architecture.md) for the big picture. Then read the
document for the feature you care about. Each document names the source files
it describes so you can check the code.

The source tree is in the repository. The release zip
(`AyChess-v1.0.0.zip`) also contains `dist/AyChess.exe`, `dist/frontend`,
`stockfish.exe` and the full source. The zip is the run-ready copy; the git
repository does not store built files or the engine binary.
