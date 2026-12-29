# Backend API

Base URL in the packaged app: `http://127.0.0.1:<random port>`. In source
development: `http://127.0.0.1:8000` by default (`HOST` and `PORT` env vars).
The API is local only. CORS is open (`*`) for local development. All request
and response bodies are JSON unless marked as NDJSON.

The route definitions are in `src/backend/app/main.py`.

## 1. System and settings

| Method and path | Purpose |
| --- | --- |
| `GET /api/health` | Health check. Starts the engine if needed and returns `{status, service, stockfish: "connected" or "not_found", stockfish_path}`. |
| `GET /api/engine/status` | `{running, stockfish_path}`. |
| `GET /api/settings` | Return saved settings. Removes the token and adds `lichessConnected` and `lichessUsername`. If a token exists, the username is checked against Lichess (4 s timeout). |
| `PUT /api/settings` | Merge frontend settings into `settings.json`. The Lichess token and AI selection fields (`aiExplanationModel`, `aiApiProvider`, `aiApiModels`) cannot be changed here. Returns `{status: "ok"}`. |
| `POST /api/settings/lichess/connect` | Body `{token}`. Verifies the token with Lichess `/api/account`, saves the token and username, clears the explorer cache. Returns `{connected: true, username}`. 400 on a bad token. |
| `POST /api/settings/lichess/reset` | Remove the token and username, remove legacy `lichess_token.txt`, leave any online session without resigning, clear the explorer cache. Returns `{connected: false}`. |

## 2. Play Online (Lichess Board API)

| Method and path | Purpose |
| --- | --- |
| `POST /api/online/seek` | Start a seek. Body: `{rated: bool, time: minutes or null, increment: int, color: "white" or "black" or "random", variant: "standard", ratingRange: "min-max" or "", days: int or null}`. |
| `POST /api/online/seek/cancel` | Cancel the current seek. |
| `GET /api/online/session?since=<seq>&timeout=<seconds>` | Long-poll the session snapshot. `timeout` is clamped to 1-25 s. Returns `{seq, state}`. A new `seq` means the state changed. |
| `GET /api/online/account` | Connected Lichess username, title and ratings for each format. |
| `POST /api/online/game/{game_id}/move` | Body `{uci, offeringDraw: bool}`. Send a move to Lichess. |
| `POST /api/online/game/{game_id}/action` | Body `{action}`. Allowed: `resign`, `abort`, `draw-yes`, `draw-no`, `takeback-yes`, `takeback-no`, `claim-victory`, `claim-draw`. |
| `POST /api/online/leave?resign=<bool>` | End the current online session. Optionally resign the active game. |

Online errors use `OnlineError` with an HTTP status and a message. Examples:
no token, game not active, Lichess rejected the request.

## 3. AI explanation model

| Method and path | Purpose |
| --- | --- |
| `GET /api/settings/ai-model/status` | Selected pipeline (`local` or `api`), local model state (`none`, `ready` or `missing`), local model name and saved path, provider list with connected flags, active provider and model. Never returns keys. |
| `PUT /api/settings/ai-model` | Body `{model: "local" or "api"}`. Saves the choice. |
| `POST /api/settings/ai-model/api/connect` | Body `{provider, token}`. Verifies the key with the provider, saves it encrypted, selects `api` and this provider. |
| `POST /api/settings/ai-model/api/reset` | Body `{provider}`. Removes that provider's key and its saved model choice. Switches to another connected provider if needed. |
| `GET /api/settings/ai-model/api/models?provider=<id>` | List model IDs available to the saved key, plus the saved selection. |
| `PUT /api/settings/ai-model/api/model` | Body `{provider, model}`. Checks the model is in the provider list, saves it and selects `api`. |
| `PUT /api/settings/ai-model/api/select` | Body `{provider}`. Selects a connected provider. |
| `POST /api/settings/ai-model/gemini/connect` | Legacy alias for connecting Gemini. Body `{token}`. |
| `POST /api/settings/ai-model/gemini/reset` | Legacy alias for resetting Gemini. |

Local LLM endpoints:

| Method and path | Purpose |
| --- | --- |
| `GET /api/settings/llm/status` | `{enabled, available, model_path, model_name, loaded, local_state}` without loading the model. |
| `GET /api/settings/llm/models` | Selected model name, saved path and local state. AyChess does not scan folders, so the list has one name when the saved file exists. |
| `POST /api/settings/llm/refresh` | Re-check the saved `.gguf` path and apply it again. |
| `POST /api/settings/llm/browse` | Open the native Windows file picker (`.gguf` only). Body: none. Returns `{cancelled, ...status}`. Saves the chosen path. |
| `POST /api/settings/llm/clear` | Clear the saved local model path, delete `Model/selected_model_path.txt` and unload the model. |
| `POST /api/settings/llm/select` | Body `{model_path}` (or legacy `model_name` with a full `.gguf` path). Validate and save the path. 400 for a non-`.gguf` or missing file. |
| `POST /api/settings/llm/toggle` | Body `{enabled, model_name?, n_threads?, n_gpu_layers?}`. Enable or disable the local explainer. |
| `POST /api/settings/llm/unload` | Unload the local model from RAM. |

## 4. Position analysis and accuracy

### `POST /api/analyze`

Request:

```json
{
  "fen": "string",
  "depth": 15,
  "time_ms": null,
  "multipv": 1,
  "elo": null
}
```

Response:

```json
{
  "fen": "...",
  "best_move": "e2e4",
  "best_move_san": "e4",
  "evaluation_cp": 25,
  "evaluation_mate": null,
  "principal_variation": ["e2e4", "..."],
  "depth": 15,
  "time_ms": 120,
  "nodes": 123456,
  "all_lines": [
    {
      "depth": 15, "seldepth": 24, "time_ms": 120, "nodes": 123456,
      "nps": 1000000, "score_cp": 25, "score_mate": null,
      "pv": ["e2e4"], "multipv": 1
    }
  ],
  "side_to_move": "white",
  "evaluation_for_side": 25,
  "expected_points": 0.54
}
```

Notes:

- Mate score 0 is normalised to `null`.
- For a finished position with no best move, `evaluation_cp` is `null`.
- Scores from Stockfish are from the side-to-move view. `evaluation_for_side`
  is the score for the side to move.
- 503 if Stockfish is not available, 500 on analysis failure.

### `POST /api/analyze/stop`

Sets the engine stop flag so the current search returns early. Returns
`{stopped: true}` or `{stopped: false}`.

### `POST /api/accuracy`

Request:

```json
{
  "start_color": "white",
  "positions": [{"cp": 20, "mate": null}]
}
```

`cp` and `mate` are from White's point of view. Response:
`{white, black, moves, white_win_percent}` where `white` and `black` are
percentages or null, `moves` has one accuracy value per ply, and
`white_win_percent` has one win chance per position.

## 5. Coach explanation

### `POST /api/explain-move`

Body:

```json
{
  "item": { "fen": "...", "ply": 12, "san": "Nf3", "...": "review item fields" },
  "playerLevel": "intermediate",
  "enableLlm": true,
  "refresh": false
}
```

Flow:

1. Build a cache key: `aybot-v17|fen|ply|san|playerLevel|providerLabel`.
   `providerLabel` is `local` or `api:<provider>:<model>`.
2. If a cached explanation exists and `refresh` is false, return it.
3. Build a fresh fact sheet (including capture exchange facts such as
   `Bxe5 dxe5 Nxe5 ... wins a pawn`) and run the deterministic chess brain.
4. Use the chosen pipeline:
   - `api`: call the connected provider with the deep prompt. Validate the
     text with the coach guard. On failure, guard rejection or missing key,
     return the brain text with `apiError` instead (never fall back to the
     local model). Fallback text is not cached.
   - `local`: if the local model is enabled and loads, rewrite with it;
     otherwise return the brain text with `localError`. Fallback text is not
     cached.
5. Save AI text in SQLite and return:

```json
{
  "explanation": "...",
  "concepts": ["..."],
  "betterMove": "Nf3",
  "available": true,
  "llmEnabled": true,
  "model": "api:gemini:gemini-flash-latest",
  "pipeline": "api",
  "apiError": "",
  "localError": ""
}
```

`apiError` and `localError` are set only when the standard coach note is
shown instead of AI text. The frontend shows this note under the coach text.

Cached responses include the same fields with `available` and `llmEnabled`
reflecting the current local LLM state.

## 6. Database

| Method and path | Purpose |
| --- | --- |
| `GET /api/database/status` | `{path, sizeBytes, tables: {ai_explanations: count}}`. |
| `POST /api/database/clear-explanations` | Delete all cached explanations. Returns `{deleted}`. |
| `POST /api/database/reset` | Delete the SQLite file and its WAL/SHM files. Returns `{status: "ok"}`. |

## 7. Game review

### `POST /api/review-game`

Request: `{pgn, depth: 20, reviewId?}`. Depth is clamped to 1-99.

Response: `application/x-ndjson`. One JSON event per line.

| Event | Fields |
| --- | --- |
| `start` | `reviewId, totalPlies, whitePlies, blackPlies, totalMoves, totalPositions, depth, type` |
| `progress` | `phase: "analysing" or "verifying", position, totalPositions, moveCurrent, moveTotal, depth, type` plus message for verifying |
| `final` | Complete result: `reviewId, depth, totalPlies, items, accuracy, counts, phases, opening, integrity, ...` |
| `cancelled` | `type: "cancelled", reviewId` |
| `error` | `type: "error", message` |

Each review item includes `fen`, `san`, `uci`, `ply`, `moveNumber`, `side`,
`evaluation`, `whiteEvaluation`, `whiteMate`, `recommendedMove`, `label`,
`status`, `confidence`, `explanation`, `analysisDepth`, `accuracy` fields,
`evidence`, `evidenceAfter`, `bestLines`, `threat`, and brain fields
(`brainSummary`, `brainWhy`, `brainBetterMove`, `brainConcepts`,
`brainConfidence`, `brainVerified`). See
[Engine and Game Review](engine-review.md) for the pipeline.

### `POST /api/review-game/stop`

Body `{reviewId?}`. Cancels one review by ID, or all running reviews when no
ID is given. Returns `{stopped: bool}`.

## 8. Account search

| Method and path | Purpose |
| --- | --- |
| `GET /api/accounts/profile?platform=chesscom\|lichess&username=<name>` | Public profile: username, name, avatar, country, ratings, URLs. |
| `GET /api/accounts/games?platform=...&username=...&before=<ms>&limit=30&refresh=false` | One page of games, newest first. `limit` default 30, max 100. `before` is an end-time cursor. `refresh=true` clears the cache for that account. |

Responses use `Cache-Control: no-store`. Failures return a JSON `{detail}`
with the upstream or lookup HTTP status (for example 404 for an unknown
account, 400 for a bad platform, 502/503 for network problems).

## 9. OwnBoard API

| Method and path | Body | Purpose |
| --- | --- | --- |
| `GET /api/ownboard/opening/stats` | - | Local opening database stats. |
| `POST /api/ownboard/opening` | `{moves: [uci...], fen?}` | Deepest recognised opening and book continuations. |
| `POST /api/ownboard/validate` | `{fen}` | `{valid, fen, errors, ...}` from python-chess. |
| `POST /api/ownboard/explorer/masters` | `{fen, moves?, since?, until?}` | Masters statistics. |
| `POST /api/ownboard/explorer/lichess` | `{fen, moves?, since?, until?, ratings?, speeds?}` | Lichess rated statistics. |
| `POST /api/ownboard/explorer/clear-cache` | - | Clear explorer cache. |
| `POST /api/ownboard/analyze` | `{fen, depth?, time_ms?, multipv?}` | MultiPV analysis, best lines and threat arrow. |
| `POST /api/ownboard/stop` | - | Stop the current engine search. |
| `POST /api/ownboard/pgn/parse` | `{pgn}` | Parse PGN into a variation tree. |
| `POST /api/ownboard/pgn/export` | `{root, headers?}` | Build PGN from a variation tree. |

`/api/ownboard/analyze` details:

- FEN is validated; invalid FEN returns 400.
- Depth 1-99, default 18. MultiPV 1-5, default 3. Optional time in ms
  clamped to 50-60000.
- The engine is asked for at least 3 lines even if the user chose fewer.
  The response `lines` array contains the chosen MultiPV count, each with
  `multipv, depth, seldepth, nodes, score_cp, score_mate, pv, pv_san`.
- Returns `best_move`, `best_move_san`, `evaluation_cp`,
  `evaluation_mate`, `principal_variation`, `side_to_move`, `multipv`,
  `lines`, `bestLines` (top three arrows) and `threat` (one arrow).
- 503 if Stockfish is not available.

Explorer responses always include `available`, `source`, `fen`, `opening`,
`white`, `draws`, `black`, `total`, `averageRating`, `moves`, `cached`,
`error`, `errorKind` and `errorStatus`. Explorer failures return an
unavailable response instead of breaking the workspace.

PGN parse/export uses python-chess and preserves variations, comments and
NAGs. Empty or illegal PGN/FEN input returns 400 with a readable message.

## 10. Static files and single-page app

- `/assets`, `/pieces`, `/branding` serve built static files.
- Any other GET path returns `index.html` when the frontend build exists.
- Unknown `/api/...` paths return 404.

## 11. Error format

FastAPI errors use `{"detail": "..."}`. Common codes:

- 400: invalid FEN, PGN, provider, model, key or token.
- 404: unknown endpoint or missing account/game.
- 500: unexpected failure (message includes context).
- 503: Stockfish is not available.
