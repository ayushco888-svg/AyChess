"""AI explanation model: API provider key storage and text rewrite.

Keys for the API providers are saved encrypted with Windows DPAPI (tied to
the current Windows user) in one file.  The app never returns a key to the UI
or to any other caller.  A key can only be replaced by resetting it.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional

GEMINI_MODEL = os.environ.get("AYCHESS_GEMINI_MODEL", "gemini-flash-latest")

# Providers shown in the "Connect an API" section, in this order.
PROVIDER_ORDER = ("gemini", "groq", "openrouter", "openai", "anthropic", "deepseek")

_PROVIDERS = {
    "gemini": {
        "name": "Google Gemini",
        "console": "https://aistudio.google.com/apikey",
        "kind": "gemini",
    },
    "groq": {
        "name": "Groq",
        "console": "https://console.groq.com/keys",
        "kind": "openai",
        "base": "https://api.groq.com/openai/v1",
        "preferred": (
            "openai/gpt-oss-20b",
            "openai/gpt-oss-120b",
            "llama-3.3-70b-versatile",
            "llama-3.1-8b-instant",
        ),
    },
    "openrouter": {
        "name": "OpenRouter",
        "console": "https://openrouter.ai/keys",
        "kind": "openai",
        "base": "https://openrouter.ai/api/v1",
        "free_only": True,
        "preferred": (
            "gpt-oss-20b",
            "gemma-4",
            "gemma-3",
            "gpt-oss-120b",
            "llama-3.3",
            "deepseek",
            "nemotron",
            "mistral",
        ),
    },
    "openai": {
        "name": "OpenAI",
        "console": "https://platform.openai.com/api-keys",
        "kind": "openai",
        "base": "https://api.openai.com/v1",
        "max_completion": True,
        "preferred": (
            "gpt-4o-mini",
            "gpt-4.1-mini",
            "gpt-5-mini",
            "gpt-5-nano",
            "gpt-4.1-nano",
            "gpt-4o",
            "gpt-4.1",
        ),
    },
    "anthropic": {
        "name": "Anthropic Claude",
        "console": "https://console.anthropic.com/settings/keys",
        "kind": "anthropic",
        "preferred": (
            "claude-haiku-4-5",
            "claude-3-5-haiku",
            "claude-haiku",
            "claude-sonnet-4-5",
            "claude-sonnet",
        ),
    },
    "deepseek": {
        "name": "DeepSeek",
        "console": "https://platform.deepseek.com/api_keys",
        "kind": "openai",
        "base": "https://api.deepseek.com",
        "preferred": (
            "deepseek-chat",
            "deepseek-flash",
            "deepseek-v4-pro",
            "deepseek-reasoner",
        ),
    },
}


def provider_list() -> list:
    """Public provider list for the UI. Never contains a key."""
    result = []
    for pid in PROVIDER_ORDER:
        cfg = _PROVIDERS[pid]
        result.append({
            "id": pid,
            "name": cfg["name"],
            "console": cfg["console"],
            "connected": provider_connected(pid),
        })
    return result


def provider_name(provider_id: str) -> str:
    cfg = _PROVIDERS.get(provider_id)
    return cfg["name"] if cfg else provider_id


def _app_dir() -> Path:
    base = os.environ.get("APPDATA")
    root = Path(base) / "AyChess" if base else Path.home() / ".aychess"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _keys_file() -> Path:
    return _app_dir() / "ai_keys.dat"


def _old_gemini_file() -> Path:
    return _app_dir() / "gemini_key.dat"


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.c_void_p)]


def _dpapi(data: bytes, protect: bool) -> bytes:
    """Encrypt (protect) or decrypt bytes with the current Windows user."""
    if sys.platform != "win32":
        return data
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    buffer = ctypes.create_string_buffer(data, len(data))
    blob_in = _DataBlob(len(data), ctypes.cast(buffer, ctypes.c_void_p))
    blob_out = _DataBlob()
    if protect:
        ok = crypt32.CryptProtectData(
            ctypes.byref(blob_in), ctypes.c_wchar_p("AyChess AI API keys"),
            None, None, None, 1, ctypes.byref(blob_out),
        )
    else:
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(blob_in), None, None, None, None, 1,
            ctypes.byref(blob_out),
        )
    if not ok:
        raise OSError("Windows key protection failed.")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def _read_old_gemini_key() -> Optional[str]:
    path = _old_gemini_file()
    if not path.is_file():
        return None
    try:
        key = _dpapi(path.read_bytes(), False).decode("utf-8").strip()
        return key or None
    except Exception:
        return None


def _load_keys() -> dict:
    path = _keys_file()
    keys = {}
    if path.is_file():
        try:
            raw = json.loads(_dpapi(path.read_bytes(), False).decode("utf-8"))
            if isinstance(raw, dict):
                keys = {str(k): str(v) for k, v in raw.items() if isinstance(v, str) and v.strip()}
        except Exception:
            keys = {}
    if "gemini" not in keys:
        old_key = _read_old_gemini_key()
        if old_key:
            keys["gemini"] = old_key
    return keys


def _save_keys(keys: dict) -> None:
    path = _keys_file()
    if not keys:
        for p in (path, Path(str(path) + ".tmp"), _old_gemini_file(), Path(str(_old_gemini_file()) + ".tmp")):
            try:
                if p.exists():
                    p.unlink()
            except Exception:
                pass
        return
    protected = _dpapi(json.dumps(keys).encode("utf-8"), True)
    tmp = Path(str(path) + ".tmp")
    tmp.write_bytes(protected)
    os.replace(tmp, path)


def save_key(provider_id: str, key: str) -> None:
    if provider_id not in _PROVIDERS:
        raise ValueError("Unknown AI provider.")
    key = (key or "").strip()
    if not key:
        raise ValueError("The key is empty.")
    keys = _load_keys()
    keys[provider_id] = key
    _save_keys(keys)
    _models_cache.pop(provider_id, None)
    _resolved_models.pop(provider_id, None)


def load_key(provider_id: str) -> Optional[str]:
    """Return the saved key for backend use only, or None if not connected."""
    if provider_id not in _PROVIDERS:
        return None
    keys = _load_keys()
    key = keys.get(provider_id)
    return key.strip() if isinstance(key, str) and key.strip() else None


def provider_connected(provider_id: str) -> bool:
    return load_key(provider_id) is not None


def connected_providers() -> list:
    keys = _load_keys()
    return [pid for pid in PROVIDER_ORDER if keys.get(pid)]


def reset_key(provider_id: str) -> bool:
    """Delete the saved key of one provider. Returns True if a key was removed."""
    if provider_id not in _PROVIDERS:
        return False
    keys = _load_keys()
    existed = provider_id in keys
    if existed:
        keys.pop(provider_id, None)
        _save_keys(keys)
    _models_cache.pop(provider_id, None)
    _resolved_models.pop(provider_id, None)
    if provider_id == "gemini":
        old = _old_gemini_file()
        try:
            if old.exists():
                old.unlink()
        except Exception:
            pass
    return existed


# Backwards-compatible Gemini helpers.
def save_gemini_key(key: str) -> None:
    save_key("gemini", key)


def load_gemini_key() -> Optional[str]:
    return load_key("gemini")


def gemini_connected() -> bool:
    return provider_connected("gemini")


def reset_gemini_key() -> bool:
    return reset_key("gemini")


GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"

# Fallback order used when the configured model name is not found for a key.
_FALLBACK_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-4-hydrogen",
    "gemini-2.5-flash",
)

# Resolved default model per provider (per process, never saved).
_resolved_models: dict = {}

# Listed model ids per provider (per process, 10 minute cache).
_models_cache: dict = {}
_MODELS_CACHE_SECONDS = 600


class _ModelNotFound(ValueError):
    pass


class _Busy(ValueError):
    """The provider returned a 5xx reply (overloaded or internal error)."""


def _clean_detail(message: str, api_key: str) -> str:
    text = (message or "").strip().replace(api_key, "***")
    text = " ".join(text.split())
    return text[:220]


def _error_info(exc: urllib.error.HTTPError, api_key: str):
    status = ""
    reasons = []
    message = ""
    try:
        body = json.loads(exc.read().decode("utf-8"))
        err = body.get("error") or {}
        status = str(err.get("status") or "")
        message = _clean_detail(str(err.get("message") or ""), api_key)
        for item in err.get("details") or []:
            if isinstance(item, dict) and item.get("reason"):
                reasons.append(str(item.get("reason")))
    except Exception:
        pass
    return status, reasons, message


def _raise_http_error(exc: urllib.error.HTTPError, api_key: str, model_name: str):
    status, reasons, message = _error_info(exc, api_key)
    low = message.lower()
    if exc.code == 404 or status == "NOT_FOUND":
        raise _ModelNotFound(message or f"Model {model_name} not found.")
    if status == "FAILED_PRECONDITION" or "not available in your country" in low:
        raise ValueError(
            "The Gemini free tier is not available for this Google account or country. "
            "Add billing in Google AI Studio, or use another Google account."
        )
    if "api key not valid" in low or "api_key_invalid" in [r.lower() for r in reasons] or exc.code == 401:
        raise ValueError(
            "Google says the Gemini key is not valid. Copy the full key again from "
            "https://aistudio.google.com/apikey and paste it."
        )
    if "service_disabled" in [r.lower() for r in reasons] or "has not been used" in low or "is disabled" in low:
        raise ValueError(
            "The Generative Language API is not enabled for this key. Enable it in Google AI Studio."
        )
    if exc.code == 429:
        raise ValueError("The Gemini free limit is reached. Try again later.")
    if exc.code >= 500:
        raise _Busy(message or f"HTTP {exc.code}")
    if exc.code in (400, 403):
        suffix = f" Google says: {message}" if message else ""
        raise ValueError(f"Google did not accept the Gemini key or request.{suffix}")
    raise ValueError(message or f"Gemini returned an error ({exc.code}).")


def _gemini_call(prompt: str, api_key: str, max_tokens: int = 180,
                 model: Optional[str] = None) -> str:
    first = model or _resolved_models.get("gemini") or GEMINI_MODEL
    models = [first]
    if not model:
        models += [name for name in _FALLBACK_MODELS if name != first]
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": max_tokens},
    }
    data = None
    last_busy = ""
    last_error = ""
    for model_name in models:
        for attempt in range(2):
            url = f"{GEMINI_BASE}/models/{urllib.parse.quote(model_name)}:generateContent"
            request = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=25) as response:
                    data = json.loads(response.read().decode("utf-8"))
                _resolved_models["gemini"] = model_name
                break
            except urllib.error.HTTPError as exc:
                try:
                    _raise_http_error(exc, api_key, model_name)
                except _ModelNotFound:
                    last_error = (
                        f"The Gemini model '{model_name}' is not available for this key. "
                        "Try a new key from Google AI Studio."
                    )
                    break
                except _Busy:
                    last_busy = f"HTTP {exc.code} on {model_name}"
                    if attempt == 0:
                        time.sleep(1.5)
                        continue
                    break
            except urllib.error.URLError as exc:
                reason = getattr(exc, "reason", "")
                raise ValueError(f"Could not reach Google. Check the internet connection. ({reason})")
            except TimeoutError:
                raise ValueError("Gemini took too long to answer. Try again.")
            except ValueError:
                raise
            except Exception as exc:
                raise ValueError(
                    f"Gemini could not answer ({type(exc).__name__}). Try again."
                )
        if data is not None:
            break
    if data is None:
        if last_busy:
            raise ValueError(
                "Gemini is busy right now. Many free Gemini models are full. "
                f"Try again in a minute. ({last_busy})"
            )
        if last_error:
            raise ValueError(last_error)
        raise ValueError("Gemini could not answer. Try again.")
    candidates = data.get("candidates") or []
    if not candidates:
        return ""
    parts = ((candidates[0].get("content") or {}).get("parts")) or []
    return "".join(str(part.get("text") or "") for part in parts).strip()


# ---------------------------------------------------------------------------
# OpenAI-compatible and Anthropic providers
# ---------------------------------------------------------------------------

def _api_error(exc: urllib.error.HTTPError, provider_id: str, api_key: str):
    cfg = _PROVIDERS[provider_id]
    name = cfg["name"]
    console = cfg["console"]
    status, _reasons, message = _error_info(exc, api_key)
    low = message.lower()
    if exc.code == 404 or status == "NOT_FOUND":
        raise _ModelNotFound(message or "Model not found.")
    if exc.code == 402 or "insufficient" in low or "credit" in low or "billing" in low or "quota" in low:
        raise ValueError(
            f"{name} says this account has no credit or quota left. "
            f"Add credit at {console}, or choose another provider."
        )
    if exc.code == 401 or exc.code == 403:
        raise ValueError(
            f"{name} says the API key is not valid. Copy the full key again from "
            f"{console} and paste it."
        )
    if exc.code == 429:
        raise ValueError(f"The {name} limit is reached. Try again later.")
    if exc.code >= 500:
        raise _Busy(message or f"HTTP {exc.code}")
    suffix = f" {name} says: {message}" if message else ""
    raise ValueError(f"{name} did not accept the API key or request.{suffix}")


def _request_json(provider_id: str, url: str, api_key: str, payload=None, timeout: int = 25):
    cfg = _PROVIDERS[provider_id]
    headers = {"Accept": "application/json", "User-Agent": "AyChess/1.0"}
    if cfg["kind"] == "anthropic":
        headers["x-api-key"] = api_key
        headers["anthropic-version"] = "2023-06-01"
    elif cfg["kind"] == "gemini":
        headers["x-goog-api-key"] = api_key
    else:
        headers["Authorization"] = f"Bearer {api_key}"
    if payload is not None:
        headers["Content-Type"] = "application/json"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        url, data=data, headers=headers, method="POST" if payload is not None else "GET"
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
        return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        _api_error(exc, provider_id, api_key)
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", "")
        raise ValueError(
            f"Could not reach {cfg['name']}. Check the internet connection. ({reason})"
        )
    except TimeoutError:
        raise ValueError(f"{cfg['name']} took too long to answer. Try again.")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"{cfg['name']} could not answer ({type(exc).__name__}). Try again.")
    raise ValueError(f"{cfg['name']} could not answer. Try again.")


_BLOCK_WORDS = (
    "embed", "whisper", "tts", "dall", "audio", "moderation", "realtime",
    "transcribe", "speech", "image", "rerank", "guard", "safeguard", "ocr",
    "similarity", "search", "codex",
)


def _list_provider_models(provider_id: str, api_key: str) -> list:
    cfg = _PROVIDERS[provider_id]
    ids = []
    if cfg["kind"] == "gemini":
        url = f"{GEMINI_BASE}/models?pageSize=1000"
        for _ in range(3):
            data = _request_json("gemini", url, api_key, timeout=20)
            for item in data.get("models") or []:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or "")
                methods = item.get("supportedGenerationMethods") or []
                if name.startswith("models/"):
                    name = name[len("models/"):]
                if name and "generateContent" in methods:
                    ids.append(name)
            token = data.get("nextPageToken")
            if not token:
                break
            url = f"{GEMINI_BASE}/models?pageSize=1000&pageToken={urllib.parse.quote(str(token))}"
        return ids
    if cfg["kind"] == "anthropic":
        url = "https://api.anthropic.com/v1/models?limit=100"
    else:
        url = cfg["base"].rstrip("/") + "/models"
    data = _request_json(provider_id, url, api_key, timeout=20)
    items = data.get("data") if isinstance(data, dict) else None
    for item in items or []:
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            ids.append(item["id"])
    return ids


def list_models(provider_id: str, api_key: str) -> list:
    """All usable model ids for this provider key (free and paid), cached in RAM."""
    now = time.time()
    cached = _models_cache.get(provider_id)
    if cached and now - cached[0] < _MODELS_CACHE_SECONDS:
        return list(cached[1])
    raw = _list_provider_models(provider_id, api_key)
    ids, seen = [], set()
    for name in raw:
        if name in seen or any(word in name.lower() for word in _BLOCK_WORDS):
            continue
        seen.add(name)
        ids.append(name)
    if provider_id == "openrouter":
        # Free models first, then the rest in name order.
        ids.sort(key=lambda name: (0 if name.endswith(":free") else 1, name.lower()))
    _models_cache[provider_id] = (now, ids)
    return list(ids)


def _choose_model(provider_id: str, api_key: str) -> str:
    cfg = _PROVIDERS[provider_id]
    ids = list_models(provider_id, api_key)
    if cfg.get("free_only"):
        # For the quick key check, prefer a free model when one exists.
        free = [i for i in ids if i.endswith(":free")]
        if free:
            ids = free
    if not ids:
        raise ValueError(f"No usable {cfg['name']} model was found for this key.")
    for pref in cfg.get("preferred", ()):
        for name in ids:
            if name.lower() == pref.lower():
                return name
        for name in ids:
            if pref.lower() in name.lower():
                return name
    return ids[0]


def _chat_once(provider_id: str, model: str, prompt: str, api_key: str,
               max_tokens: int) -> str:
    cfg = _PROVIDERS[provider_id]
    if cfg["kind"] == "anthropic":
        body = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        data = _request_json("anthropic", "https://api.anthropic.com/v1/messages", api_key, body)
        parts = data.get("content") or []
        return "".join(
            str(p.get("text") or "") for p in parts
            if isinstance(p, dict) and p.get("type") == "text"
        ).strip()
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
    }
    if cfg.get("max_completion"):
        body["max_completion_tokens"] = max_tokens
    else:
        body["max_tokens"] = max_tokens
        body["temperature"] = 0.3
    # Reasoning models (gpt-oss, qwen3, ...) spend tokens on hidden
    # thinking and can return an empty answer.  Ask for low effort so the
    # final text is produced.  Only reasoning models accept this field.
    low_name = str(model or "").lower()
    is_reasoning = any(tag in low_name for tag in (
        "gpt-oss", "oss", "qwen3", "qwen-3", "deepseek-r1", "o1", "o3", "reasoning",
    ))
    if is_reasoning:
        body["reasoning_effort"] = "low"
    data = _request_json(provider_id, cfg["base"].rstrip("/") + "/chat/completions", api_key, body)
    choices = data.get("choices") or []
    message = (choices[0].get("message") or {}) if choices else {}
    content = message.get("content")
    if isinstance(content, list):
        content = "".join(
            str(p.get("text") or "") for p in content if isinstance(p, dict)
        )
    text = str(content or "").strip()
    # Some reasoning models return the answer in a separate field when the
    # content field is empty.  Fall back to it so the note is not lost.
    if not text:
        for key in ("reasoning_content", "reasoning"):
            alt = message.get(key)
            if isinstance(alt, str) and alt.strip():
                text = alt.strip()
                break
    return text


def _provider_chat(provider_id: str, prompt: str, api_key: str, max_tokens: int = 400,
                   model: Optional[str] = None) -> str:
    if provider_id not in _PROVIDERS:
        raise ValueError("Unknown AI provider.")
    if provider_id == "gemini":
        return _gemini_call(prompt, api_key, max_tokens=max_tokens, model=model)
    cfg = _PROVIDERS[provider_id]
    name = cfg["name"]
    chosen = (model or "").strip() or None
    last_error = ""
    for attempt in range(2):
        used = chosen or _resolved_models.get(provider_id)
        try:
            if not used:
                used = _choose_model(provider_id, api_key)
            text = _chat_once(provider_id, used, prompt, api_key, max_tokens)
            if not chosen:
                _resolved_models[provider_id] = used
            return text
        except _ModelNotFound:
            _resolved_models.pop(provider_id, None)
            if chosen:
                raise ValueError(f"The {name} model '{chosen}' is not available for this key.")
            last_error = f"The {name} model '{used}' is no longer available. Try again."
            if attempt == 0:
                continue
        except _Busy as exc:
            last_error = f"{name} is busy right now ({exc}). Try again in a minute."
            if attempt == 0:
                time.sleep(1.5)
                continue
    raise ValueError(last_error or f"{name} could not answer. Try again.")


def verify_gemini_key(api_key: str) -> None:
    key = (api_key or "").strip()
    if not key:
        raise ValueError("Paste your Google Gemini API key first.")
    if " " in key or "\n" in key:
        raise ValueError("The key has spaces in it. Copy the full key again and paste it.")
    text = _gemini_call("Reply with the single word OK.", key, max_tokens=64)
    if not text:
        raise ValueError("Gemini answered, but with no text. Try again.")


def verify_key(provider_id: str, api_key: str) -> None:
    """Check one provider key with a tiny live request. Never saves it."""
    if provider_id not in _PROVIDERS:
        raise ValueError("Unknown AI provider.")
    name = _PROVIDERS[provider_id]["name"]
    key = (api_key or "").strip()
    if not key:
        raise ValueError(f"Paste your {name} API key first.")
    if " " in key or "\n" in key or "\t" in key:
        raise ValueError("The key has spaces in it. Copy the full key again and paste it.")
    if provider_id == "gemini":
        verify_gemini_key(key)
        return
    text = _provider_chat(provider_id, "Reply with the single word OK.", key, max_tokens=64)
    if not text:
        raise ValueError(f"{name} answered, but with no text. Try again.")


def rewrite(provider_id: str, prompt: str, api_key: str, model: Optional[str] = None) -> str:
    """Rewrite an explanation with one provider and chosen model. Returns '' on failure."""
    try:
        return _provider_chat(provider_id, prompt, api_key, max_tokens=400, model=model)
    except Exception:
        return ""


def gemini_rewrite(prompt: str, api_key: str) -> str:
    """Rewrite an explanation with Gemini. Returns '' on any failure."""
    return rewrite("gemini", prompt, api_key)
