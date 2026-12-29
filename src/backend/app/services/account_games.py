"""Public Chess.com and Lichess account lookup and game history.

Uses only the official public read APIs (no login and no API key):
  * Chess.com  https://api.chess.com/pub/player/{name}
               https://api.chess.com/pub/player/{name}/games/archives
               https://api.chess.com/pub/player/{name}/games/{yyyy}/{mm}
  * Lichess    https://lichess.org/api/user/{name}
               https://lichess.org/api/games/user/{name}

Games are returned newest first.  History is read page by page: pass the
``before`` cursor (Unix seconds) from the previous response to get older games.

The client is tuned for slow or unstable connections:
  * gzip/deflate compression is requested to cut download size
  * transient network errors, timeouts, 429 and 5xx responses are retried
  * successful responses are cached (profiles, archives, monthly game files)
  * Chess.com months are fetched in small parallel batches and empty months
    newer than the cursor are skipped
  * Lichess NDJSON is streamed line by line and reading stops at the page size
"""
from __future__ import annotations

import gzip
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple

USER_AGENT = "AyChess/1.0 (local desktop chess analysis; public account history)"
PROFILE_TIMEOUT = 10.0
GAME_TIMEOUT = 15.0
MAX_ATTEMPTS = 2
DEFAULT_LIMIT = 30
MAX_LIMIT = 100
MAX_MONTH_BYTES = 16_000_000
CHESSCOM_BATCH_SIZE = 6

CACHE_TTL = 300.0
PROFILE_CACHE_TTL = 600.0
ARCHIVE_CACHE_TTL = 6 * 3600.0
MONTH_CACHE_TTL = 6 * 3600.0
CACHE_MAX_ENTRIES = 200

RETRY_STATUSES = {429, 500, 502, 503, 504}

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,40}$")
PROFILE_LINK_RE = re.compile(
    r"^https?://(?:www\.)?(?:lichess\.org/@/|chess\.com/(?:member|pub/player)/)",
    re.IGNORECASE,
)
ARCHIVE_MONTH_RE = re.compile(r"/games/(\d{4})/(\d{2})/?$")


class AccountError(Exception):
    """A user-facing account lookup failure."""

    def __init__(self, message: str, status: Optional[int] = None, kind: str = "error"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.kind = kind

    @property
    def http_status(self) -> int:
        if self.kind == "not_found":
            return 404
        if self.kind == "rate_limited":
            return 429
        if self.kind == "invalid":
            return 400
        return 502


_cache_lock = threading.Lock()
_cache: Dict[str, Tuple[float, Any]] = {}

# Small, short-lived cache for completed game pages (including PGNs).
_pages_lock = threading.Lock()
_pages: Dict[Tuple[str, str, Optional[int], int], Tuple[float, Dict[str, Any]]] = {}
PAGE_CACHE_TTL = 120.0
PAGE_CACHE_MAX = 16


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()
    with _pages_lock:
        _pages.clear()


def _page_get(key: Tuple[str, str, Optional[int], int]) -> Optional[Dict[str, Any]]:
    with _pages_lock:
        item = _pages.get(key)
        if not item:
            return None
        expires_at, value = item
        if expires_at <= time.time():
            _pages.pop(key, None)
            return None
        return value


def _page_set(key: Tuple[str, str, Optional[int], int], value: Dict[str, Any]) -> None:
    with _pages_lock:
        if len(_pages) >= PAGE_CACHE_MAX and key not in _pages:
            try:
                _pages.pop(next(iter(_pages)))
            except StopIteration:
                pass
        _pages[key] = (time.time() + PAGE_CACHE_TTL, value)


def _cache_get(key: str) -> Any:
    with _cache_lock:
        item = _cache.get(key)
        if not item:
            return None
        expires_at, value = item
        if expires_at <= time.time():
            _cache.pop(key, None)
            return None
        return value


def _cache_set(key: str, value: Any, ttl: float = CACHE_TTL) -> None:
    with _cache_lock:
        if len(_cache) >= CACHE_MAX_ENTRIES and key not in _cache:
            try:
                _cache.pop(next(iter(_cache)))
            except StopIteration:
                pass
        _cache[key] = (time.time() + ttl, value)


def normalize_platform(platform: str) -> str:
    value = (platform or "").strip().lower()
    if value in ("chess.com", "chesscom", "chess_com"):
        return "chess.com"
    if value in ("lichess", "lichess.org"):
        return "lichess"
    raise AccountError("Choose Chess.com or Lichess.", kind="invalid")


def clean_username(username: str) -> str:
    raw = (username or "").strip()
    if not raw:
        raise AccountError("Type an account name first.", kind="invalid")
    raw = PROFILE_LINK_RE.sub("", raw).strip("/@ ")
    if not USERNAME_RE.match(raw):
        raise AccountError(
            "That account name is not valid. Use letters, numbers, '-' and '_' only.",
            kind="invalid",
        )
    return raw


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------

def _request_once(url: str, accept: str, timeout: float) -> Any:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": accept,
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive",
        },
        method="GET",
    )
    return urllib.request.urlopen(request, timeout=timeout)


def _network_error(label: str, exc: BaseException) -> AccountError:
    reason = getattr(exc, "reason", exc)
    text = str(reason).lower()
    if isinstance(reason, TimeoutError) or isinstance(exc, TimeoutError) or "timed out" in text or "timeout" in text:
        return AccountError(
            f"{label} did not answer in time. Check your connection and try again.",
            kind="timeout",
        )
    return AccountError(
        f"Could not reach {label}. Check your internet connection and try again.",
        kind="network",
    )


def _http_retry_delay(
    exc: urllib.error.HTTPError, attempt: int, attempts: int, not_found: str, label: str
) -> Optional[float]:
    """Return seconds to wait before a retry, or raise a final AccountError."""
    code = exc.code
    if code == 404:
        raise AccountError(not_found, status=code, kind="not_found")
    if code == 429:
        if attempt < attempts - 1:
            retry_after = None
            try:
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
            except Exception:
                retry_after = None
            try:
                delay = float(retry_after)
            except (TypeError, ValueError):
                delay = 0.6 * (attempt + 1)
            return max(0.2, min(3.0, delay))
        raise AccountError(
            f"{label} rate limit reached. Wait a moment and try again.",
            status=code,
            kind="rate_limited",
        )
    if code in RETRY_STATUSES and attempt < attempts - 1:
        return 0.5 * (attempt + 1)
    raise AccountError(f"{label} answered HTTP {code}.", status=code)


def _decode_body(raw: bytes, encoding: str) -> bytes:
    encoding = (encoding or "").lower()
    if "gzip" in encoding:
        return gzip.decompress(raw)
    if "deflate" in encoding:
        try:
            return zlib.decompress(raw)
        except zlib.error:
            return zlib.decompress(raw, -zlib.MAX_WBITS)
    return raw


def _fetch(
    url: str,
    accept: str,
    not_found: str,
    platform_label: str,
    timeout: float = GAME_TIMEOUT,
    attempts: int = MAX_ATTEMPTS,
    max_bytes: int = MAX_MONTH_BYTES,
) -> bytes:
    last_error: Optional[BaseException] = None
    for attempt in range(attempts):
        try:
            with _request_once(url, accept, timeout) as response:
                try:
                    status = getattr(response, "status", 200)
                    if status != 200:
                        raise AccountError(f"{platform_label} answered HTTP {status}.", status=status)
                    raw = response.read(max_bytes)
                    encoding = response.headers.get("Content-Encoding", "") if response.headers else ""
                    body = _decode_body(raw, encoding)
                except Exception:
                    # Closing the response inside the outer context keeps retries clean.
                    raise
            return body
        except AccountError:
            raise
        except urllib.error.HTTPError as exc:
            delay = _http_retry_delay(exc, attempt, attempts, not_found, platform_label)
            if delay is not None:
                time.sleep(delay)
                continue
        except Exception as exc:  # timeout, reset, TLS drop, truncated gzip, ...
            if isinstance(exc, urllib.error.URLError) or isinstance(
                exc, (TimeoutError, OSError, EOFError, zlib.error, gzip.BadGzipFile)
            ):
                last_error = exc
                if attempt < attempts - 1:
                    time.sleep(0.4 * (attempt + 1))
                    continue
                raise _network_error(platform_label, exc) from exc
            raise AccountError(f"{platform_label} returned an unreadable response.", kind="bad_response") from exc
    if last_error is not None:
        raise _network_error(platform_label, last_error)
    raise AccountError(f"Could not reach {platform_label}. Check your internet connection and try again.", kind="network")


def _get_json(
    url: str,
    not_found: str,
    platform_label: str,
    timeout: float = GAME_TIMEOUT,
    attempts: int = MAX_ATTEMPTS,
) -> Any:
    body = _fetch(url, "application/json", not_found, platform_label, timeout=timeout, attempts=attempts)
    try:
        return json.loads(body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise AccountError(
            f"{platform_label} returned an unreadable response.", kind="bad_response"
        ) from exc


def get_profile(platform: str, username: str) -> Dict[str, Any]:
    """Look up one public account by name."""
    site = normalize_platform(platform)
    name = clean_username(username)
    key = f"profile:{site}:{name.lower()}"
    cached = _cache_get(key)
    if isinstance(cached, dict):
        return dict(cached)

    if site == "chess.com":
        label = "Chess.com"
        url = f"https://api.chess.com/pub/player/{urllib.parse.quote(name.lower())}"
        data = _get_json(
            url,
            f'No Chess.com account named "{name}" was found.',
            label,
            timeout=PROFILE_TIMEOUT,
        )
        if not isinstance(data, dict):
            raise AccountError("Chess.com returned an unexpected response.", kind="bad_response")
        account = data.get("username") or name
        result = {
            "platform": "chess.com",
            "username": account,
            "displayName": data.get("name") or account,
            "avatar": data.get("avatar") or None,
            "url": data.get("url") or f"https://www.chess.com/member/{account}",
            "title": data.get("title") or None,
            "joined": data.get("joined") or None,
            "totalGames": None,
        }
        _cache_set(key, result, PROFILE_CACHE_TTL)
        return dict(result)

    label = "Lichess"
    url = f"https://lichess.org/api/user/{urllib.parse.quote(name)}"
    data = _get_json(
        url,
        f'No Lichess account named "{name}" was found.',
        label,
        timeout=PROFILE_TIMEOUT,
    )
    if not isinstance(data, dict):
        raise AccountError("Lichess returned an unexpected response.", kind="bad_response")
    account = data.get("username") or name
    profile = data.get("profile") if isinstance(data.get("profile"), dict) else {}
    count = data.get("count") if isinstance(data.get("count"), dict) else {}
    created_ms = data.get("createdAt")
    joined = int(created_ms // 1000) if isinstance(created_ms, (int, float)) else None
    result = {
        "platform": "lichess",
        "username": account,
        "displayName": profile.get("realName") or account,
        "avatar": None,
        "url": data.get("url") or f"https://lichess.org/@{account}",
        "title": data.get("title") or None,
        "joined": joined,
        "totalGames": count.get("all"),
    }
    _cache_set(key, result, PROFILE_CACHE_TTL)
    return dict(result)


# ---------------------------------------------------------------------------
# Chess.com
# ---------------------------------------------------------------------------

def _result_for_chesscom(white: Dict[str, Any], black: Dict[str, Any]) -> str:
    if (white.get("result") or "") == "win":
        return "1-0"
    if (black.get("result") or "") == "win":
        return "0-1"
    return "1/2-1/2"


def _normalize_chesscom(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    pgn = raw.get("pgn") or ""
    if not pgn:
        return None
    white = raw.get("white") if isinstance(raw.get("white"), dict) else {}
    black = raw.get("black") if isinstance(raw.get("black"), dict) else {}
    opening = None
    eco = raw.get("eco")
    if isinstance(eco, dict):
        opening = eco.get("name")
    elif isinstance(eco, str) and "/openings/" in eco:
        opening = eco.rsplit("/", 1)[-1].replace("-", " ")
    if not opening:
        match = re.search(r'\[ECOUrl "https?://[^"]*/openings/([^"]+)"\]', pgn)
        if match:
            opening = match.group(1).replace("-", " ")
    end_time = raw.get("end_time")
    return {
        "id": str(raw.get("uuid") or raw.get("url") or ""),
        "platform": "chess.com",
        "url": raw.get("url") or "",
        "pgn": pgn,
        "endTime": int(end_time) if isinstance(end_time, (int, float)) else 0,
        "timeClass": raw.get("time_class") or "chess",
        "timeControl": str(raw.get("time_control") or ""),
        "rated": bool(raw.get("rated")),
        "result": _result_for_chesscom(white, black),
        "white": {
            "name": white.get("username") or "White",
            "rating": white.get("rating"),
            "result": white.get("result"),
        },
        "black": {
            "name": black.get("username") or "Black",
            "rating": black.get("rating"),
            "result": black.get("result"),
        },
        "opening": opening,
    }


def _chesscom_archives(username: str) -> List[str]:
    key = f"chesscom:archives:{username.lower()}"
    cached = _cache_get(key)
    if isinstance(cached, list):
        return cached
    data = _get_json(
        f"https://api.chess.com/pub/player/{urllib.parse.quote(username.lower())}/games/archives",
        f'No Chess.com account named "{username}" was found.',
        "Chess.com",
    )
    archives = data.get("archives") if isinstance(data, dict) else None
    result = sorted(item for item in (archives or []) if isinstance(item, str))
    _cache_set(key, result, ARCHIVE_CACHE_TTL)
    return result


def _chesscom_month(url: str) -> List[Dict[str, Any]]:
    key = f"chesscom:month:{url}"
    cached = _cache_get(key)
    if isinstance(cached, list):
        return cached
    data = _get_json(url, "No Chess.com game archive was found for this month.", "Chess.com")
    games = data.get("games") if isinstance(data, dict) else None
    result = [item for item in (games or []) if isinstance(item, dict)]
    _cache_set(key, result, MONTH_CACHE_TTL)
    return result


def _chesscom_month_safe(url: str) -> Tuple[str, Optional[List[Dict[str, Any]]], Optional[AccountError]]:
    try:
        return url, _chesscom_month(url), None
    except AccountError as exc:
        return url, None, exc


def _archives_before(archives: List[str], before: Optional[int]) -> List[str]:
    """Keep archives that can hold games older than the cursor, newest last."""
    if before is None:
        return archives
    try:
        cursor = time.gmtime(max(0, int(before)))
    except (OverflowError, OSError, ValueError):
        return archives
    limit_month = (cursor.tm_year, cursor.tm_mon)
    selected: List[str] = []
    for url in archives:
        match = ARCHIVE_MONTH_RE.search(url)
        if not match:
            selected.append(url)
            continue
        if (int(match.group(1)), int(match.group(2))) <= limit_month:
            selected.append(url)
    return selected


def _chesscom_games(
    username: str, before: Optional[int], limit: int
) -> Dict[str, Any]:
    archives = _chesscom_archives(username)
    ordered = list(reversed(_archives_before(archives, before)))
    collected: List[Dict[str, Any]] = []
    errors: List[AccountError] = []
    stopped_early = False
    index = 0
    if ordered:
        with ThreadPoolExecutor(max_workers=CHESSCOM_BATCH_SIZE) as pool:
            while index < len(ordered) and not stopped_early:
                batch = ordered[index:index + CHESSCOM_BATCH_SIZE]
                index += len(batch)
                results = list(pool.map(_chesscom_month_safe, batch))
                batch_error = None
                batch_successes = 0
                for _url, raw_games, error in results:
                    if error is not None:
                        errors.append(error)
                        if batch_error is None:
                            batch_error = error
                        continue
                    batch_successes += 1
                    for raw in raw_games or []:
                        game = _normalize_chesscom(raw)
                        if game is None:
                            continue
                        if before is not None and game["endTime"] >= before:
                            continue
                        collected.append(game)
                    if len(collected) > limit:
                        stopped_early = True
                        break
                # When every request in the newest batch fails, the network is
                # down. Stop at once instead of waiting for many older months.
                if batch_successes == 0 and batch_error is not None:
                    if not collected:
                        raise batch_error
                    stopped_early = True
                    break
    if not collected and errors:
        raise errors[0]

    collected.sort(key=lambda item: item["endTime"], reverse=True)
    page = collected[:limit]
    more_in_hand = len(collected) > limit
    more_archives = index < len(ordered)
    has_more = bool(page) and (
        more_in_hand
        or (not stopped_early and more_archives)
        or (stopped_early and (more_in_hand or more_archives))
        or (bool(errors) and len(page) >= limit)
    )
    next_before = page[-1]["endTime"] if has_more and page else None
    return {
        "platform": "chess.com",
        "username": username,
        "games": page,
        "nextBefore": next_before,
        "hasMore": bool(has_more),
    }


# ---------------------------------------------------------------------------
# Lichess
# ---------------------------------------------------------------------------

def _normalize_lichess(raw: Dict[str, Any], username: str) -> Optional[Dict[str, Any]]:
    pgn = raw.get("pgn") or ""
    if not pgn:
        return None
    players = raw.get("players") if isinstance(raw.get("players"), dict) else {}
    white = players.get("white") if isinstance(players.get("white"), dict) else {}
    black = players.get("black") if isinstance(players.get("black"), dict) else {}
    white_user = white.get("user") if isinstance(white.get("user"), dict) else {}
    black_user = black.get("user") if isinstance(black.get("user"), dict) else {}
    winner = raw.get("winner")
    status = raw.get("status")
    if winner == "white":
        result = "1-0"
    elif winner == "black":
        result = "0-1"
    elif status in ("started", None):
        result = "*"
    else:
        result = "1/2-1/2"
    clock = raw.get("clock") if isinstance(raw.get("clock"), dict) else {}
    time_control = ""
    if clock:
        time_control = f"{clock.get('initial', 0)}+{clock.get('increment', 0)}"
    opening = raw.get("opening") if isinstance(raw.get("opening"), dict) else None
    end_ms = raw.get("lastMoveAt") or raw.get("createdAt") or 0
    game_id = str(raw.get("id") or "")
    return {
        "id": game_id,
        "platform": "lichess",
        "url": f"https://lichess.org/{game_id}" if game_id else "",
        "pgn": pgn,
        "endTime": int(end_ms // 1000) if isinstance(end_ms, (int, float)) else 0,
        "timeClass": raw.get("speed") or raw.get("perf") or "chess",
        "timeControl": time_control,
        "rated": bool(raw.get("rated")),
        "result": result,
        "white": {
            "name": white_user.get("name") or "Anonymous",
            "rating": white.get("rating"),
            "result": None,
        },
        "black": {
            "name": black_user.get("name") or "Anonymous",
            "rating": black.get("rating"),
            "result": None,
        },
        "opening": opening.get("name") if opening else None,
    }


def _lichess_games(
    username: str, before: Optional[int], limit: int
) -> Dict[str, Any]:
    params: Dict[str, Any] = {
        "max": limit,
        "pgnInJson": "true",
        "clocks": "false",
        "evals": "false",
        "opening": "true",
    }
    if before is not None:
        # Lichess reads `until` in milliseconds (it ignores `before`).
        params["until"] = max(0, int(before)) * 1000
    url = (
        f"https://lichess.org/api/games/user/{urllib.parse.quote(username)}?"
        + urllib.parse.urlencode(params)
    )
    not_found = f'No Lichess account named "{username}" was found.'
    games: List[Dict[str, Any]] = []
    raw_seen = 0
    last_error: Optional[BaseException] = None

    for attempt in range(MAX_ATTEMPTS):
        games = []
        raw_seen = 0
        try:
            response = _request_once(url, "application/x-ndjson", GAME_TIMEOUT)
            try:
                status = getattr(response, "status", 200)
                if status != 200:
                    raise AccountError(f"Lichess answered HTTP {status}.", status=status)
                encoding = (response.headers.get("Content-Encoding", "") if response.headers else "").lower()
                stream = gzip.GzipFile(fileobj=response) if "gzip" in encoding else response
                for raw_line in stream:
                    line = raw_line.decode("utf-8", "replace").strip()
                    if not line:
                        continue
                    try:
                        raw = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(raw, dict) or not raw.get("id"):
                        continue
                    game = _normalize_lichess(raw, username)
                    if game is None:
                        continue
                    raw_seen += 1
                    # Keep pages strictly older than the cursor so the list never repeats.
                    if before is not None and game["endTime"] >= before:
                        continue
                    games.append(game)
                    if len(games) >= limit or raw_seen >= limit:
                        break
            finally:
                try:
                    response.close()
                except Exception:
                    pass
            break
        except AccountError:
            raise
        except urllib.error.HTTPError as exc:
            delay = _http_retry_delay(exc, attempt, MAX_ATTEMPTS, not_found, "Lichess")
            if delay is not None:
                time.sleep(delay)
                continue
        except Exception as exc:
            if games:
                # Keep the games already received; Load older games can continue.
                break
            if isinstance(exc, urllib.error.URLError) or isinstance(
                exc, (TimeoutError, OSError, EOFError, zlib.error, gzip.BadGzipFile)
            ):
                last_error = exc
                if attempt < MAX_ATTEMPTS - 1:
                    time.sleep(0.4 * (attempt + 1))
                    continue
                raise _network_error("Lichess", exc) from exc
            raise AccountError("Lichess returned an unreadable response.", kind="bad_response") from exc

    games.sort(key=lambda item: item["endTime"], reverse=True)
    has_more = bool(games) and (len(games) >= limit or raw_seen >= limit)
    next_before = games[-1]["endTime"] if has_more and games else None
    if not games and last_error is not None:
        raise _network_error("Lichess", last_error)
    return {
        "platform": "lichess",
        "username": username,
        "games": games,
        "nextBefore": next_before,
        "hasMore": has_more,
    }


def _invalidate_games_cache(site: str, name: str) -> None:
    """Drop cached game pages, archives and monthly files for one account."""
    lower = name.lower()
    with _pages_lock:
        page_keys = [key for key in _pages if key[0] == site and key[1] == lower]
        for key in page_keys:
            _pages.pop(key, None)
    with _cache_lock:
        if site == "chess.com":
            archive_key = f"chesscom:archives:{lower}"
            month_marker = f"/player/{lower}/games/"
            cache_keys = [
                key for key in _cache
                if key == archive_key or (key.startswith("chesscom:month:") and month_marker in key.lower())
            ]
        else:
            cache_keys = []
        for key in cache_keys:
            _cache.pop(key, None)


def get_games(
    platform: str,
    username: str,
    before: Optional[int] = None,
    limit: int = DEFAULT_LIMIT,
    refresh: bool = False,
) -> Dict[str, Any]:
    """Return one page of games, newest first, for a public account.

    When ``refresh`` is true, cached data for the account is dropped first so
    new games are read from the public API again.
    """
    site = normalize_platform(platform)
    name = clean_username(username)
    try:
        page_size = max(1, min(MAX_LIMIT, int(limit)))
    except (TypeError, ValueError):
        page_size = DEFAULT_LIMIT
    try:
        cursor = int(before) if before is not None and before != "" else None
    except (TypeError, ValueError):
        cursor = None
    if refresh:
        _invalidate_games_cache(site, name)
    page_key = (site, name.lower(), cursor, page_size)
    cached_page = _page_get(page_key)
    if isinstance(cached_page, dict):
        return cached_page
    if site == "chess.com":
        result = _chesscom_games(name, cursor, page_size)
    else:
        result = _lichess_games(name, cursor, page_size)
    _page_set(page_key, result)
    return result
