# Data and Storage

AyChess keeps user data outside the app folder, in the Windows user profile.
Nothing personal is stored in the repository or in the release zip.

## 1. App data folder

```text
%APPDATA%\AyChess\
  settings.json      app settings, Lichess token, AI model choice
  ai_keys.dat        AI provider API keys, encrypted with Windows DPAPI
  aychess.db         SQLite cache of coach explanations
  aychess.db-wal     SQLite write-ahead log (when open)
  aychess.db-shm     SQLite shared memory file (when open)
```

On a system without `APPDATA`, the fallback is `%USERPROFILE%/.aychess`.
The folder and files are created on demand.

Legacy files that may exist from older builds:

- `gemini_key.dat` - old Gemini key, read and migrated into `ai_keys.dat`,
  then removed when keys are saved.
- `lichess_token.txt` - old Lichess token file, removed by Reset token.

## 2. `settings.json`

One JSON object. It is written through `settings.tmp` and `os.replace` so a
crash does not leave half a file.

Contents:

| Key | Written by | Meaning |
| --- | --- | --- |
| `boardTheme` | Frontend | classic, tournament, blue, walnut or midnight |
| `pieceSet` | Frontend | cburnett, staunty, anarcandy, california, maestro or merida |
| `showCoordinates` | Frontend | show file and rank labels |
| `showLegalMoves` | Frontend | show legal move markers |
| `showLastMove` | Frontend | highlight last move |
| `pieceAnimation` | Frontend | landing animation |
| `soundEnabled` | Frontend | game sounds on or off |
| `soundVolume` | Frontend | 0 to 100 |
| `explanationMode` | Frontend | `stockfish` or `ai` |
| `lichessConnected` | Frontend copy | last known connection flag |
| `lichessUsername` | Backend | Lichess account name |
| `lichessToken` | Backend only | Lichess API token (plain text) |
| `aiExplanationModel` | Backend only | `local` or `api` |
| `aiApiProvider` | Backend | active API provider ID |
| `aiApiModels` | Backend | chosen model per provider ID |
| `llmModelPath` | Backend only | full path of the local `.gguf` model picked in Settings |
| `llmModelName` | Backend | file name of the local `.gguf` model |

Protection rules in `PUT /api/settings`:

- `lichessToken` and `lichessConnected` from the frontend are ignored.
- Existing `aiExplanationModel`, `aiApiProvider` and `aiApiModels` are
  preserved; only the AI settings endpoints change them.
- `GET /api/settings` removes `lichessToken` and returns only the connected
  flag and username.

## 3. `ai_keys.dat`

- One encrypted blob containing a JSON map `{providerId: apiKey}`.
- Encrypted with Windows DPAPI (`CryptProtectData`) tied to the current
  Windows user. Another Windows user cannot decrypt it.
- Encrypt/decrypt code is in `ai_model.py` using `ctypes` and `crypt32`.
- On non-Windows systems (development), the bytes are used unchanged.
- Written via `ai_keys.dat.tmp` then `os.replace`.
- When no keys remain, the key file and legacy Gemini key files are deleted.
- Keys are never included in API responses, logs or the frontend.

## 4. `aychess.db` (SQLite)

- One store for all features; currently it holds AI explanation cache entries.
- Enabled with `PRAGMA journal_mode=WAL`.
- Access is guarded by a process-level `threading.Lock`.
- Table `ai_explanations`:
  - `id` integer primary key
  - `cache_key` text unique
  - `explanation` text
  - `concepts` text (JSON list)
  - `better_move` text
  - `created_at` text default UTC now
- Cache key format:
  `aybot-v17|fen|ply|san|playerLevel|providerLabel`.
- Setting `refresh: true` in `/api/explain-move` skips the cache read and
  overwrites the row.
- Settings page can clear all rows or delete the database file (including
  `-wal` and `-shm`).

## 5. Browser local storage

The frontend origin changes each launch because the local port is random, so
browser storage is only a fast local copy. The source of truth is the backend
file.

| Key | Owner | Contents |
| --- | --- | --- |
| `aychess.settings.v1` | `utils/appSettings.ts` | All frontend settings listed above |
| `aychess.ownboard.v1` | `ownboard/useOwnBoard.ts` | OwnBoard tree, current node, headers and root FEN |

On startup `appSettings.ts` fetches `/api/settings` and applies the saved
values. If local storage is empty, the backend settings are applied. Saves
write local storage and send `PUT /api/settings`.

The OwnBoard tree stays in browser storage for the lifetime of the saved
origin. Export a PGN if you need a permanent copy.

## 6. In-memory caches

These clear when the app closes:

| Cache | Location | Limit / TTL |
| --- | --- | --- |
| Game review engine evidence | `game_review.py` | 1024 entries, key (FEN, depth, MultiPV) |
| Explorer responses | `explorer.py` | 512 entries; 900 s masters, 600 s Lichess |
| Account profiles | `account_games.py` | 200 entries, 600 s |
| Account game lists/pages | `account_games.py` | 300 s games, 120 s pages, 16 pages |
| AI model lists | `ai_model.py` | Per provider, cleared when key changes |

## 7. Stockfish and model files

- `stockfish.exe` is bundled in the exe and in the release zip root. It is
  not stored in app data.
- Local AI models are not bundled. Open Settings -> AI explanation model ->
  Local and press **Select model (.gguf)** to pick any `.gguf` file on the PC,
  or set `AYCHESS_MODEL_PATH`. AyChess does not scan folders and does not copy
  the model. It stores the path in `settings.json` and in
  `Model/selected_model_path.txt` next to the app (or in the project `Model`
  folder in development). Clear deletes the pointer file. The model file stays
  where the user put it and is loaded into RAM only when enabled. If the file
  is moved or deleted, the state becomes `missing` and the app shows a
  warning.

## 8. Reset and privacy

- **Reset settings** in Settings resets theme, pieces, board helpers and
  sound. It does not remove keys, Lichess token or database.
- **Reset token** removes the Lichess token and clears explorer cache.
- **Reset key** removes one AI provider key.
- **Clear cached AI explanations** empties the explanation table.
- **Reset database** deletes the SQLite file.
- To remove all saved data, close AyChess and delete `%APPDATA%\AyChess`.
- No analytics, telemetry or crash reporting exists in v1.0.
- Network requests go only to the services listed in
  [Architecture](architecture.md#8-network-use).
