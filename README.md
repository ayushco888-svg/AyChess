# AyChess

[![CI](https://github.com/ayushco888-svg/AyChess/actions/workflows/ci.yml/badge.svg)](https://github.com/ayushco888-svg/AyChess/actions/workflows/ci.yml)

![AyChess logo](assets/branding/aychess-logo.png)

## You played a game. Now you want to understand it.

You know you made mistakes. You want to know **which** moves were wrong, **why** they were wrong, and **how** to play better next time. That is the whole reason you open an analysis board.

But good analysis is often locked behind a paywall. Some sites give you free engine analysis, but they do not give you move-by-move labels or AI explanations. There are many third-party apps that show engine lines for free, but the moment you want plain-language AI explanations, you must pay, and many of them put it behind a money-first subscription.

**AyChess is our answer to that.** The name says what it is: **"Ay" means Analysis** — the analysis you deserve, without opening your wallet. It is a full Windows desktop chess app that plays, analyses and reviews your games on your own computer. No account is required. No subscription. No locked features. Your games and your data stay with you.

You should not have to pay to learn from your own games. So we built a free, open source place to do it — and we are sharing it so that anyone can use it, inspect it and make it better.

## An open source project

AyChess is **free and open source** software, released under the [MIT License](LICENSE). You can read the code, change it, learn from it and share it. It is built in the open so that anyone can see how it works and help make it better.

**Want to help? Collaboration is welcome.** If you code, design, test, write docs or know chess well, your help is valuable. You can report a bug, suggest a feature, send a pull request, or just share the project with others. Open an issue or start a discussion in the [Issues](../../issues) tab to get started. Together we can make AyChess better for everyone.

## Screenshots

| Game review with move labels and accuracy | Play against Stockfish |
| --- | --- |
| ![Game review screen](assets/screenshots/game-review.png) | ![Play board with clock](assets/screenshots/play-game.png) |

| Analyse a PGN or FEN | OwnBoard study workspace |
| --- | --- |
| ![Analyse screen](assets/screenshots/analyse.png) | ![OwnBoard screen](assets/screenshots/ownboard.png) |

| Home screen | Settings and appearance |
| --- | --- |
| ![Home screen](assets/screenshots/home.png) | ![Settings screen](assets/screenshots/settings.png) |

## Download — Windows x64

> **Platform: Windows 10 or Windows 11, 64-bit (x64).** The app is a Windows x64 executable. It does not run on 32-bit Windows, macOS or Linux.

[![Download AyChess v1.0.0 for Windows x64](https://img.shields.io/badge/Download-AyChess%20v1.0.0%20(Windows%20x64)-2ea44f?style=for-the-badge&logo=windows&logoColor=white)](https://github.com/ayushco888-svg/AyChess/releases/latest)

**Download link:** [AyChess-v1.0.0.zip](https://github.com/ayushco888-svg/AyChess/releases/latest) — open the latest release and download the zip asset.

1. Open the [Releases page](https://github.com/ayushco888-svg/AyChess/releases).
2. Download `AyChess-v1.0.0.zip`.
3. Unzip it.
4. Run `dist/AyChess.exe`.

The zip already includes `stockfish.exe`, the built frontend, the full source code and all docs. You do not need to install Node.js, Python or Stockfish.

## Requirements before you install

Check these points before you run AyChess. You do not need to install Python, Node.js, Stockfish or any plugin.

| Item | Needed? | Details |
| --- | --- | --- |
| **Windows 10 or Windows 11, 64-bit (x64)** | Yes | The app is a Windows x64 program. It does not run on 32-bit Windows, macOS or Linux. |
| **Microsoft Edge WebView2 Runtime** | Yes | This runtime shows the AyChess window. It is already installed on almost all Windows 10 and Windows 11 computers. If AyChess does not open, install the Evergreen Bootstrapper from [Microsoft](https://go.microsoft.com/fwlink/p/?LinkId=2124703), then start AyChess again. |
| **Free disk space** | Yes | About 1 GB free. The zip is about 488 MB and you unzip it before you run it. |
| **Python, Node.js, Stockfish** | No | All of them are inside the zip. Do not install them to use the app. |
| **Browser plugins or extensions** | No | AyChess uses its own window. It needs no browser and no plugin. |
| **Internet** | Optional | Needed only for Play Online, public account search, opening explorer and API-based AI text. Playing, analysis and game review work offline. |
| **AI API key (one of six providers)** | Optional | Add your own key in **Settings -> AI explanation model -> Connect an API**. Without a key, the rule-based coach still works. |
| **Local GGUF model file (`.gguf`)** | Optional | If you want offline AI text, pick your own model file in **Settings -> AI explanation model -> Local -> Select model (.gguf)**. The model file is not in the zip. |
| **Lichess API token** | Optional | Needed only for Play Online and the Lichess rated explorer. Create a free token at `lichess.org/account/oauth/token` and add it in **Settings -> Lichess API**. |

Your settings, keys and tokens are saved only on your computer in `%APPDATA%\AyChess`. No key is inside the zip or the exe.

## Keys and AI: what you need to connect

AyChess works without any key. The built-in coach gives a rule-based note for every move. The items below are optional, and each one is added inside **Settings** in the app.

### 1. Lichess token (optional)

You need a free Lichess personal API token only for:

- **Play Online** (real games on Lichess), and
- **Lichess rated explorer** data in OwnBoard.

How to connect it:

1. Open `https://lichess.org/account/oauth/token`.
2. Create a token and select the `board:play` scope for Play Online (plus the read scopes if you want your Lichess games and the rated explorer).
3. In AyChess open **Settings -> Lichess API**, paste the token and press **Connect**.
4. Press **Reset token** to remove it.

The token is saved in `%APPDATA%\AyChess\settings.json` on your PC and is never shown again. It never goes to the frontend. Your account name appears only in the app.

### 2. AI explainer model (optional)

The AI text in move review comes from one of two choices. You pick one in **Settings -> AI explanation model**:

| Choice | What you need | How to set it up |
| --- | --- | --- |
| **Connect an API** | An API key from one provider and internet | Press **Connect an API**, choose a provider, paste your key and press **Connect**. The key is checked with the provider, saved encrypted, and then you pick a model from the provider's list (with search and All / Free / Paid filters). |
| **Local** | A `.gguf` model file that you download yourself, and about 3 GB of RAM for a 4B model | Press **Local**, then **Select model (.gguf)** and pick any `.gguf` file on your computer. AyChess saves only the file path. It does not scan folders and does not copy the model. Press **Clear** to remove it. |

Supported API providers and where to create a key:

| Provider | Where to get a key |
| --- | --- |
| Google Gemini | `aistudio.google.com/apikey` |
| Groq | `console.groq.com/keys` |
| OpenRouter | `openrouter.ai/keys` (AyChess offers the free models) |
| OpenAI | `platform.openai.com/api-keys` |
| Anthropic Claude | `console.anthropic.com/settings/keys` |
| DeepSeek | `platform.deepseek.com/api_keys` |

Good to know:

- **A new user needs no key from you.** Each user adds his own key or picks his own model file.
- API keys are encrypted with Windows DPAPI and saved in `%APPDATA%\AyChess\ai_keys.dat`. They are never shown again after saving. Use **Reset key** to remove one.
- A local model can be any `.gguf` file, for example `Qwen3.5-4B-Q4_K_M.gguf`. It is not included in the zip. You can also set `AYCHESS_MODEL_PATH` to a full `.gguf` file path; this overrides the file picked in Settings.
- AI text is checked against the board facts before it is shown. If no key or model is set, or the check fails, the app shows the built-in coach note instead.
- The Lichess token and the AI keys are separate. A Lichess token does not enable AI text, and an AI key does not enable Play Online.

## Honest status: a young project that is still growing

AyChess is a real working app, but it is version 1.0 and still growing. We tell you this openly, because trust matters more than hype.

- **Move-by-move review is in progress and needs more work.** The review works and labels moves. Exchange lines and board facts are now checked in more detail, but the move-by-move analysis is not yet as strong or as careful as we want it to be. Treat some labels and explanations with care.
- **AI explanations need refinement.** The coach now states capture exchanges with their real net result and checks the model text against the facts. Even so, AI-written text can still be weak or generic. The Stockfish engine numbers and best moves are reliable; the AI words are not final truth yet.
- **The core is usable today.** Playing, engine analysis, accuracy scoring, opening explorer, OwnBoard and the rule-based coach work. The AI layer is the part that needs the most love.

## Limitations

We want you to know what the app can and cannot do today.

| Area | Current limitation |
| --- | --- |
| **AI explanations** | Needs the most work. AI-written explanations in move-by-move review can still be poor or misleading. Without an API key or local model, the app falls back to simple rule-based text. |
| **Move-by-move review** | Still in progress. Labels, accuracy and wording are being refined and may change. Deep review of a full game takes time. |
| **Local AI model** | You must supply a GGUF model file. It is optional, heavy on memory and slow on some computers. |
| **Platform** | Windows 10/11 x64 only. No macOS, Linux or 32-bit build. |
| **Online play** | Uses the Lichess Board API, so only Rapid, Classical and Daily games are allowed for third-party apps. |
| **Internet** | The app is local-first. It needs the internet only for online play, account search, opening explorer and API-based AI explanations. |
| **Accounts and sync** | Local single-user app. No cloud sync or user accounts. Keys and tokens stay on your machine. |
| **Project maturity** | Version 1.0 with a small codebase and a young test suite. Features may still change. |

If you can help fix any of these, please jump in. That is exactly what open source is for.

## Features

- **Play** — play Stockfish at a chosen Elo limit, or play two-player on one board. Drag and drop, promotion choices, clocks, undo and move sounds are included.
- **Game Review** — analyse a full game. Each move gets one of ten labels (Brilliant, Great, Best, Excellent, Good, Book, Inaccuracy, Mistake, Miss, Blunder), a short explanation and a Lichess-style accuracy score. Moves that need a closer look are checked again at a deeper depth. Capture exchanges follow every legal recapture, so the note states the real net result (for example `Bxe5 dxe5 Nxe5` wins a pawn, not a knight).
- **Play Online** — connect a free Lichess account in Settings, then find an opponent on the Lichess Board API. Casual or rated, time controls, opponent rating range, draw and takeback offers, resign, abort and recent games.
- **Analyse** — paste a PGN or FEN to analyse a position, or search a public Chess.com or Lichess account and load its games.
- **OwnBoard** — a personal analysis board with a move tree, position editor, MultiPV engine lines, opening recognition, opening explorer and PGN import/export.
- **Coach** — plain-language explanations from a rule-based chess brain. It names the real piece, square and bishop colour, and it checks capture exchanges and blocked rays. A guard rejects model text that invents a move, a tactic or a net material win. For richer text you can connect one of six AI providers (Google Gemini, Groq, OpenRouter, OpenAI, Anthropic Claude, DeepSeek) or run a local GGUF model that you select in Settings (see [Configuration](#configuration)).
- **Local and private** — games, settings and keys stay on your machine in `%APPDATA%\AyChess`. API keys are encrypted with Windows DPAPI. The app talks only to localhost, except when you play online, use account lookup or explorer, or connect an AI provider.

## Documentation

- [Documentation index](docs/README.md) — start here.
- [User Guide](docs/user-guide.md) — install, play, analyse, settings and fixes.
- [Architecture](docs/architecture.md) — processes, startup, data flow and packaging.
- [Frontend](docs/frontend.md) — screens, board, clocks, sounds and local state.
- [Backend API](docs/backend-api.md) — all HTTP routes and payloads.
- [Engine and Game Review](docs/engine-review.md) — Stockfish, review pipeline, labels and accuracy.
- [Coach and AI](docs/coach-ai.md) — chess brain, exchange facts, local model, six API providers and cache.
- [Openings and Explorer](docs/openings-explorer.md) — opening data, book rules and explorer.
- [Online Play and Accounts](docs/online-accounts.md) — Lichess online play and public game search.
- [Data and Storage](docs/data-storage.md) — local files, keys and caches.
- [Development](docs/development.md) — source setup, build, tests and CI.

## Development setup

### Requirements

- Node.js 18 or newer
- Python 3.10 or newer
- Stockfish 19 binary (`stockfish.exe`) for engine features

### Run from source

```bash
# Frontend dependencies
cd src/frontend
npm install

# Backend dependencies
cd ../backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

# Terminal 1: frontend dev server (hot reload)
cd src/frontend
npm run dev

# Terminal 2: backend
cd src/backend
venv\Scripts\activate
python -m app.main
```

To run the app in a native window during development:

```bash
cd src/native
pip install pywebview
python launcher.py
```

### Build the executable

```bash
cd build
python build_exe.py
```

Output: `dist/AyChess.exe` and `dist/frontend/`. The exe bundles the frontend, the Python backend and Stockfish. The build needs Node.js, the backend virtual environment with `requirements.txt`, and `stockfish.exe` in the project root (or `STOCKFISH_PATH` set).

### Tests

```bash
pip install pytest pytest-asyncio
pytest tests/ -q
```

There are 12 test files with 161 tests. Some tests import backend modules. Install `src/backend/requirements.txt` first if a test reports a missing package.

## Configuration

Copy `.env.example` to `.env` for local development. The app reads these values:

| Variable | Purpose |
| --- | --- |
| `STOCKFISH_PATH` | Full path to `stockfish.exe`. Defaults to the project root or the bundled engine. |
| `HOST` / `PORT` | Local backend address. Defaults: `127.0.0.1` and `8000`. |
| `AYCHESS_MODEL_PATH` | Optional full path to a local GGUF coach model. It overrides the model picked in Settings. |
| `AYCHESS_GEMINI_MODEL` | Optional Gemini model name for AI explanations. |

AI API keys can be added in **Settings → AI explanation model → Connect an API**. Supported providers: Google Gemini, Groq, OpenRouter, OpenAI, Anthropic Claude and DeepSeek. The model list has a search box and All / Free / Paid filters. Keys are encrypted with Windows DPAPI and stored in `%APPDATA%\AyChess\ai_keys.dat`.

Keys and tokens are not stored in the repo or the exe. You add them in **Settings** inside the app. They are saved to `%APPDATA%\AyChess\settings.json`.

### Optional local coach model

Open **Settings → AI explanation model → Local** and press **Select model (.gguf)**. Pick any `.gguf` file on your computer. AyChess saves only the file path. It does not scan folders and does not copy the model. Press **Clear** to remove the saved path. If the file is moved or deleted, the app shows a missing-file warning. You can also set `AYCHESS_MODEL_PATH` to a full `.gguf` file path. Without a model, the app uses rule-based explanations.

## Project structure

```
AyChess/
├── assets/                 # App icon, branding and screenshots
├── build/                  # Build scripts (build_exe.py, brand assets)
├── docs/                   # Guides and design notes
├── src/
│   ├── backend/app/        # FastAPI backend
│   │   ├── main.py         # API endpoints and static serving
│   │   ├── data/           # Bundled openings database (CC0)
│   │   └── services/       # Stockfish, game review, accuracy, coach, explorer (21 modules)
│   ├── frontend/           # React + TypeScript + Vite
│   │   ├── public/         # Board pieces and icons
│   │   └── src/            # Components, hooks, OwnBoard
│   └── native/launcher.py  # Native window launcher (pywebview)
├── tests/                  # Pytest suite (12 files, 161 tests)
├── Model/                  # Stores selected_model_path.txt for the local model path
├── .github/workflows/ci.yml
├── .env.example
├── pyproject.toml
└── LICENSE
```

Built files are not committed: `dist/`, `stockfish.exe`, `node_modules/`, `venv/` and local models are ignored. The ready-to-run download is the zip in **Releases**.

## Architecture

```
Native window (WebView2 / pywebview)
        │  React frontend (ChessBoard, EnginePanel, OwnBoard, Review)
        │  HTTP + streaming JSON on 127.0.0.1
FastAPI backend (Python, 51 routes)
        │  /api/analyze  /api/review-game  /api/ownboard/*  /api/accuracy ...
        │  stdin/stdout (UCI protocol)
Stockfish engine (stockfish.exe)
```

## Contributing

AyChess is open source and built by its community. All kinds of help are welcome:

- **Report problems** — open an issue with steps to reproduce and what you expected.
- **Suggest ideas** — share a feature, a fix or an improvement.
- **Send code** — fork the repo, make a branch, and open a pull request.
- **Improve the review** — help make move-by-move labels and AI explanations better.
- **Improve docs** — fix a typo or explain a part of the app better.
- **Spread the word** — tell other players and developers about AyChess.

Read the [Development](docs/development.md) guide before you start. No contribution is too small. Let's build it together.

## License

MIT. See [LICENSE](LICENSE).

Third-party pieces and data keep their own credits: see `dist/frontend/pieces/CREDITS.txt` in the release zip and the notes in the source tree. The opening database comes from [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings) (CC0).
