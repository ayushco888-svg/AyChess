"""Play Online with the Lichess Board API.

The token stays on the backend.  A single online session keeps the Lichess
event stream, seek stream and game stream open in background threads and
exposes a small snapshot that the frontend long-polls for instant updates.
"""
import copy
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.services.explorer import USER_AGENT, get_lichess_token

LICHESS_BASE = "https://lichess.org"
PlayerInfo = Dict[str, Any]
TERMINAL_STATUSES = {
    "aborted", "mate", "resign", "stalemate", "timeout", "draw",
    "outoftime", "cheat", "noStart", "unknownFinish", "variantEnd",
}
TOKEN_REJECTED_MESSAGE = (
    "Lichess rejected the saved token. Reset it in Settings → Lichess API and paste a new token."
)
TOKEN_SCOPE_MESSAGE = (
    "Your Lichess token cannot play online games. Create a token with the board:play scope in Settings → Lichess API."
)
ALLOWED_ACTIONS = {
    "resign": "resign",
    "abort": "abort",
    "draw-yes": "draw/yes",
    "draw-no": "draw/no",
    "takeback-yes": "takeback/yes",
    "takeback-no": "takeback/no",
    "claim-victory": "claim-victory",
    "claim-draw": "claim-draw",
}


class OnlineError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


def _headers(token: str, accept: str = "application/x-ndjson") -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": accept,
        "Authorization": f"Bearer {token}",
    }


def _flatten_message(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        for item in value:
            text = _flatten_message(item)
            if text:
                return text
    if isinstance(value, dict):
        for key in ("global", "error", "message", "detail"):
            if key in value:
                text = _flatten_message(value[key])
                if text:
                    return text
        for item in value.values():
            text = _flatten_message(item)
            if text:
                return text
    return ""


def _http_error_message(exc: urllib.error.HTTPError, fallback: str) -> str:
    try:
        raw = exc.read().decode("utf-8", "replace")
        data = json.loads(raw)
        text = _flatten_message(data)
        if text:
            return text
    except Exception:
        pass
    return fallback


def _request_json(method: str, path: str, token: str, form: Optional[Dict[str, str]] = None, timeout: float = 20.0) -> Dict[str, Any]:
    data = urllib.parse.urlencode(form).encode("utf-8") if form is not None else None
    request = urllib.request.Request(
        LICHESS_BASE + path,
        data=data,
        headers=_headers(token, "application/json"),
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(1_000_000).decode("utf-8", "replace").strip()
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        raise OnlineError(_http_error_message(exc, f"Lichess answered HTTP {exc.code}."), exc.code) from exc
    except urllib.error.URLError as exc:
        raise OnlineError("Could not reach Lichess. Check your internet connection and try again.") from exc
    except (TimeoutError, OSError) as exc:
        raise OnlineError("Lichess did not answer in time. Try again.") from exc
    except (json.JSONDecodeError, ValueError) as exc:
        raise OnlineError("Lichess returned an unreadable response.") from exc


def _settings_file() -> Path:
    base = os.environ.get("APPDATA")
    root = Path(base) / "AyChess" if base else Path.home() / ".aychess"
    return root / "settings.json"


def _saved_username() -> str:
    try:
        path = _settings_file()
        if not path.exists():
            return ""
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("lichessUsername"), str):
            return data["lichessUsername"].strip()
    except Exception:
        pass
    return ""


def _save_username(name: str) -> None:
    try:
        path = _settings_file()
        data: Dict[str, Any] = {}
        if path.exists():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        if data.get("lichessUsername") == name:
            return
        data["lichessUsername"] = name
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, path)
    except Exception:
        pass


def _account_username(token: str, timeout: float = 8.0) -> str:
    """Ask Lichess which account owns this token.  Returns '' when unknown."""
    try:
        data = _request_json("GET", "/api/account", token, timeout=timeout)
    except OnlineError:
        return ""
    name = data.get("username") if isinstance(data, dict) else ""
    if isinstance(name, str) and name.strip():
        return name.strip()
    return ""


def current_username(token: str = "", timeout: float = 8.0) -> str:
    """Username for the saved (or given) token, checked against the Lichess API."""
    clean = (token or "").strip() or (get_lichess_token() or "")
    if not clean:
        return ""
    name = _account_username(clean, timeout=timeout)
    if name:
        _save_username(name)
        return name
    return ""


def _resolve_username(token: str) -> str:
    name = _account_username(token, timeout=8.0)
    if name:
        _save_username(name)
        return name
    return _saved_username()


def _player_info(raw: Any) -> PlayerInfo:
    if not isinstance(raw, dict):
        return {"name": "?", "rating": None, "title": None}
    rating = raw.get("rating")
    title = raw.get("title")
    return {
        "name": str(raw.get("name") or raw.get("id") or "?"),
        "rating": int(rating) if isinstance(rating, (int, float)) and not isinstance(rating, bool) else None,
        "title": title if isinstance(title, str) else None,
    }


def _int_or_none(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    return None


def _game_state(raw: Any) -> Dict[str, Any]:
    data = raw if isinstance(raw, dict) else {}
    moves = data.get("moves")
    if isinstance(moves, list):
        moves = " ".join(str(item) for item in moves)
    if not isinstance(moves, str):
        moves = ""
    winner = data.get("winner")
    return {
        "moves": moves.strip(),
        "wtime": _int_or_none(data.get("wtime")),
        "btime": _int_or_none(data.get("btime")),
        "winc": _int_or_none(data.get("winc")),
        "binc": _int_or_none(data.get("binc")),
        "status": str(data.get("status") or "created"),
        "winner": winner if winner in ("white", "black") else None,
        "wdraw": bool(data.get("wdraw")),
        "bdraw": bool(data.get("bdraw")),
        "wtakeback": bool(data.get("wtakeback")),
        "btakeback": bool(data.get("btakeback")),
    }


class OnlineSession:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.cond = threading.Condition(self.lock)
        self.seq = 0
        self.generation = 0
        self.seeking = False
        self.matched = False
        self.error = ""
        self.username = ""
        self.game: Optional[Dict[str, Any]] = None
        self.seek_id: Optional[str] = None
        self.accept_starts = False
        self.game_id: Optional[str] = None
        self.event_response: Any = None
        self.seek_response: Any = None

    def snapshot(self) -> Dict[str, Any]:
        with self.lock:
            return {
                "seq": self.seq,
                "state": {
                    "seeking": self.seeking,
                    "matched": self.matched,
                    "error": self.error,
                    "username": self.username,
                    "game": copy.deepcopy(self.game),
                },
            }

    def _notify(self, gen: Optional[int] = None, **changes: Any) -> bool:
        with self.cond:
            if gen is not None and gen != self.generation:
                return False
            for key, value in changes.items():
                setattr(self, key, value)
            self.seq += 1
            self.cond.notify_all()
            return True

    @staticmethod
    def _close(response: Any) -> None:
        if response is not None:
            try:
                response.close()
            except Exception:
                pass

    def start_seek(self, token: str, username: str, options: Dict[str, Any]) -> None:
        with self.lock:
            self.generation += 1
            gen = self.generation
            old_event, old_seek = self.event_response, self.seek_response
            self.event_response = None
            self.seek_response = None
            self.seeking = True
            self.matched = False
            self.error = ""
            self.username = username or self.username
            self.game = None
            self.seek_id = None
            self.accept_starts = False
            self.game_id = None
            self.seq += 1
            self.cond.notify_all()
        self._close(old_event)
        self._close(old_seek)
        ready = threading.Event()
        threading.Thread(target=self._event_loop, args=(gen, token, ready), daemon=True).start()
        threading.Thread(target=self._seek_loop, args=(gen, token, options, ready), daemon=True).start()

    def cancel(self) -> None:
        with self.cond:
            self.generation += 1
            self.seeking = False
            self.matched = False
            self.error = ""
            self.accept_starts = False
            self.game_id = None
            self.seq += 1
            self.cond.notify_all()
            event_resp, seek_resp = self.event_response, self.seek_response
            self.event_response = None
            self.seek_response = None
        self._close(event_resp)
        self._close(seek_resp)

    def leave(self, token: Optional[str], resign: bool) -> None:
        with self.cond:
            game = copy.deepcopy(self.game)
            self.generation += 1
            self.seeking = False
            self.matched = False
            self.error = ""
            self.game = None
            self.game_id = None
            self.seek_id = None
            self.accept_starts = False
            self.seq += 1
            self.cond.notify_all()
            event_resp, seek_resp = self.event_response, self.seek_response
            self.event_response = None
            self.seek_response = None
        self._close(event_resp)
        self._close(seek_resp)
        if not token:
            return
        # Closing the seek stream cancels a real-time seek.  This also clears a
        # correspondence seek when Lichess accepts the delete call.
        try:
            _request_json("DELETE", "/api/board/seek", token, timeout=5.0)
        except OnlineError:
            pass
        if resign and game and isinstance(game.get("id"), str):
            state = game.get("state") or {}
            if state.get("status") not in TERMINAL_STATUSES:
                moves = [move for move in str(state.get("moves") or "").split() if move]
                first = "abort" if len(moves) < 2 else "resign"
                try:
                    _request_json("POST", f"/api/board/game/{urllib.parse.quote(game['id'], safe='')}/{first}", token, timeout=5.0)
                except OnlineError:
                    try:
                        _request_json("POST", f"/api/board/game/{urllib.parse.quote(game['id'], safe='')}/resign", token, timeout=5.0)
                    except OnlineError:
                        pass

    def _ongoing_game_ids(self, token: str) -> set:
        try:
            data = _request_json("GET", "/api/account/playing", token, timeout=8.0)
        except OnlineError:
            return set()
        raw = data.get("nowPlaying") if isinstance(data, dict) else None
        ids = set()
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict) and isinstance(item.get("gameId"), str):
                    ids.add(item["gameId"])
        return ids

    def _event_loop(self, gen: int, token: str, ready: threading.Event) -> None:
        first_connect = True
        # Games that already existed before this search must never be taken as
        # the game Lichess found for us when the stream reconnects.
        ignored_ids = self._ongoing_game_ids(token)
        while True:
            with self.lock:
                if gen != self.generation:
                    if first_connect:
                        ready.set()
                    return
            try:
                request = urllib.request.Request(
                    LICHESS_BASE + "/api/stream/event",
                    headers=_headers(token),
                    method="GET",
                )
                response = urllib.request.urlopen(request, timeout=30.0)
            except urllib.error.HTTPError as exc:
                if first_connect:
                    ready.set()
                    if exc.code == 401:
                        self._notify(gen, seeking=False, matched=False, error=TOKEN_REJECTED_MESSAGE)
                    elif exc.code == 403:
                        self._notify(gen, seeking=False, matched=False, error=TOKEN_SCOPE_MESSAGE)
                    else:
                        self._notify(gen, seeking=False, matched=False, error=_http_error_message(exc, f"Lichess answered HTTP {exc.code}."))
                    return
                with self.lock:
                    if gen != self.generation:
                        return
                time.sleep(1.0)
                continue
            except Exception as exc:
                if first_connect:
                    ready.set()
                    self._notify(gen, seeking=False, matched=False, error="Could not reach Lichess. Check your internet connection and try again.")
                    return
                with self.lock:
                    if gen != self.generation:
                        return
                time.sleep(1.0)
                continue
            with self.lock:
                if gen != self.generation:
                    self._close(response)
                    if first_connect:
                        ready.set()
                    return
                self.event_response = response
            first_connect = False
            # Seek starts only after this stream is open, so old games are ignored.
            ready.set()
            try:
                while True:
                    try:
                        raw = response.readline()
                    except (TimeoutError, OSError):
                        # Idle stream timeout: reconnect quietly below.
                        break
                    if not raw:
                        break
                    line = raw.decode("utf-8", "replace").strip()
                    if not line:
                        continue
                    try:
                        event = json.loads(line)
                    except Exception:
                        continue
                    if not isinstance(event, dict) or event.get("type") != "gameStart":
                        continue
                    game_info = event.get("game") if isinstance(event.get("game"), dict) else {}
                    game_id = event.get("gameId") or game_info.get("id")
                    if not isinstance(game_id, str) or not game_id or game_id in ignored_ids:
                        continue
                    with self.lock:
                        if gen != self.generation:
                            return
                        if not self.accept_starts or self.game_id:
                            continue
                        # Opponent found.  Keep seeking=True until the game data
                        # arrives, so the app keeps listening for the game.
                        self.game_id = game_id
                        self.matched = True
                        self.seq += 1
                        self.cond.notify_all()
                        seek_resp = self.seek_response
                        self.seek_response = None
                    self._close(seek_resp)
                    threading.Thread(target=self._game_loop, args=(gen, token, game_id), daemon=True).start()
            except Exception:
                pass
            finally:
                with self.lock:
                    if self.event_response is response:
                        self.event_response = None
                self._close(response)
            with self.lock:
                if gen != self.generation:
                    return
            time.sleep(0.5)

    def _seek_loop(self, gen: int, token: str, options: Dict[str, Any], ready: threading.Event) -> None:
        ready.wait(3.0)
        # Let the event stream drain games that already existed before this seek.
        time.sleep(0.4)
        with self.lock:
            if gen != self.generation:
                return
            self.accept_starts = True
        form: Dict[str, str] = {}
        if options.get("rated"):
            form["rated"] = "true"
        variant = options.get("variant") or "standard"
        if variant != "standard":
            form["variant"] = str(variant)
        color = options.get("color")
        if color in ("white", "black"):
            form["color"] = color
        rating_range = options.get("ratingRange")
        if isinstance(rating_range, str) and rating_range.strip():
            form["ratingRange"] = rating_range.strip()
        days = options.get("days")
        is_correspondence = bool(days)
        if is_correspondence:
            form["days"] = str(int(days))
        else:
            form["time"] = str(options.get("time"))
            form["increment"] = str(int(options.get("increment") or 0))
        request = urllib.request.Request(
            LICHESS_BASE + "/api/board/seek",
            data=urllib.parse.urlencode(form).encode("utf-8"),
            headers=_headers(token),
            method="POST",
        )
        try:
            # No read timeout: the seek stream must stay open until Lichess
            # finds an opponent or the seek is canceled.
            response = urllib.request.urlopen(request, timeout=None)
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                message = TOKEN_REJECTED_MESSAGE
            elif exc.code == 403:
                message = TOKEN_SCOPE_MESSAGE
            else:
                message = _http_error_message(exc, f"Lichess answered HTTP {exc.code}.")
            self._notify(gen, seeking=False, matched=False, error=message)
            return
        except Exception:
            self._notify(gen, seeking=False, matched=False, error="Could not reach Lichess. Check your internet connection and try again.")
            return
        with self.lock:
            if gen != self.generation:
                self._close(response)
                return
            self.seek_response = response
        try:
            while True:
                raw = response.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except Exception:
                    continue
                if isinstance(data, dict) and isinstance(data.get("id"), str):
                    with self.lock:
                        if gen == self.generation:
                            self.seek_id = data["id"]
        except Exception:
            pass
        finally:
            with self.lock:
                if self.seek_response is response:
                    self.seek_response = None
            self._close(response)
        if is_correspondence:
            # The seek stays in the lobby until someone accepts it.  The event
            # stream starts the game when that happens.
            return
        with self.lock:
            if gen != self.generation:
                return
            if self.game_id is not None:
                return
        deadline = time.monotonic() + 2.5
        while time.monotonic() < deadline:
            with self.lock:
                if gen != self.generation or self.game_id is not None or not self.seeking:
                    return
            time.sleep(0.1)
        self._notify(gen, seeking=False, matched=False, error="No opponent joined this seek. Change the settings and try again.")

    def _game_loop(self, gen: int, token: str, game_id: str) -> None:
        failures = 0
        url = LICHESS_BASE + f"/api/board/game/stream/{urllib.parse.quote(game_id, safe='')}"
        while True:
            with self.lock:
                if gen != self.generation:
                    return
                current = self.game
                if current and current.get("id") == game_id and (current.get("state") or {}).get("status") in TERMINAL_STATUSES:
                    return
            try:
                request = urllib.request.Request(url, headers=_headers(token), method="GET")
                response = urllib.request.urlopen(request, timeout=120.0)
            except urllib.error.HTTPError as exc:
                if exc.code == 401:
                    self._notify(gen, seeking=False, matched=False, error=TOKEN_REJECTED_MESSAGE)
                    return
                if exc.code == 403:
                    self._notify(gen, seeking=False, matched=False, error=TOKEN_SCOPE_MESSAGE)
                    return
                if exc.code == 404:
                    self._notify(gen, seeking=False, matched=False, error="Lichess could not find this game.")
                    return
                failures += 1
                if failures >= 4:
                    self._notify(gen, seeking=False, matched=False, error="Lost the connection to the Lichess game. Try again.")
                    return
                time.sleep(0.5 * failures)
                continue
            except Exception:
                failures += 1
                if failures >= 4:
                    self._notify(gen, seeking=False, matched=False, error="Could not connect to the Lichess game. Check your internet connection.")
                    return
                time.sleep(0.5 * failures)
                continue
            failures = 0
            with self.lock:
                if gen != self.generation:
                    self._close(response)
                    return
            try:
                while True:
                    raw = response.readline()
                    if not raw:
                        break
                    line = raw.decode("utf-8", "replace").strip()
                    if not line:
                        continue
                    try:
                        message = json.loads(line)
                    except Exception:
                        continue
                    if isinstance(message, dict):
                        self._handle_game_message(gen, game_id, message)
            except Exception:
                # A read timeout on an idle game (for example a daily game) is
                # normal.  Reconnect below and keep the session alive.
                pass
            finally:
                self._close(response)
            with self.lock:
                if gen != self.generation:
                    return
                current = self.game
                if current and current.get("id") == game_id and (current.get("state") or {}).get("status") in TERMINAL_STATUSES:
                    return
            time.sleep(0.4)

    def _handle_game_message(self, gen: int, game_id: str, message: Dict[str, Any]) -> None:
        mtype = message.get("type")
        with self.cond:
            if gen != self.generation:
                return
            if mtype == "gameFull":
                base: Dict[str, Any] = {
                    "id": str(message.get("id") or game_id),
                    "rated": bool(message.get("rated")),
                    "speed": str(message.get("speed") or ""),
                    "variant": str((message.get("variant") or {}).get("name") or (message.get("variant") or {}).get("key") or "Standard") if isinstance(message.get("variant"), dict) else "Standard",
                    "initialFen": str(message.get("initialFen") or "startpos"),
                    "clock": message.get("clock") if isinstance(message.get("clock"), dict) else {},
                    "white": _player_info(message.get("white")),
                    "black": _player_info(message.get("black")),
                    "state": _game_state(message.get("state")),
                }
                username = (self.username or "").strip().lower()
                white = str(base["white"].get("name") or "").lower()
                black = str(base["black"].get("name") or "").lower()
                if username and white == username:
                    base["color"] = "white"
                elif username and black == username:
                    base["color"] = "black"
                else:
                    base["color"] = "black" if white and not black else "white"
                self.game = base
                # The game data is ready: the search is over for the setup screen.
                self.seeking = False
                self.matched = False
            elif mtype == "gameState":
                if not self.game or self.game.get("id") != game_id:
                    return
                merged = dict(self.game.get("state") or {})
                merged.update(_game_state(message))
                updated = dict(self.game)
                updated["state"] = merged
                self.game = updated
            elif mtype == "opponentGone":
                if not self.game or self.game.get("id") != game_id:
                    return
                updated = dict(self.game)
                updated["opponentGone"] = bool(message.get("gone"))
                updated["claimWinInSeconds"] = message.get("claimWinInSeconds")
                self.game = updated
            else:
                return
            if ((self.game or {}).get("state") or {}).get("status") in TERMINAL_STATUSES:
                self.seeking = False
                self.matched = False
            self.seq += 1
            self.cond.notify_all()


_session = OnlineSession()


def _token_or_raise() -> str:
    token = get_lichess_token()
    if not token:
        raise OnlineError("Connect your Lichess account in Settings → Lichess API to play online.", 400)
    return token


def start_seek(options: Dict[str, Any]) -> Dict[str, Any]:
    token = _token_or_raise()
    rated = bool(options.get("rated"))
    variant = str(options.get("variant") or "standard").strip().lower() or "standard"
    if variant != "standard":
        raise OnlineError("Play Online supports standard chess only.", 400)
    color = str(options.get("color") or "random").strip().lower()
    if color not in ("white", "black", "random"):
        raise OnlineError("Choose White, Black or Random color.", 400)
    days = options.get("days")
    clean: Dict[str, Any] = {
        "rated": rated,
        "variant": variant,
        "color": color,
    }
    if days is not None:
        try:
            days_value = int(days)
        except (TypeError, ValueError):
            raise OnlineError("Choose a valid days per turn value.", 400)
        if days_value not in (1, 2, 3, 5, 7, 10, 14):
            raise OnlineError("Days per turn must be 1, 2, 3, 5, 7, 10 or 14.", 400)
        clean["days"] = days_value
    else:
        try:
            time_minutes = float(options.get("time"))
        except (TypeError, ValueError):
            raise OnlineError("Choose a time control first.", 400)
        increment = options.get("increment") or 0
        try:
            increment_value = int(round(float(increment)))
        except (TypeError, ValueError):
            raise OnlineError("Choose a valid increment.", 400)
        if time_minutes < 0 or time_minutes > 180:
            raise OnlineError("Initial time must be between 0 and 180 minutes.", 400)
        if increment_value < 0 or increment_value > 180:
            raise OnlineError("Increment must be between 0 and 180 seconds.", 400)
        if time_minutes <= 0 and increment_value <= 0:
            raise OnlineError("Choose a time control with time or increment.", 400)
        if time_minutes < 8 or time_minutes * 60 + 40 * increment_value < 480:
            raise OnlineError("Lichess Board API needs Rapid or slower time controls: 8 minutes or more, about 8+0 and up. Bullet and Blitz are not allowed for third-party apps.", 400)
        clean["time"] = round(time_minutes, 2)
        clean["increment"] = increment_value
    rating_range = options.get("ratingRange")
    if isinstance(rating_range, str) and rating_range.strip():
        parts = rating_range.strip().split("-")
        if len(parts) != 2:
            raise OnlineError("Rating range must look like 1500-1800.", 400)
        try:
            low, high = int(parts[0]), int(parts[1])
        except ValueError:
            raise OnlineError("Rating range must look like 1500-1800.", 400)
        if low < 600 or high > 3500 or low > high:
            raise OnlineError("Rating range must be between 600 and 3500.", 400)
        clean["ratingRange"] = f"{low}-{high}"
    username = _resolve_username(token)
    _session.start_seek(token, username, clean)
    return {"ok": True, "username": username}


def cancel_seek() -> Dict[str, Any]:
    token = get_lichess_token()
    _session.cancel()
    if token:
        try:
            _request_json("DELETE", "/api/board/seek", token, timeout=5.0)
        except OnlineError:
            pass
    return {"ok": True}


def wait_for_state(since: int, timeout: float = 20.0) -> Dict[str, Any]:
    session = _session
    with session.cond:
        if since == session.seq:
            session.cond.wait(timeout)
        return session.snapshot()


def _require_game(game_id: str) -> Dict[str, Any]:
    with _session.lock:
        game = _session.game
        if not game or game.get("id") != game_id:
            raise OnlineError("This online game is no longer active.", 409)
        return copy.deepcopy(game)


def make_move(game_id: str, uci: str, offering_draw: bool = False) -> Dict[str, Any]:
    token = _token_or_raise()
    clean = (uci or "").strip().lower()
    if len(clean) not in (4, 5) or clean[0] not in "abcdefgh" or clean[1] not in "12345678" or clean[2] not in "abcdefgh" or clean[3] not in "12345678":
        raise OnlineError("That move is not valid.", 400)
    if len(clean) == 5 and clean[4] not in "qrbn":
        raise OnlineError("That promotion is not valid.", 400)
    _require_game(game_id)
    path = f"/api/board/game/{urllib.parse.quote(game_id, safe='')}/move/{clean}"
    if offering_draw:
        path += "?offeringDraw=true"
    try:
        _request_json("POST", path, token, timeout=12.0)
    except OnlineError as exc:
        if exc.status in (400, 409):
            raise OnlineError(exc.message or "Lichess rejected that move.", 400) from exc
        raise
    return {"ok": True}


def game_action(game_id: str, action: str) -> Dict[str, Any]:
    token = _token_or_raise()
    endpoint = ALLOWED_ACTIONS.get(action)
    if not endpoint:
        raise OnlineError("That action is not available.", 400)
    _require_game(game_id)
    path = f"/api/board/game/{urllib.parse.quote(game_id, safe='')}/{endpoint}"
    try:
        _request_json("POST", path, token, timeout=12.0)
    except OnlineError as exc:
        if exc.status in (400, 409):
            raise OnlineError(exc.message or "Lichess could not do that action.", 400) from exc
        raise
    return {"ok": True}


def leave_online(resign: bool = False) -> Dict[str, Any]:
    token = get_lichess_token()
    _session.leave(token, resign)
    return {"ok": True}


def get_account_overview() -> Dict[str, Any]:
    """Return the connected Lichess username and current rating for each format."""
    token = _token_or_raise()
    try:
        data = _request_json("GET", "/api/account", token, timeout=10.0)
    except OnlineError as exc:
        if exc.status == 401:
            raise OnlineError("Lichess refused the saved token. Reconnect your account in Settings → Lichess API.", 401) from exc
        raise
    if not isinstance(data, dict):
        raise OnlineError("Lichess returned an unreadable account response.", 502)
    perfs = data.get("perfs") if isinstance(data.get("perfs"), dict) else {}
    ratings: Dict[str, Any] = {}
    for key in ("bullet", "blitz", "rapid", "classical", "correspondence"):
        raw = perfs.get(key) if isinstance(perfs.get(key), dict) else {}
        rating = raw.get("rating")
        games = raw.get("games")
        ratings[key] = {
            "rating": int(rating) if isinstance(rating, (int, float)) and not isinstance(rating, bool) else None,
            "games": int(games) if isinstance(games, (int, float)) and not isinstance(games, bool) else 0,
            "provisional": bool(raw.get("prov")),
        }
    name = str(data.get("username") or "").strip()
    if not name:
        name = _resolve_username(token)
    else:
        _save_username(name)
    return {
        "username": name,
        "title": data.get("title") if isinstance(data.get("title"), str) else None,
        "ratings": ratings,
    }
