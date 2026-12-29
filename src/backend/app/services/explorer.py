"""Lichess Opening Explorer client for OwnBoard.

Calls the official public explorer API (https://explorer.lichess.ovh):
  * /masters  - professional / master games
  * /lichess  - rated games from Lichess with rating, speed and date filters

Responses are normalised for the frontend, cached in-memory (TTL), and every
failure is reported as structured data instead of crashing the request so the
chessboard and Stockfish analysis keep working when Lichess is unreachable.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

EXPLORER_BASE = "https://explorer.lichess.org"
USER_AGENT = "AyChess/1.0 (local desktop chess analysis; uses the official explorer.lichess.ovh API)"
CACHE_MAX_ENTRIES = 512
CACHE_TTL_SECONDS = {"masters": 900.0, "lichess": 600.0}
MIN_REQUEST_INTERVAL = 0.25  # polite spacing between upstream calls
REQUEST_TIMEOUT = 8.0

# Lichess writes castling in Chess960 form (king takes the rook square).
# The app and chess.js use the standard form (king moves two squares).
_CASTLE_UCI = {
    "e1h1": "e1g1",  # White O-O
    "e1a1": "e1c1",  # White O-O-O
    "e8h8": "e8g8",  # Black O-O
    "e8a8": "e8c8",  # Black O-O-O
}

ALLOWED_RATINGS = (800, 1000, 1200, 1400, 1600, 1800, 2000, 2200, 2500)
ALLOWED_SPEEDS = ("ultraBullet", "bullet", "blitz", "rapid", "classical", "correspondence")


class ExplorerError(Exception):
    def __init__(self, message: str, status: Optional[int] = None, kind: str = "error"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.kind = kind


class _Cache:
    def __init__(self, max_entries: int = CACHE_MAX_ENTRIES):
        self._lock = threading.Lock()
        self._store: Dict[str, Tuple[float, Dict[str, Any]]] = {}
        self._max = max_entries

    def get(self, key: str) -> Optional[Dict[str, Any]]:
        now = time.time()
        with self._lock:
            item = self._store.get(key)
            if not item:
                return None
            expires_at, value = item
            if expires_at <= now:
                self._store.pop(key, None)
                return None
            return json.loads(json.dumps(value))

    def set(self, key: str, value: Dict[str, Any], ttl: float) -> None:
        with self._lock:
            if len(self._store) >= self._max and key not in self._store:
                # Drop the oldest (first inserted) entry.
                try:
                    oldest_key = next(iter(self._store))
                    self._store.pop(oldest_key, None)
                except StopIteration:
                    pass
            self._store[key] = (time.time() + ttl, json.loads(json.dumps(value)))

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


_cache = _Cache()
_pace_lock = threading.Lock()
_last_request_at = 0.0


def clear_cache() -> None:
    _cache.clear()


def _pace() -> None:
    """Keep upstream requests politely spaced (plus TTL caching)."""
    global _last_request_at
    with _pace_lock:
        now = time.monotonic()
        wait = MIN_REQUEST_INTERVAL - (now - _last_request_at)
        if wait > 0:
            time.sleep(wait)
            now = time.monotonic()
        _last_request_at = now


def _token_file() -> Path:
    base = os.environ.get("APPDATA")
    root = Path(base) / "AyChess" if base else Path.home() / ".aychess"
    return root / "settings.json"


def get_lichess_token() -> Optional[str]:
    """Find the Lichess API token: env var, then Settings, then token file."""
    token = os.environ.get("LICHESS_EXPLORER_TOKEN") or os.environ.get("LICHESS_API_TOKEN")
    if token and token.strip():
        return token.strip()
    path = _token_file()
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                saved = data.get("lichessToken")
                if isinstance(saved, str) and saved.strip():
                    return saved.strip()
    except Exception:
        pass
    try:
        token_path = path.with_name("lichess_token.txt")
        if token_path.exists():
            text = token_path.read_text(encoding="utf-8").strip()
            if text:
                return text
    except Exception:
        pass
    return None


def verify_lichess_token(token: str) -> str:
    """Check a Lichess API token with the account endpoint and return the username."""
    clean = (token or "").strip()
    if not clean:
        raise ExplorerError("Paste a Lichess API token first.", status=401, kind="unauthorized")
    request = urllib.request.Request(
        "https://lichess.org/api/account",
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Authorization": f"Bearer {clean}",
        },
        method="GET",
    )
    _pace()
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            body = response.read(1_000_000)
            data = json.loads(body.decode("utf-8"))
            username = data.get("username") if isinstance(data, dict) else None
            return str(username) if username else ""
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise ExplorerError(
                "This Lichess API token is not valid. Check the token and try again.",
                status=exc.code,
                kind="unauthorized",
            ) from exc
        if exc.code == 429:
            raise ExplorerError("Lichess rate limit reached (HTTP 429). Wait a moment and try again.", status=429, kind="rate_limited") from exc
        raise ExplorerError(f"Lichess answered HTTP {exc.code}. Try again later.", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ExplorerError("Could not reach Lichess. Check your internet connection and try again.", kind="network") from exc
    except TimeoutError as exc:
        raise ExplorerError("Lichess did not answer in time. Try again.", kind="timeout") from exc
    except (json.JSONDecodeError, ValueError) as exc:
        raise ExplorerError("Lichess returned an unreadable response.", kind="bad_response") from exc


def _http_get_json(url: str) -> Dict[str, Any]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    token = get_lichess_token()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers, method="GET")
    _pace()
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            status = getattr(response, "status", 200)
            body = response.read(4_000_000)
            if status != 200:
                raise ExplorerError(f"Lichess explorer answered HTTP {status}.", status=status)
            return json.loads(body.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        status = exc.code
        if status == 401:
            if token:
                message = (
                    "Lichess refused the saved API token (HTTP 401). Open Settings and press Reset token "
                    "to connect a new one, then try again."
                )
            else:
                message = (
                    "Lichess now needs a free Lichess account token for this explorer (HTTP 401). "
                    "Open Settings, connect a Lichess API token, then press Retry request."
                )
            raise ExplorerError(message, status=status, kind="unauthorized") from exc
        if status == 403:
            raise ExplorerError(
                "The Lichess explorer denied access (HTTP 403). Masters statistics and local analysis still work.",
                status=status,
                kind="unauthorized",
            ) from exc
        if status == 429:
            raise ExplorerError(
                "Lichess rate limit reached (HTTP 429). Wait a moment and try again - cached results are reused automatically.",
                status=status,
                kind="rate_limited",
            ) from exc
        if status == 404:
            raise ExplorerError("This position was not found in the Lichess explorer.", status=status, kind="not_found") from exc
        raise ExplorerError(f"Lichess explorer returned HTTP {status}.", status=status) from exc
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, TimeoutError) or "timed out" in str(reason).lower():
            raise ExplorerError("The Lichess explorer timed out. Check your connection or try again later.", kind="timeout") from exc
        raise ExplorerError(
            "Could not reach the Lichess explorer. Check your internet connection - local analysis still works.",
            kind="network",
        ) from exc
    except TimeoutError as exc:
        raise ExplorerError("The Lichess explorer timed out. Check your connection or try again later.", kind="timeout") from exc
    except json.JSONDecodeError as exc:
        raise ExplorerError("The Lichess explorer returned an unreadable response.", kind="bad_response") from exc


def _normalise(raw: Dict[str, Any], source: str, fen: str) -> Dict[str, Any]:
    raw_moves = raw.get("moves") if isinstance(raw.get("moves"), list) else []
    moves: List[Dict[str, Any]] = []
    for item in raw_moves:
        if not isinstance(item, dict):
            continue
        white = int(item.get("white") or 0)
        draws = int(item.get("draws") or 0)
        black = int(item.get("black") or 0)
        total = white + draws + black
        opening = item.get("opening") if isinstance(item.get("opening"), dict) else None
        uci = item.get("uci")
        if isinstance(uci, str):
            uci = _CASTLE_UCI.get(uci.lower(), uci)
        moves.append({
            "uci": uci,
            "san": item.get("san"),
            "white": white,
            "draws": draws,
            "black": black,
            "total": total,
            "averageRating": item.get("averageRating"),
            "opening": opening,
        })

    white_total = int(raw.get("white") or 0)
    draw_total = int(raw.get("draws") or 0)
    black_total = int(raw.get("black") or 0)
    if white_total + draw_total + black_total == 0 and moves:
        white_total = sum(m["white"] for m in moves)
        draw_total = sum(m["draws"] for m in moves)
        black_total = sum(m["black"] for m in moves)
    total_games = white_total + draw_total + black_total

    average_rating = raw.get("averageRating")
    if average_rating is None:
        rated_total = sum(m["total"] for m in moves if m["averageRating"] is not None)
        if rated_total > 0:
            weighted = sum(float(m["averageRating"]) * m["total"] for m in moves if m["averageRating"] is not None)
            average_rating = round(weighted / rated_total)

    opening = raw.get("opening") if isinstance(raw.get("opening"), dict) else None
    return {
        "available": True,
        "source": source,
        "fen": fen,
        "opening": opening,
        "white": white_total,
        "draws": draw_total,
        "black": black_total,
        "total": total_games,
        "averageRating": average_rating,
        "moves": moves,
        "cached": False,
    }


def _unavailable(source: str, fen: str, error: ExplorerError) -> Dict[str, Any]:
    return {
        "available": False,
        "source": source,
        "fen": fen,
        "opening": None,
        "white": 0,
        "draws": 0,
        "black": 0,
        "total": 0,
        "averageRating": None,
        "moves": [],
        "cached": False,
        "error": error.message,
        "errorKind": error.kind,
        "errorStatus": error.status,
    }


def _clamp_moves(moves: int) -> int:
    try:
        return max(1, min(50, int(moves)))
    except (TypeError, ValueError):
        return 12


def _year(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        year = int(value)
    except (TypeError, ValueError):
        return None
    if year < 1000 or year > 3000:
        return None
    return year


def _request(source: str, fen: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """Shared request / cache / error wrapper for both explorer sources."""
    query = {"fen": fen}
    for key, value in params.items():
        if value is not None and value != "":
            query[key] = value
    url = f"{EXPLORER_BASE}/{source}?{urllib.parse.urlencode(query)}"

    cached = _cache.get(url)
    if cached is not None:
        cached["cached"] = True
        return cached

    try:
        raw = _http_get_json(url)
        if not isinstance(raw, dict):
            raise ExplorerError("The Lichess explorer returned an unexpected response.", kind="bad_response")
        normalised = _normalise(raw, source, fen)
        _cache.set(url, normalised, CACHE_TTL_SECONDS.get(source, 600.0))
        return normalised
    except ExplorerError as exc:
        return _unavailable(source, fen, exc)


def masters_explorer(fen: str, moves: int = 12, since: Optional[int] = None, until: Optional[int] = None) -> Dict[str, Any]:
    params: Dict[str, Any] = {
        "moves": _clamp_moves(moves),
        "topGames": 0,
        "recentGames": 0,
    }
    since_year = _year(since)
    until_year = _year(until)
    if since_year is not None:
        params["since"] = since_year
    if until_year is not None:
        params["until"] = until_year
    return _request("masters", fen, params)


def lichess_explorer(
    fen: str,
    moves: int = 12,
    since: Optional[int] = None,
    until: Optional[int] = None,
    ratings: Optional[List[int]] = None,
    speeds: Optional[List[str]] = None,
) -> Dict[str, Any]:
    params: Dict[str, Any] = {
        "variant": "standard",
        "moves": _clamp_moves(moves),
        "topGames": 0,
        "recentGames": 0,
    }
    clean_ratings = sorted({int(r) for r in (ratings or []) if int(r) in ALLOWED_RATINGS})
    if clean_ratings:
        params["ratings"] = ",".join(str(r) for r in clean_ratings)
    clean_speeds = [s for s in (speeds or []) if s in ALLOWED_SPEEDS]
    if clean_speeds:
        params["speeds"] = ",".join(clean_speeds)
    since_year = _year(since)
    until_year = _year(until)
    if since_year is not None:
        params["since"] = f"{since_year:04d}-01"
    if until_year is not None:
        params["until"] = f"{until_year:04d}-12"
    return _request("lichess", fen, params)
