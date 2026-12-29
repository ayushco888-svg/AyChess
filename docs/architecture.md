# Architecture

## 1. Overview

AyChess is a local desktop application with a web user interface inside a
native window.

```text
+-----------------------------------------------------------+
| Windows desktop                                            |
|                                                            |
|  +-----------------------------------------------------+   |
|  | AyChess.exe (PyInstaller one-file launcher)         |   |
|  |  pywebview window (Edge WebView2)                   |   |
|  |  +-----------------------------------------------+  |   |
|  |  | React frontend (built by Vite)                |  |   |
|  |  | ChessBoard, Review, OwnBoard, Settings        |  |   |
|  |  +-----------------------------------------------+  |   |
|  |        | HTTP + NDJSON on 127.0.0.1:<port>         |   |
|  |  +-----------------------------------------------+  |   |
|  |  | FastAPI backend (uvicorn, background thread)  |  |   |
|  |  | 51 routes, 21 service modules                 |  |   |
|  |  +-----------------------------------------------+  |   |
|  |        | UCI over stdin/stdout                     |  |   |
|  |  +-----------------------------------------------+  |   |
|  |  | Stockfish 19 (stockfish.exe)                  |  |   |
|  |  +-----------------------------------------------+  |   |
|  +-----------------------------------------------------+   |
|                                                            |
|  Local files: %APPDATA%\AyChess\settings.json,             |
|  ai_keys.dat, aychess.db                                   |
|                                                            |
|  Internet (only when the user uses these features):        |
|  Lichess (online play, account games, explorer),           |
|  Chess.com (account games), AI API providers               |
+-----------------------------------------------------------+
```

The frontend never calls Stockfish or an external service directly. All
requests go to the local FastAPI server. The frontend never receives the
Lichess token or AI API keys.

## 2. Main components

| Layer | Location | Technology |
| --- | --- | --- |
| Native launcher | `src/native/launcher.py` | Python, pywebview 5.2, WebView2 |
| Backend API | `src/backend/app/main.py` | FastAPI, uvicorn, Pydantic |
| Backend services | `src/backend/app/services/*.py` | Python, python-chess, urllib |
| Opening data | `src/backend/app/data/openings.tsv` | CC0 data from lichess-org/chess-openings |
| Frontend | `src/frontend/` | React 18, TypeScript, Vite 5, chess.js |
| Engine | `stockfish.exe` | Stockfish 19 (UCI) |
| Build | `build/build_exe.py` | Vite build + PyInstaller one-file windowed exe |
| Tests | `tests/` | Python unittest / pytest (161 tests) |

## 3. Startup sequence

1. The user starts `dist/AyChess.exe`.
2. PyInstaller unpacks the bundled files into a temporary `_MEIPASS` folder.
   This includes the backend Python code, `dist/frontend`, brand assets and
   `stockfish.exe`.
3. `launcher.py` runs. In windowed mode there is no console, so it first
   replaces missing `stdout` and `stderr` with a null stream.
4. The launcher picks a free local port by binding `127.0.0.1:0`. Every launch
   can use a different port. This prevents a stale process from showing an old
   page.
5. It starts uvicorn (FastAPI) in a daemon thread on `127.0.0.1:<port>` with
   `log_config=None` and access logging off.
6. It polls `GET /api/health` up to 50 times (about 5 seconds).
7. It opens the pywebview window at `http://127.0.0.1:<port>`, with a
   `1000 x 700` default size, minimum `800 x 600`, and maximizes it when shown.
8. The backend serves the built frontend files (frozen mode: `frontend/`
   inside the bundle). The React app starts.
9. On the first `/api/health` call the backend looks for Stockfish and starts
   it. The engine is kept alive as a singleton.
10. When the window closes, the launcher sets its stop flag and calls
    `shutdown_engine()`. An `atexit` handler also stops the engine.

During development, `python -m app.main` starts only the backend on
`HOST`/`PORT` (default `127.0.0.1:8000`). `npm run dev` starts Vite on port
5173 and proxies `/api` to port 8000. The native launcher can also be started
directly with `python src/native/launcher.py`.

## 4. Backend structure

`src/backend/app/main.py` contains the HTTP layer, settings file access,
validation models and streaming endpoints. It calls these services:

| Service | Role |
| --- | --- |
| `stockfish_engine.py` | UCI process control, analysis, stop and restart |
| `game_review.py` | Full PGN review pipeline, caching, threats and arrows |
| `classification.py` | Ten move labels and evidence |
| `accuracy.py` | Lichess-style win chance and accuracy, phase split |
| `book.py` | Book-move decision from masters explorer or local data |
| `fact_sheet.py` | Structured facts for the coach |
| `board_facts.py` | Board scans: tactics, structure, king safety and more |
| `chess_brain.py` | Deterministic simple-English coach note |
| `coach_principles.py` | Named chess principles for the prompt |
| `coach_guard.py` | Rejects unsafe or wrong model text |
| `coach_lang.py` | Text helpers for the coach |
| `label_reason.py` | Reason text for a move label |
| `opening_ideas.py` | Opening lesson text for book moves |
| `openings.py` | Local opening recognition and book continuations |
| `explorer.py` | Lichess masters and rated explorer clients and cache |
| `account_games.py` | Public Chess.com and Lichess profile and games |
| `lichess_online.py` | Lichess Board API session, seek, game streams |
| `ai_model.py` | Six API providers, key storage, model list and rewrite |
| `llm_explainer.py` | Optional local GGUF model with llama-cpp-python |
| `position_service.py` | FEN validation, PV to SAN, PGN tree parse/export |
| `database.py` | SQLite cache for coach explanations |

The frontend is a single-page app in `src/frontend/src/App.tsx` with separate
modules for the board, review panels, account search and OwnBoard.

## 5. Engine lifecycle and concurrency

- Stockfish is a singleton. `get_engine()` uses a lock and starts the engine
  lazily. If the process died, it stops the old handle and starts a new one.
- Path lookup order: `STOCKFISH_PATH`, bundled `stockfish.exe` (or
  `stockfish`), `stockfish.exe` next to `AyChess.exe`, then common install
  paths on Windows and Linux.
- The engine starts with 2 threads and a 128 MB hash table.
- A reader thread drains Stockfish stdout into a queue. UCI `info` lines are
  parsed into lines and scores. `bestmove` ends a search.
- `/api/analyze/stop` and `/api/ownboard/stop` set a cooperative stop flag on
  the engine so a search ends early.
- Each game review has a cancel event keyed by `reviewId`. The client can
  cancel one review without stopping other work, and a disconnected client
  also sets the cancel event in the streaming generator's `finally` block.
- Game review runs in a worker thread. Events go through a queue and are sent
  as newline-delimited JSON (NDJSON).
- Play Online runs one session object with background threads for the Lichess
  event stream, seek stream and active game stream. The frontend long-polls a
  snapshot endpoint.
- Analysis results in game review are cached in memory by
  `(FEN, depth, MultiPV)` with a maximum of 1024 entries.
- Explorer, account lookup and AI model lists have their own in-memory caches.

## 6. Frontend and backend flow

1. The frontend loads settings from `GET /api/settings` and saves changes with
   `PUT /api/settings` (and also keeps a copy in browser local storage).
2. Health checks call `GET /api/health` every 30 seconds.
3. Play vs computer asks `POST /api/analyze` for a best move at depth 15 with
   the chosen Elo. A late answer is ignored if the game position changed.
4. Game review sends the PGN to `POST /api/review-game`, reads progress events
   and builds the summary and move-by-move review from the final event.
5. Coach text for a move comes from the review payload's brain fields. If the
   user asks for an AI explanation, the frontend calls `POST /api/explain-move`.
6. OwnBoard calls `/api/ownboard/*` for opening lookup, FEN checks, explorer
   data, engine lines, and PGN parse/export.
7. Settings calls `/api/settings/lichess/*`, `/api/settings/ai-model/*` and
   `/api/database/*`.
8. Online play calls `/api/online/*`. Account search calls `/api/accounts/*`.

## 7. Packaging and static serving

`build/build_exe.py` does these steps:

1. Runs `npm run build` in `src/frontend`. Vite writes `dist/frontend`.
2. Copies the master logo and mark from `assets/branding` into
   `dist/frontend/branding`.
3. Builds `assets/aychess.ico` from the full logo with Pillow if available.
4. Runs PyInstaller on `src/native/launcher.py` with:
   - `--onefile --windowed --name=AyChess`,
   - frontend build, backend `app` folder and brand assets as data,
   - `stockfish.exe` if it exists in the project root,
   - `--collect-all llama_cpp` and a long list of hidden imports.
5. Copies the exe to `dist/AyChess.exe`.

The backend serves static files as follows:

- Frozen: `/assets`, `/pieces`, `/branding` from the bundled frontend folder.
- Development: same folders from `dist/frontend` or `src/frontend/public`.
- Unknown non-API paths return `index.html` (single-page app fallback).
- Unknown `/api/...` paths return 404 JSON.

## 8. Network use

| Feature | Destination |
| --- | --- |
| Stockfish | local process, UCI |
| Play Online | `lichess.org` Board API |
| Account search | `api.chess.com`, `lichess.org` |
| Opening explorer | `explorer.lichess.org` |
| Book moves in review | `explorer.lichess.org` masters |
| AI API explanation | Provider chosen by the user |
| Local AI model | No network; local GGUF file |

No telemetry or update service exists in v1.0.

## 9. Design choices

- **Backend owns truth.** Move labels, accuracy, book decisions, FEN checks
  and PGN export are decided by the backend, not the browser.
- **Deterministic base, optional AI.** Every reviewed move gets a correct
  deterministic note. AI text is extra and is validated before display.
- **Secrets stay in the backend.** API responses report only "connected" or
  "not connected" and a username. Keys and the Lichess token never go to the
  frontend.
- **Small local store.** One JSON file for settings, one DPAPI file for AI
  keys, one SQLite file for cached explanations.
- **Fresh port each launch.** This avoids stale windows and cache collisions.
