# Online Play and Accounts

This document covers two network features:

1. **Play Online:** real games on Lichess through the Lichess Board API.
2. **Search Account:** public Chess.com and Lichess game history for preview
   and analysis.

Source files:

- `src/backend/app/services/lichess_online.py`
- `src/backend/app/services/account_games.py`
- `src/backend/app/main.py` (routes)
- `src/frontend/src/App.tsx` (online state and screens)
- `src/frontend/src/components/AccountSearch.tsx`

## 1. Lichess token

Both Play Online and the Lichess rated explorer use a personal Lichess API
token.

How the user gets one:

1. Open `https://lichess.org/account/oauth/token`.
2. Create a personal API token.
3. Select the `board:play` scope for Play Online. Reading games and the rated
   explorer also need the related read scopes.
4. Paste the token in **Settings -> Lichess API** and press Connect.

Backend flow:

- `POST /api/settings/lichess/connect` calls Lichess `GET /api/account` with
  the token to verify it and read the username.
- On success the token and username are saved in
  `%APPDATA%\AyChess\settings.json`. The token is not encrypted (unlike AI API
  keys). It never goes to the frontend.
- The frontend sees only `lichessConnected`, `lichessUsername` and the result
  of the connect request.
- `GET /api/settings` re-checks the saved token against Lichess (4 s timeout)
  and updates the username when possible.
- Reset removes the token and username, removes the legacy
  `lichess_token.txt`, leaves any online session without resigning and clears
  the explorer cache.

## 2. Play Online architecture

`lichess_online.py` keeps one `OnlineSession` in the backend.

- Lichess base: `https://lichess.org`.
- The session keeps three background streams open as needed:
  1. **Event stream** (`GET /api/stream/event`) for incoming game start and
     game end events.
  2. **Seek stream** (`POST /api/board/seek`) for matchmaking.
  3. **Game stream** (`GET /api/board/game/stream/{gameId}`) for moves,
     clocks, offers and game state.
- The backend also checks `GET /api/account/playing` when needed.
- Each change updates a snapshot in memory and increments a sequence number
  (`seq`).
- The frontend long-polls `GET /api/online/session?since=<seq>&timeout=20`.
  The request waits until the sequence changes or the timeout ends (timeout
  clamped to 1-25 s). This gives near-instant updates without WebSockets.
- A new session replaces the old one. Leaving cancels seeks and streams.

### 2.1 Seeking a game

`POST /api/online/seek` with:

- `rated`: true or false,
- `time` and `increment` in minutes/seconds, or `days` for correspondence,
- `color`: `white`, `black` or `random`,
- `variant`: `standard` by default,
- `ratingRange`: optional `"min-max"` string.

The Lichess Board API allows Rapid, Classical and Daily (correspondence)
games for third-party apps. Bullet and Blitz are rejected by Lichess, so the
Play Online screen does not offer them.

`POST /api/online/seek/cancel` stops the current seek and sends
`DELETE /api/board/seek`.

### 2.2 During an online game

- **Moves:** `POST /api/online/game/{gameId}/move` with `{uci,
  offeringDraw}`. The backend sends the move to
  `/api/board/game/{gameId}/move/{uci}`. The frontend shows the move at once
  and reverts to the Lichess state if Lichess rejects it.
- **Actions:** `POST /api/online/game/{gameId}/action` with one of:
  - `resign` -> `resign`
  - `abort` -> `abort`
  - `draw-yes` -> `draw/yes`
  - `draw-no` -> `draw/no`
  - `takeback-yes` -> `takeback/yes`
  - `takeback-no` -> `takeback/no`
  - `claim-victory` -> `claim-victory`
  - `claim-draw` -> `claim-draw`
- **Offers:** the snapshot carries draw and takeback offers (`wdraw`,
  `bdraw`, `wtakeback`, `btakeback`) and the frontend shows Accept and
  Decline buttons.
- **Leave:** `POST /api/online/leave?resign=<bool>` ends the session. If
  `resign=true`, the active game is resigned first. If a seek or game is still
  running on startup or cancel, the backend may abort/resign as needed.
- **Game end reasons** include aborted, mate, resign, stalemate, timeout,
  draw and other Lichess status strings.

### 2.3 Online account overview

`GET /api/online/account` returns the connected Lichess username, title and
current rating per format (for example bullet, blitz, rapid, classical,
correspondence). The Play Online setup shows these ratings and the status
"Ready".

### 2.4 Recent games

The Play Online setup loads the last 10 games from the connected Lichess
account using the public account games endpoint
(`/api/accounts/games?platform=lichess&username=<name>&limit=10`). The user
can press Refresh to fetch a fresh list (`refresh=true`). Each row shows
players with ratings, result from the user's side, date, time class, time
control, rated/casual and opening when present.

### 2.5 Fair play

While an online game is running, engine help and analysis are turned off in
the UI. The note "Fair play: engine help is off while you play online" is
shown. Analysis tools return when the game ends. Online moves and clocks are
controlled by Lichess.

## 3. Account search (public games)

`account_games.py` reads public data only. It needs no login and no API key.

Platforms:

- `chesscom`
- `lichess`
- `normalize_platform()` accepts common variants and returns the canonical ID.

Endpoints used upstream:

- Chess.com:
  - `https://api.chess.com/pub/player/{name}`
  - `https://api.chess.com/pub/player/{name}/games/archives`
  - `https://api.chess.com/pub/player/{name}/games/{yyyy}/{mm}`
- Lichess:
  - `https://lichess.org/api/user/{name}`
  - `https://lichess.org/api/games/user/{name}` (streamed NDJSON)

Backend routes:

- `GET /api/accounts/profile?platform=...&username=...`
- `GET /api/accounts/games?platform=...&username=...&before=<ms>&limit=30&refresh=false`

Game listing:

- Newest first.
- `limit` default 30, maximum 100.
- `before` is an end-time cursor in milliseconds for the next page.
- Chess.com history is read from monthly archives, newest month first.
  Requests are batched (`CHESSCOM_BATCH_SIZE = 6`).
- Lichess games come from a streamed response and are normalised into the
  same shape.
- Each returned game includes players and ratings, result, time class, time
  control, rated flag, date/end time, opening, URL and PGN when present.

Network safety:

- Timeouts: 10 s profile, 15 s games.
- Two attempts for retryable statuses (`429`, `500`, `502`, `503`, `504`)
  with a delay based on the response.
- Maximum month body size 16 MB for Chess.com archives.
- Caches: profiles 600 s, game pages 300 s, page lists 120 s, maximum 200
  entries. `refresh=true` clears the cache for that account.
- Errors become `AccountError` with an HTTP status and a clear message
  (unknown player 404, bad platform 400, upstream/network failures).
- User agent: `AyChess/1.0 (local desktop chess analysis; public account
  history)`.
- Responses to the frontend use `Cache-Control: no-store`.

## 4. Frontend account search

`AccountSearch.tsx`:

- platform tabs for Chess.com and Lichess,
- username input with keyboard support,
- profile header,
- paginated game list with Load more,
- preview board with Back and Next stepping and move sounds,
- **Game Analysis** on any game, depth control, Stop Analysis,
- reopen previous analysis for the same game,
- error messages for unknown user, private/empty history and network failure.

Selected account games share the same review pipeline as PGN games. The
review result is kept in a separate slot (`accountReview`) so it does not
overwrite a PGN/FEN review.

## 5. Privacy and limits

- Account search reads public data only. It does not log in as the user.
- The Lichess token for Play Online is stored in `settings.json` on the local
  machine and is never sent to the frontend.
- Online play needs internet. Offline, seeking and moves fail with a network
  message, while local play and analysis still work.
- Lichess may rate-limit or reject requests. Error messages explain the
  failure and the user can retry.
