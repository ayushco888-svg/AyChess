# Development

This document explains how to run AyChess from source, build the Windows
executable, run checks, and understand project limits and credits.

## 1. Requirements

- Windows 10 or 11 for the packaged app (WebView2 Runtime).
- Node.js 18 or newer (tested with Node 20 in CI).
- Python 3.10 or newer (tested with Python 3.11 in CI).
- Stockfish 19 (`stockfish.exe`) in the project root, or set
  `STOCKFISH_PATH`.

Optional:

- A local GGUF model selected in Settings (any `.gguf` file) or the
  `AYCHESS_MODEL_PATH` variable.
- PyInstaller, pywebview and Pillow for building the exe.

## 2. Project structure

```text
AyChess/
  assets/                  App icon and branding masters
  build/                   build_exe.py, brand asset script, dataset export
  docs/                    This documentation set
  src/
    backend/
      app/
        main.py            FastAPI app and routes
        data/openings.tsv  Local opening database (CC0)
        services/          21 backend service modules
      requirements.txt
      venv/                Local virtual environment (ignored by git)
    frontend/
      public/              Pieces, branding, icons
      src/                 React app, components, hooks, OwnBoard
      package.json
      vite.config.ts
    native/launcher.py     pywebview window launcher
  tests/                   12 test files, 161 tests
  Model/                   Optional local model folder
  .env.example
  pyproject.toml
  .github/workflows/ci.yml
```

## 3. Run from source

### Frontend

```bash
cd src/frontend
npm install
npm run dev
```

Vite runs at `http://localhost:5173` and proxies `/api` to
`http://localhost:8000`. In dev, opening the Vite URL in a browser works for
frontend work. Some WebView2 behaviours (audio unlock, window) are best
checked in the native window.

### Backend

```bash
cd src/backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python -m app.main
```

The backend serves the API on `127.0.0.1:8000` by default (`HOST` and `PORT`
override it). In development it also serves the built `dist/frontend` when it
exists, or falls back to `src/frontend/public/index.html`.

Requirements (v1.0):

- fastapi 0.168.0
- uvicorn 0.56.0
- python-chess 1.999
- llama-cpp-python >= 0.3.46
- pydantic 2.14.4
- pydantic-settings 2.16.4
- python-dotenv 1.2.4
- pywebview 5.2

### Native window

```bash
cd src/native
python launcher.py
```

`launcher.py` needs the backend dependencies and pywebview. It picks a free
port, starts the backend thread and opens the Edge WebView2 window.

### Environment variables

Copy `.env.example` to `.env` for local development.

| Variable | Meaning |
| --- | --- |
| `STOCKFISH_PATH` | Full path to Stockfish. Checked first. |
| `HOST` | Backend bind address for `python -m app.main` (default `127.0.0.1`). |
| `PORT` | Backend port for `python -m app.main` (default `8000`). |
| `AYCHESS_MODEL_PATH` | Full path to a local GGUF coach model. |
| `AYCHESS_GEMINI_MODEL` | Gemini model ID (default `gemini-flash-latest`). |
| `LICHESS_EXPLORER_TOKEN` | Optional Lichess token for the explorer. |
| `LICHESS_API_TOKEN` | Alternate Lichess token variable. |

The launcher ignores `HOST`/`PORT` and chooses its own free port.

## 4. Build the executable

```bash
cd build
python build_exe.py
```

The script:

1. Runs `npm run build` in `src/frontend`, writing `dist/frontend`.
2. Copies master logo and mark to `dist/frontend/branding`.
3. Rebuilds `assets/aychess.ico` from the logo with Pillow if installed.
4. Runs PyInstaller one-file windowed build from `src/native/launcher.py`,
   bundling frontend, backend app, assets, Stockfish (if present) and
   `llama_cpp`.
5. Copies the result to `dist/AyChess.exe`.

Output:

- `dist/AyChess.exe`
- `dist/frontend/` (also copied into the bundle by PyInstaller)

The build needs Node.js, a backend virtual environment with requirements plus
`pyinstaller` and `pillow`, and `stockfish.exe` in the project root or
`STOCKFISH_PATH` set. The build is Windows-specific because of WebView2 and
the exe format.

### Release zip layout

The release zip (`AyChess-v1.0.0.zip`) is a run-ready copy:

```text
AyChess-v1.0.0/
  dist/AyChess.exe
  dist/frontend/
  stockfish.exe
  assets/
  build/
  docs/
  src/
  tests/
  Model/Readme.txt
  README.md
  LICENSE
  ...
  .github/workflows/ci.yml
```

It includes source for transparency and the built app for immediate use. It
does not include personal data, API keys, virtual environments,
`node_modules`, temporary files or logs.

## 5. Tests

The repository has 12 test files with 161 tests:

| File | Tests | Area |
| --- | --- | --- |
| `tests/test_book.py` | 3 | Book helper, castling UCI forms |
| `tests/test_chess_brain.py` | 13 | Deterministic brain notes |
| `tests/test_classification.py` | 38 | Move labels and rules |
| `tests/test_exchange_reasoning.py` | 4 | Multi-capture exchange facts, brain, prompt and guard |
| `tests/test_explain_quality.py` | 42 | Fact sheet, coach text and guard |
| `tests/test_explorer_castling.py` | 3 | Explorer castling UCI normalisation |
| `tests/test_fact_sheet.py` | 8 | Fact sheet contract |
| `tests/test_llm_model_lookup.py` | 6 | Local .gguf path selection and state |
| `tests/test_piece_and_ray_accuracy.py` | 12 | Piece identity, bishop colour, blocked rays |
| `tests/test_review_pipeline.py` | 15 | Review pipeline and integrity |
| `tests/test_richer_reasoning.py` | 10 | Move description, trend, king pressure, mobility, guard geometry |
| `tests/test_threat_arrow.py` | 7 | Threat arrow logic |

Run:

```bash
pip install pytest
pytest tests/ -q
```

Some tests import backend modules, so install `src/backend/requirements.txt`
first (or set `PYTHONPATH=src/backend` and install missing packages).

Frontend check:

```bash
cd src/frontend
npm run build
```

This runs TypeScript (`tsc -b`) and the Vite build.

## 6. CI

`.github/workflows/ci.yml` runs on pushes to `main` and `develop`, and pull
requests to `main`.

Jobs:

1. **frontend** - Node 20, `npm ci`, `npm run build`.
2. **backend** - Python 3.11, install requirements, `py_compile app/main.py`,
   import check for the engine service.
3. **lint** - Ruff and MyPy (best-effort; installed without project config).
4. **test** - pytest on `tests/`.
5. **build-windows** - on push to `main` after the other jobs pass: installs
   dependencies, builds frontend and exe, uploads `dist/AyChess.exe` as an
   artifact with 30-day retention.

Built files are not committed. `dist/`, `stockfish.exe`, `key`, `.env`,
`node_modules`, `venv` and caches are ignored by git.

## 7. Coding notes

- **Backend owns truth.** Labels, accuracy, book decisions, FEN validation
  and PGN export stay in Python. The frontend displays results.
- **One engine.** Stockfish is a singleton with a lock. Long operations must
  check cancellation and release the engine cleanly.
- **Coach safety.** New model text must pass `coach_guard`. The deterministic
  brain is the fallback and must not invent tactics.
- **No secrets in responses.** Never return tokens or keys to the frontend.
- **Cache keys.** If brain logic or prompts change, bump the `aybot-v17`
  prefix in `explain-move` so old cached notes are not reused.
- **Fresh port per launch.** The launcher binds `127.0.0.1:0`. Do not hard
  code port 8000 in frontend code; always use relative `/api/...` paths.
- **No personal name in files.** Keep repository files and docs free of
  personal paths and names.

## 8. Known limits

- Windows-focused packaging. Source can run on Linux for backend tests, but
  the exe and WebView2 window are Windows only.
- Stockfish 19 is required for engine features. Ratings below 1320 use extra
  weakening and are approximate.
- Local 4B model needs about 3 GB of RAM. The model is not shipped.
- Play Online supports only Rapid, Classical and Daily games because of
  Lichess Board API rules for third-party apps.
- Lichess rated explorer needs a user token. The masters explorer and local
  opening names work without one but still need internet for explorer data.
- Game review analyses the mainline only and can take time on long games.
- `AyChess.exe` is unsigned. Windows SmartScreen or antivirus may warn. Run
  it only if you trust the source, or build it yourself.
- Labels and ratings are heuristic and informational.

## 9. Credits and licences

- AyChess code: MIT (see `LICENSE`).
- Stockfish: GPLv3, separate executable. See the Stockfish project for source
  and licence details.
- Chess pieces: see `src/frontend/public/pieces/CREDITS.txt` and the cburnett
  `ATTRIBUTION.txt` and `GPL-2.0.txt`.
- Opening data: lichess-org/chess-openings, CC0.
- Lichess API and opening explorer, Chess.com public API.
- Python dependencies and npm packages keep their own licences.
