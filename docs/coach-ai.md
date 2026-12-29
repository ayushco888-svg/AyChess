# Coach and AI

AyChess has a two-layer coach:

1. A deterministic chess brain that always works offline and writes correct
   simple-English notes from Stockfish facts and board facts.
2. An optional language model that rewrites the note in more natural text.
   It can be a local GGUF model or one of six API providers.

The model may change the words, but it may not change the chess. A guard
checks every model answer and falls back to the deterministic note when the
answer fails.

Source files: `fact_sheet.py`, `board_facts.py`, `chess_brain.py`,
`coach_principles.py`, `coach_lang.py`, `coach_guard.py`, `label_reason.py`,
`opening_ideas.py`, `llm_explainer.py`, `ai_model.py`, `database.py`, and the
`/api/explain-move` route in `main.py`.

## 1. Fact sheet

`fact_sheet.py` builds the only input that the brain and the model see. It is
made from data already produced by Stockfish and the classifier. It does not
add chess knowledge.

Identity fields:

- `ply`, `side`, `moveNumber`, `san`, `uci`, `fenBefore`, `fenAfter`

Classification fields:

- `label`, `status`, `confidence`, `analysisDepth`, `verified`

Evaluation fields (mover's point of view):

- `winPercentBefore`, `winPercentAfter`, `winPercentLoss`
- `centipawnLoss`
- `beforeCp`, `beforeMate`, `afterCp`, `afterMate`
- `whiteEvaluation`
- `terminalAfter` (`checkmate`, `stalemate`, `draw` or null)

Candidate fields:

- `bestMoveUci`, `bestMoveSan`, `playedBestMove`, `playedEngineRank`
- `candidateGapWinPercent`, `candidateGapCp`, `onlyEngineLine`

Move and context fields:

- `isCapture`, `givesCheck`
- `sacrifice` (`is_sacrifice`, `amount`, `moved_value`, `captured_value`)
- `openingBook`, `book` (source, count, share)
- `previousMoveLossWinPercent`
- opening name and variation from the game
- `playerLevel` (a setting, not an engine fact)

Exchange fields:

- `exchangeSequences` - capture exchanges available after the played move
  that include at least one recapture, with the line and the net material
  result (for example "Bxe5 dxe5 Nxe5 ... wins a pawn")
- `bestExchangeSequences` - up to one exchange line from the best move,
  stored so the coach can explain the missed idea

Engine line fields:

- `topLineUci`, `topLinePv` (first plies), `topLineCp`, `topLineMate`
- `secondLineUci`, `secondLineCp` for the next distinct candidate

Board map: pieces by side for the prompt (for example `Kg1`). The sheet also
includes reply information and board fingerprints used by the guard to check
that the model did not invent a move.

No raw PGN, clocks or player names go into the fact sheet.

## 2. Board facts layer

`board_facts.py` is the largest chess logic module (about 1,800 lines). It
uses python-chess only, not Stockfish, to scan the board and produce plain
facts with real squares and simple English text. It never raises; when a scan
is unsure, the fact is left out.

Tactics and patterns:

- fork
- pin and skewer
- discovered attack
- hanging pieces (with a static exchange check)
- back-rank check and back-rank mate patterns
- overloaded defender and stuck defenders
- decoy and attraction
- deflection (capture or attack a defender)
- trapped piece
- removal of the defender
- mate in one
- promotion threats
- tactical hits on a specific piece
- capture exchanges (`_see_capture_line` and `_exchange_sequences`): every
  legal recapture on the same square is followed to the end, so the fact
  states the net result (for example `Bxe5 dxe5 Nxe5` wins a pawn, not a
  knight)
- bishop square colour labels (light-squared / dark-squared bishop)
- blocked rays: only sliding pieces (bishop, rook, queen) can be blocked; a
  knight is never counted as a blocked piece

Position and strategy:

- concrete threats for both sides
- king safety (pawn shield, open files near the king, attackers)
- pawn structure (doubled, isolated, passed, holes/weak squares)
- piece activity and mobility
- development
- material balance
- best reply information

Text is written from the player's point of view: "your knight on g6" and
"the opponent's queen on b7". `coach_lang.plain()` can drop square names for
a more natural summary.

`board_facts.analyze(fen_before, played_uci, best_uci, opponent_reply_uci,
move_number)` returns the facts for one move.

## 3. Deterministic chess brain

`chess_brain.explain(fact_sheet)` turns the fact sheet into a short note in
AyBot's voice: calm, curious, analytical, slightly dry, simple English.

Rules from the module docstring and design:

- one or two short sentences, about 22 words at most,
- name the real thing on the board: piece, tactic, idea or opening,
- no engine jargon and no numeric evaluation unless needed,
- only claim a tactic when board facts prove it,
- use the player's level to choose what to include,
- if nothing specific applies, give a calm neutral positional note.

Priority order:

1. Terminal result (checkmate, stalemate, draw)
2. Brilliant or Great reason (sacrifice, only move)
3. Large loss: name the missed tactic or threat
4. Played best move: give the main idea
5. Check and king safety
6. Sacrifice and its goal
7. Opening book move: opening idea, not engine line
8. Evaluation trend when it changed a lot
9. Neutral positional note

Coach levels (stored in the fact sheet; the current UI sends
`intermediate`):

| Level | Elo band | Style |
| --- | --- | --- |
| beginner | 100-799 | Simple words, hanging pieces, basic tactics |
| novice | 800-1199 | Short sentences, name the blunder and better move |
| intermediate | 1200-1699 | Tactics and plans, short reasons |
| advanced | 1700-2499 | Positional ideas, pawn structure, king safety |
| grandmaster | 2500-3200 | Precise language, candidates, evaluation gaps |

The coach level is separate from the computer opponent's Stockfish Elo
setting.

Supporting modules:

- `coach_principles.py` maps facts to named human chess principles with a
  one-line lesson. The deep prompt receives the matching principles.
- `label_reason.py` builds the plain label reason and explanation text.
- `opening_ideas.py` gives a short opening lesson for book moves using the
  local opening database.
- `chess_brain` output fields: `concepts`, `summary`, `why`, `betterMove`,
  `confidence`, `verified`.

## 4. Coach text guard

`coach_guard.validate_coach_text(text, fact_sheet, brain_text, deep)` checks
model text before display. It rejects text when it:

- is too long for the mode,
- contains numbers or engine words that the coach style forbids,
- has no real chess content,
- names a piece on the wrong square or the wrong side (for example "your rook" when the player has no rook on any known board),
- mentions a move that is not in the facts,
- claims a mate or a tactic (fork, pin, skewer, sacrifice, promotion, castling) that the facts do not prove,
- claims that a piece is won outright when the proven exchange only wins a
  smaller net amount (for example "wins the knight" when the exchange wins a
  pawn),
- contradicts the deterministic facts.

When rejected or empty, the caller keeps the deterministic brain text. The
same brain text is also the immediate answer while a model is working or
when no model is available.

## 5. Explain-move flow (`POST /api/explain-move`)

1. Build a cache key:
   `aybot-v17|fen|ply|san|playerLevel|providerLabel`.
2. Check SQLite cache unless `refresh` is true.
3. Build a fresh fact sheet and run `chess_brain.explain`.
4. If the selected pipeline is `api`:
   - Load the active provider's key from the encrypted store.
   - Build the deep prompt with `build_prompt(fact, brain, player_level,
     deep=True)`.
   - Call the provider.
   - Validate the answer with the coach guard.
   - On success: cache and return the API text.
   - On failure, guard rejection or missing key: return the brain text with
     `apiError` and `pipeline: "api"`. Fallback text is not cached, so the
     next click can try the AI again. It never falls back to the local model.
5. If the selected pipeline is `local`:
   - If the local model is enabled and loads, rewrite the prompt and cache
     the result.
   - Otherwise return the brain text with `localError`. Fallback text is not
     cached.
6. Response fields: `explanation`, `concepts`, `betterMove`, `available`,
   `llmEnabled`, `model`, `pipeline`, and `apiError` or `localError` when
   the standard coach note is shown instead of AI text.

The frontend calls this endpoint only when the user asks for an AI
explanation in review (explanation mode `ai` and the "Get AI explanation"
button or the G key). The review item's stored brain fields are shown by
default.

## 6. Local model

`llm_explainer.py` uses `llama-cpp-python` to load a GGUF file from disk. It is
optional and disabled by default.

- The user picks one `.gguf` file in **Settings -> AI explanation model ->
  Local -> Select model (.gguf)**. The native Windows file picker shows only
  `.gguf` files. The file can be in any folder on the PC.
- AyChess does **not** scan folders and does not copy the model. It saves
  only the file path:
  - `%APPDATA%\AyChess\settings.json` keys `llmModelPath` and `llmModelName`,
  - the pointer file `Model/selected_model_path.txt` next to the app (or in
    the project `Model` folder in development).
- Local model state (`resolve_local_model_state()`):
  - `ready` - the saved path is an existing `.gguf` file,
  - `missing` - the saved path is empty on disk (file moved or deleted); the
    UI shows a warning and asks the user to select the file again or Clear,
  - `none` - no model is selected.
- Lookup order: `AYCHESS_MODEL_PATH` (full file path) first, then the saved
  path. A path without the `.gguf` extension is rejected.
- Clear removes the saved path from settings and deletes the pointer file,
  then unloads the model.
- The model is not bundled in the exe.
- Defaults: threads 4, context 2048, max tokens 400, temperature 0.3.
- Endpoints: `GET /api/settings/llm/status`, `GET /api/settings/llm/models`,
  `POST /api/settings/llm/refresh`, `POST /api/settings/llm/browse`,
  `POST /api/settings/llm/clear`, `POST /api/settings/llm/select`,
  `POST /api/settings/llm/toggle`, `POST /api/settings/llm/unload`.
- `POST /api/settings/llm/unload` frees memory.
- Prompts are built from the fact sheet, brain output, matched principles
  and player level. A "deep" prompt is used for API providers.

## 7. API providers

`ai_model.py` supports six providers in this order:

| Provider | ID | Console for keys | Auth / API style |
| --- | --- | --- | --- |
| Google Gemini | `gemini` | aistudio.google.com/apikey | `x-goog-api-key`, Gemini generateContent |
| Groq | `groq` | console.groq.com/keys | Bearer, OpenAI-compatible |
| OpenRouter | `openrouter` | openrouter.ai/keys | Bearer, OpenAI-compatible, free-model filter |
| OpenAI | `openai` | platform.openai.com/api-keys | Bearer, OpenAI-compatible |
| Anthropic Claude | `anthropic` | console.anthropic.com/settings/keys | `x-api-key` + `anthropic-version` |
| DeepSeek | `deepseek` | platform.deepseek.com/api_keys | Bearer, OpenAI-compatible |

Defaults:

- Gemini default model: `AYCHESS_GEMINI_MODEL` env var or
  `gemini-flash-latest`.
- Each provider has a `preferred` model order used when no model is chosen.
- OpenRouter only offers free models for this app (`free_only`).
- OpenAI requests use `max_completion_tokens`.
- Model lists are fetched live from the provider for the saved key. Common
  non-chat models are filtered out (embedding, audio, image, moderation,
  speech, rerank, search, codex and similar).
- The Settings model picker has a search box and All / Free / Paid filters.
  A model counts as Free when its name has `free` or the `:free` suffix. All
  Groq and Gemini models count as Free; on the other providers Free models
  follow the provider's free tier.

Connecting a key:

1. `POST /api/settings/ai-model/api/connect` with `{provider, token}`.
2. Backend verifies the key with the provider (a real API call).
3. On success the key is saved encrypted and the app selects `api` and that
   provider.
4. The UI then lists models for the provider and lets the user pick one.
   Choosing a model saves it per provider.

Errors are turned into clear messages: invalid key, no credit/quota, rate
limit, provider busy, model not found, network failure.

## 8. Key storage and privacy

- API keys are saved in `%APPDATA%\AyChess\ai_keys.dat`.
- The JSON map of provider keys is encrypted with Windows DPAPI
  (`CryptProtectData`), tied to the current Windows user. Non-Windows systems
  store the bytes unchanged (development only).
- The file is written through a temp file and `os.replace`.
- A legacy `gemini_key.dat` is read and migrated into the new file.
- Keys are never returned to the frontend or in status responses. The status
  reports only a `connected` flag per provider.
- Resetting a key deletes it and removes its saved model choice.
- The app never sends keys anywhere except the provider's own API host.

## 9. Explanation cache (SQLite)

`database.py` stores one file, `%APPDATA%\AyChess\aychess.db`, in WAL mode
with a thread lock.

Table `ai_explanations`:

| Column | Type | Meaning |
| --- | --- | --- |
| id | INTEGER | primary key, autoincrement |
| cache_key | TEXT | unique key from fen, ply, san, level and provider |
| explanation | TEXT | saved coach text |
| concepts | TEXT | JSON list of concept tags |
| better_move | TEXT | optional better move |
| created_at | TEXT | UTC timestamp |

- The cache key version prefix (`aybot-v17`) is bumped when the brain or
  prompt changes so old notes are not served.
- Upsert on conflict updates the row.
- Settings can show database path, size and row count, clear explanations, or
  reset the whole database file (including `-wal` and `-shm`).
- A cached explanation is reused only for the same provider label. Changing
  provider or model produces a new key.

## 10. Limits and notes

- The local 4B model needs about 3 GB of RAM and some loading time; on slow
  machines use a smaller GGUF or an API provider.
- API explanations need internet and a valid key with credit/quota.
- AI text is still checked against facts. It explains; it does not produce
  moves or evaluations.
- The deterministic note is always available, even with no key, no model and
  no internet.
