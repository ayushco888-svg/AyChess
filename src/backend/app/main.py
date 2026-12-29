"""
AyChess Backend - FastAPI server for chess analysis and coaching.
"""
import json
import os
import queue
import sys
import threading
import uuid
from pathlib import Path
from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from typing import Any, Dict, Optional, List
import uvicorn

# Base directory - handles both development and PyInstaller frozen mode
if getattr(sys, 'frozen', False):
    BASE_DIR = Path(sys._MEIPASS)
else:
    # app/main.py -> app -> backend -> src -> AyChess project root
    BASE_DIR = Path(__file__).resolve().parents[3]
    sys.path.insert(0, str(BASE_DIR))

from app.services.stockfish_engine import StockfishEngine, AnalysisResult
from app.services.accuracy import game_accuracy
from app.services.game_review import ReviewCancelled, ownboard_arrows, review_pgn_game
from app.services.llm_explainer import (
    browse_gguf_file,
    build_prompt,
    find_model_path,
    get_llm_explainer,
    list_model_files,
)
from app.services import ai_model
from app.services.position_service import validate_fen, parse_pgn, export_pgn, convert_pv_to_san
from app.services.openings import get_opening_database
from app.services.explorer import masters_explorer, lichess_explorer, verify_lichess_token, ExplorerError, clear_cache as clear_explorer_cache
from app.services.account_games import AccountError, get_profile as get_account_profile, get_games as get_account_games
from app.services import lichess_online as online

app = FastAPI(title="AyChess API", version="1.0.0")

# CORS for local development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Stockfish engine singleton (lazy initialization)
_engine: Optional[StockfishEngine] = None
_engine_lock = threading.Lock()
_stockfish_path: Optional[str] = None

# Active game reviews, keyed by a client review id.  The client can cancel a
# running review without stopping another request that shares the engine.
_review_jobs_lock = threading.Lock()
_review_cancel_events: Dict[str, threading.Event] = {}


def get_stockfish_path() -> Optional[str]:
    """Find Stockfish executable."""
    global _stockfish_path
    if _stockfish_path:
        return _stockfish_path
    
    # Check environment variable first (highest priority)
    env_path = os.environ.get("STOCKFISH_PATH")
    if env_path:
        candidates = [Path(env_path)]
    else:
        candidates = []
    
    # Bundled with the exe (PyInstaller _MEIPASS or project root)
    candidates.extend([
        BASE_DIR / "stockfish.exe",
        BASE_DIR / "stockfish",
    ])
    
    # Alongside the executable (for users who place stockfish.exe next to AyChess.exe)
    if getattr(sys, 'frozen', False):
        candidates.append(Path(sys.executable).parent / "stockfish.exe")
    
    # Common system locations
    candidates.extend([
        Path.home() / "stockfish" / "stockfish.exe",
        Path("C:/Program Files/Stockfish/stockfish.exe"),
        Path("C:/Stockfish/stockfish.exe"),
        Path("/usr/local/bin/stockfish"),
        Path("/usr/bin/stockfish"),
    ])
    
    for path in candidates:
        if path.exists():
            _stockfish_path = str(path)
            print(f"Found Stockfish at: {_stockfish_path}")
            return _stockfish_path
    
    return None


def get_engine() -> Optional[StockfishEngine]:
    """Get or create the Stockfish engine singleton, restarting it if it stopped."""
    global _engine
    if _engine is not None and _engine.is_alive():
        return _engine
    
    with _engine_lock:
        if _engine is not None and _engine.is_alive():
            return _engine
        if _engine is not None:
            try:
                _engine.stop()
            except Exception:
                pass
            _engine = None
        
        stockfish_path = get_stockfish_path()
        if not stockfish_path:
            print("Stockfish not found. Set STOCKFISH_PATH env var or place stockfish.exe in project root")
            return None
        
        try:
            _engine = StockfishEngine(stockfish_path, threads=2, hash_mb=128)
            _engine.start()
            print("Stockfish engine started successfully")
            return _engine
        except Exception as e:
            print(f"Failed to start Stockfish: {e}")
            return None


def shutdown_engine():
    """Stop the Stockfish engine."""
    global _engine
    if _engine:
        _engine.stop()
        _engine = None


# API Models
class AnalyzeRequest(BaseModel):
    fen: str
    depth: Optional[int] = 15
    time_ms: Optional[int] = None
    multipv: Optional[int] = 1
    elo: Optional[int] = None


class EngineInfoResponse(BaseModel):
    depth: Optional[int] = None
    seldepth: Optional[int] = None
    time_ms: Optional[int] = None
    nodes: Optional[int] = None
    nps: Optional[int] = None
    score_cp: Optional[int] = None
    score_mate: Optional[int] = None
    pv: List[str] = []
    multipv: int = 1


class AnalyzeResponse(BaseModel):
    fen: str
    best_move: Optional[str] = None
    best_move_san: Optional[str] = None
    evaluation_cp: Optional[int] = None
    evaluation_mate: Optional[int] = None
    principal_variation: List[str] = []
    depth: int = 0
    time_ms: int = 0
    nodes: int = 0
    all_lines: List[EngineInfoResponse] = []
    side_to_move: str = "white"
    evaluation_for_side: Optional[int] = None
    expected_points: Optional[float] = None


class AccuracyPosition(BaseModel):
    cp: Optional[int] = None  # centipawns from White's point of view
    mate: Optional[int] = None  # forced mate for White (positive = White mates)


class AccuracyRequest(BaseModel):
    start_color: str = "white"
    positions: List[AccuracyPosition]


class AccuracyResponse(BaseModel):
    white: Optional[float] = None
    black: Optional[float] = None
    moves: List[Optional[float]] = []
    white_win_percent: List[Optional[float]] = []


class ReviewGameRequest(BaseModel):
    pgn: str
    depth: Optional[int] = 20
    reviewId: Optional[str] = None


class ReviewStopRequest(BaseModel):
    reviewId: Optional[str] = None


# LLM settings models
class LLMSettingsRequest(BaseModel):
    enabled: bool
    model_name: Optional[str] = None
    n_threads: Optional[int] = None
    n_gpu_layers: Optional[int] = None


class LLMModelSelectRequest(BaseModel):
    model_name: str = ""
    model_path: str = ""


class LLMStatusResponse(BaseModel):
    enabled: bool
    available: bool
    local_state: str = "none"
    model_path: Optional[str] = None
    saved_path: str = ""
    model_name: str
    loaded: bool


# API Routes
@app.get("/api/health")
def health_check():
    engine = get_engine()
    return {
        "status": "ok", 
        "service": "aychess",
        "stockfish": "connected" if engine else "not_found",
        "stockfish_path": get_stockfish_path(),
    }


def _settings_file() -> Path:
    base = os.environ.get("APPDATA")
    root = Path(base) / "AyChess" if base else Path.home() / ".aychess"
    return root / "settings.json"


class LichessTokenRequest(BaseModel):
    token: str = ""


def _read_settings() -> Dict[str, Any]:
    path = _settings_file()
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def _write_settings(data: Dict[str, Any]) -> None:
    path = _settings_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)


@app.get("/api/settings")
def get_settings():
    data = _read_settings()
    # The Lichess token never leaves the backend.  The UI only sees the state.
    token = data.pop("lichessToken", "")
    data.pop("lichessConnected", None)
    data["lichessConnected"] = isinstance(token, str) and bool(token.strip())
    data["lichessUsername"] = data.get("lichessUsername") if isinstance(data.get("lichessUsername"), str) else ""
    if not data["lichessConnected"]:
        data["lichessUsername"] = ""
    else:
        # The account name always comes from the token that is saved now.
        checked = online.current_username(token, timeout=4.0)
        if checked:
            data["lichessUsername"] = checked
    return data


@app.put("/api/settings")
def put_settings(payload: Dict[str, Any]):
    try:
        existing = _read_settings()
        merged = {key: value for key, value in payload.items() if key not in ("lichessToken", "lichessConnected")}
        # Keep the saved token unless the connect endpoint changes it.
        if isinstance(existing.get("lichessToken"), str):
            merged["lichessToken"] = existing["lichessToken"]
        # The explanation model is owned by the backend endpoints, not the UI settings form.
        if "aiExplanationModel" in existing:
            merged["aiExplanationModel"] = existing["aiExplanationModel"]
        if "aiApiProvider" in existing:
            merged["aiApiProvider"] = existing["aiApiProvider"]
        if isinstance(existing.get("aiApiModels"), dict):
            merged["aiApiModels"] = existing["aiApiModels"]
        _write_settings(merged)
        return {"status": "ok"}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/settings/lichess/connect")
def connect_lichess(request: LichessTokenRequest):
    token = (request.token or "").strip()
    try:
        username = verify_lichess_token(token)
    except ExplorerError as exc:
        raise HTTPException(status_code=400, detail=exc.message)
    try:
        data = _read_settings()
        data["lichessToken"] = token
        data["lichessUsername"] = username
        _write_settings(data)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not save the Lichess connection: {exc}")
    clear_explorer_cache()
    return {"connected": True, "username": username}


@app.post("/api/settings/lichess/reset")
def reset_lichess():
    try:
        data = _read_settings()
        data.pop("lichessToken", None)
        data.pop("lichessUsername", None)
        _write_settings(data)
        # Remove the old fallback token file too, so nothing remains on disk.
        token_path = _settings_file().with_name("lichess_token.txt")
        if token_path.exists():
            token_path.unlink()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not reset the Lichess connection: {exc}")
    online.leave_online(False)
    clear_explorer_cache()
    return {"connected": False}


class OnlineSeekRequest(BaseModel):
    rated: bool = False
    time: Optional[float] = None
    increment: int = 0
    color: str = "random"
    variant: str = "standard"
    ratingRange: str = ""
    days: Optional[int] = None


class OnlineMoveRequest(BaseModel):
    uci: str = ""
    offeringDraw: bool = False


class OnlineActionRequest(BaseModel):
    action: str = ""


@app.post("/api/online/seek")
def online_seek(request: OnlineSeekRequest):
    try:
        return online.start_seek(request.model_dump())
    except online.OnlineError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message)


@app.post("/api/online/seek/cancel")
def online_seek_cancel():
    try:
        return online.cancel_seek()
    except online.OnlineError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message)


@app.get("/api/online/session")
def online_session(since: int = -1, timeout: float = 20.0):
    return online.wait_for_state(since, max(1.0, min(timeout, 25.0)))


@app.get("/api/online/account")
def online_account():
    try:
        return online.get_account_overview()
    except online.OnlineError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message)


@app.post("/api/online/game/{game_id}/move")
def online_move(game_id: str, request: OnlineMoveRequest):
    try:
        return online.make_move(game_id, request.uci, request.offeringDraw)
    except online.OnlineError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message)


@app.post("/api/online/game/{game_id}/action")
def online_action(game_id: str, request: OnlineActionRequest):
    try:
        return online.game_action(game_id, request.action)
    except online.OnlineError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message)


@app.post("/api/online/leave")
def online_leave(resign: bool = False):
    return online.leave_online(resign)


class AIModelSelectRequest(BaseModel):
    model: str = "local"


class AIApiConnectRequest(BaseModel):
    provider: str = ""
    token: str = ""


class AIApiProviderRequest(BaseModel):
    provider: str = ""


class AIApiModelRequest(BaseModel):
    provider: str = ""
    model: str = ""


def _ai_provider() -> str:
    value = _read_settings().get("aiExplanationModel")
    return "api" if value in ("api", "gemini") else "local"


def _ai_api_provider() -> str:
    """Provider used for API explanations: the chosen connected one."""
    saved = str(_read_settings().get("aiApiProvider") or "").strip().lower()
    connected = ai_model.connected_providers()
    if saved in connected:
        return saved
    if connected:
        return connected[0]
    return saved if saved in ai_model.PROVIDER_ORDER else "gemini"


def _saved_api_models() -> Dict[str, str]:
    raw = _read_settings().get("aiApiModels")
    if not isinstance(raw, dict):
        return {}
    return {str(k): str(v) for k, v in raw.items() if isinstance(v, str) and v.strip()}


def _ai_api_model(provider_id: str) -> str:
    """Model chosen for this provider, or '' when none is saved."""
    return _saved_api_models().get(provider_id, "")


def _ai_model_status() -> Dict[str, Any]:
    llm = get_llm_explainer()
    available = llm.available()
    active = _ai_api_provider()
    providers = ai_model.provider_list()
    return {
        "provider": _ai_provider(),
        "localAvailable": available,
        "localState": llm.local_state,
        "localModel": llm.model_name,
        "localModelPath": llm.saved_path or (str(llm.model_path) if llm.model_path else ""),
        "geminiConnected": ai_model.provider_connected("gemini"),
        "geminiModel": ai_model.GEMINI_MODEL,
        "apiProvider": active,
        "apiProviderName": ai_model.provider_name(active),
        "apiModel": _ai_api_model(active),
        "apiConnected": any(item["connected"] for item in providers),
        "apiProviders": providers,
    }


@app.get("/api/settings/ai-model/status")
def ai_model_status():
    """Return the selected explanation model. API keys are never shown."""
    return _ai_model_status()


@app.put("/api/settings/ai-model")
def set_ai_model(request: AIModelSelectRequest):
    model = "api" if request.model in ("api", "gemini") else "local"
    try:
        data = _read_settings()
        data["aiExplanationModel"] = model
        _write_settings(data)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not save the AI model: {exc}")
    return _ai_model_status()


@app.post("/api/settings/ai-model/api/connect")
def connect_api_key(request: AIApiConnectRequest):
    provider_id = (request.provider or "").strip().lower()
    if provider_id not in ai_model.PROVIDER_ORDER:
        raise HTTPException(status_code=400, detail="Choose an AI provider first.")
    name = ai_model.provider_name(provider_id)
    key = (request.token or "").strip()
    try:
        ai_model.verify_key(provider_id, key)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    try:
        ai_model.save_key(provider_id, key)
        data = _read_settings()
        data["aiExplanationModel"] = "api"
        data["aiApiProvider"] = provider_id
        _write_settings(data)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not save the {name} key: {exc}")
    return _ai_model_status()


@app.post("/api/settings/ai-model/api/reset")
def reset_api_key(request: AIApiProviderRequest):
    provider_id = (request.provider or "").strip().lower()
    if provider_id not in ai_model.PROVIDER_ORDER:
        raise HTTPException(status_code=400, detail="Choose an AI provider first.")
    name = ai_model.provider_name(provider_id)
    try:
        ai_model.reset_key(provider_id)
        connected = ai_model.connected_providers()
        data = _read_settings()
        changed = False
        if isinstance(data.get("aiApiModels"), dict) and provider_id in data["aiApiModels"]:
            models = dict(data["aiApiModels"])
            models.pop(provider_id, None)
            data["aiApiModels"] = models
            changed = True
        if data.get("aiApiProvider") == provider_id and connected:
            data["aiApiProvider"] = connected[0]
            changed = True
        if changed:
            _write_settings(data)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not reset the {name} key: {exc}")
    return _ai_model_status()


@app.get("/api/settings/ai-model/api/models")
def ai_api_models(provider: str = ""):
    """List the models this connected key can use. Never returns the key."""
    provider_id = (provider or "").strip().lower()
    if provider_id not in ai_model.PROVIDER_ORDER:
        raise HTTPException(status_code=400, detail="Choose an AI provider first.")
    key = ai_model.load_key(provider_id)
    if not key:
        return {"provider": provider_id, "models": [], "selected": ""}
    try:
        models = ai_model.list_models(provider_id, key)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"provider": provider_id, "models": models, "selected": _ai_api_model(provider_id)}


@app.put("/api/settings/ai-model/api/model")
def select_api_model(request: AIApiModelRequest):
    provider_id = (request.provider or "").strip().lower()
    if provider_id not in ai_model.PROVIDER_ORDER:
        raise HTTPException(status_code=400, detail="Choose an AI provider first.")
    name = ai_model.provider_name(provider_id)
    key = ai_model.load_key(provider_id)
    if not key:
        raise HTTPException(status_code=400, detail=f"Connect a {name} key first.")
    model = (request.model or "").strip()
    if not model:
        raise HTTPException(status_code=400, detail="Choose a model first.")
    try:
        models = ai_model.list_models(provider_id, key)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if model not in models:
        raise HTTPException(status_code=400, detail=f"That model is not in the {name} list for this key.")
    try:
        data = _read_settings()
        saved = _saved_api_models()
        saved[provider_id] = model
        data["aiApiModels"] = saved
        data["aiApiProvider"] = provider_id
        data["aiExplanationModel"] = "api"
        _write_settings(data)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not save the AI model: {exc}")
    return _ai_model_status()


@app.put("/api/settings/ai-model/api/select")
def select_api_provider(request: AIApiProviderRequest):
    provider_id = (request.provider or "").strip().lower()
    if provider_id not in ai_model.PROVIDER_ORDER:
        raise HTTPException(status_code=400, detail="Choose an AI provider first.")
    if not ai_model.provider_connected(provider_id):
        raise HTTPException(
            status_code=400,
            detail=f"Connect a {ai_model.provider_name(provider_id)} key first.",
        )
    try:
        data = _read_settings()
        data["aiExplanationModel"] = "api"
        data["aiApiProvider"] = provider_id
        _write_settings(data)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not save the AI provider: {exc}")
    return _ai_model_status()


@app.post("/api/settings/ai-model/gemini/connect")
def connect_gemini(request: LichessTokenRequest):
    return connect_api_key(AIApiConnectRequest(provider="gemini", token=request.token or ""))


@app.post("/api/settings/ai-model/gemini/reset")
def reset_gemini():
    return reset_api_key(AIApiProviderRequest(provider="gemini"))


@app.get("/api/settings/llm/status")
def llm_status():
    """Return LLM explainer status without loading the model."""
    llm = get_llm_explainer()
    llm.available()
    return LLMStatusResponse(**llm.status_dict())


@app.get("/api/settings/llm/models")
def llm_models():
    """Return the selected local GGUF model if it exists."""
    llm = get_llm_explainer()
    llm.available()
    models = list_model_files()
    return {
        "models": models,
        "selected": llm.model_name,
        "saved_path": llm.saved_path,
        "local_state": llm.local_state,
    }


@app.post("/api/settings/llm/refresh")
def llm_refresh():
    """Re-check the saved .gguf path and re-apply it."""
    llm = get_llm_explainer()
    llm.refresh()
    models = list_model_files()
    return {
        **llm.status_dict(),
        "models": models,
        "selected": llm.model_name,
    }


@app.post("/api/settings/llm/browse")
def llm_browse_model():
    """Open native Windows file explorer filtered to .gguf files only."""
    try:
        chosen = browse_gguf_file()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc) or "Could not open file explorer.")
    llm = get_llm_explainer()
    if not chosen:
        llm.available()
        return {"cancelled": True, **llm.status_dict()}
    try:
        status = llm.set_model_path(chosen)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"cancelled": False, **status}


@app.post("/api/settings/llm/clear")
def llm_clear_model():
    """Clear the saved local .gguf model path and unload the model."""
    llm = get_llm_explainer()
    return llm.clear_model_path()


@app.post("/api/settings/llm/select")
def llm_select_model(request: LLMModelSelectRequest):
    """Save and apply a local .gguf file path."""
    raw = (request.model_path or request.model_name or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="Choose a .gguf model file first.")
    llm = get_llm_explainer()
    try:
        status = llm.set_model_path(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {**status, "changed": True}


@app.post("/api/settings/llm/toggle")
def llm_toggle(request: LLMSettingsRequest):
    """Enable/disable the LLM explainer and optionally reconfigure it."""
    llm = get_llm_explainer()
    changed = False

    if llm.enabled != request.enabled:
        if request.enabled:
            llm.enable()
        else:
            llm.disable()
        changed = True

    if request.enabled and request.model_name and request.model_name != llm.model_name:
        # Unload current, switch model, reload
        llm.unload()
        llm.model_name = request.model_name
        llm.model_path = find_model_path(request.model_name)
        llm.enabled = True
        changed = True
        try:
            data = _read_settings()
            data["llmModelName"] = llm.model_name
            _write_settings(data)
        except Exception:
            pass

    if request.enabled:
        if request.n_threads is not None:
            llm.n_threads = request.n_threads
        if request.n_gpu_layers is not None:
            llm.n_gpu_layers = request.n_gpu_layers

    return {
        "enabled": llm.is_enabled(),
        "available": llm.available(),
        "model_path": str(llm.model_path) if llm.model_path else None,
        "model_name": llm.model_name,
        "changed": changed,
    }


@app.post("/api/settings/llm/unload")
def llm_unload():
    """Unload the LLM model from RAM to free memory."""
    llm = get_llm_explainer()
    llm.unload()
    return {"status": "ok", "loaded": False}


@app.post("/api/analyze", response_model=AnalyzeResponse)
def analyze_position(request: AnalyzeRequest):
    """Analyze a chess position with Stockfish."""
    engine = get_engine()
    if not engine:
        raise HTTPException(
            status_code=503, 
            detail="Stockfish engine not available. Ensure Stockfish is installed and STOCKFISH_PATH is set."
        )
    
    try:
        result: AnalysisResult = engine.analyse_position(
            fen=request.fen,
            depth=request.depth,
            time_ms=request.time_ms,
            multipv=request.multipv or 1,
            elo=request.elo,
        )
        
        # Determine side to move from FEN ("w"/"b" -> "white"/"black")
        fen_fields = request.fen.split()
        side_to_move = "black" if len(fen_fields) > 1 and fen_fields[1] == "b" else "white"
        eval_for_side = engine.get_evaluation_for_side(result, side_to_move)
        
        # A finished position (checkmate/stalemate) has no best move and Stockfish
        # reports "mate 0". Normalise that so the UI never shows "Mated in 0" or empty lines.
        evaluation_mate = result.evaluation_mate if result.evaluation_mate not in (0, None) else None
        evaluation_cp = result.evaluation_cp if (evaluation_mate is None and result.best_move) else None
        line_payloads = []
        for line in result.all_lines:
            if not line.pv:
                continue
            line_mate = line.score_mate if line.score_mate not in (0, None) else None
            line_cp = line.score_cp if line_mate is None else None
            line_payloads.append(EngineInfoResponse(
                depth=line.depth,
                seldepth=line.seldepth,
                time_ms=line.time_ms,
                nodes=line.nodes,
                nps=line.nps,
                score_cp=line_cp,
                score_mate=line_mate,
                pv=line.pv,
                multipv=line.multipv,
            ))
        
        return AnalyzeResponse(
            fen=result.fen,
            best_move=result.best_move,
            best_move_san=result.best_move_san,
            evaluation_cp=evaluation_cp,
            evaluation_mate=evaluation_mate,
            principal_variation=result.principal_variation,
            depth=result.depth,
            time_ms=result.time_ms,
            nodes=result.nodes,
            all_lines=line_payloads,
            side_to_move=side_to_move,
            evaluation_for_side=eval_for_side,
            expected_points=result.expected_points,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Analysis failed: {str(e)}")


@app.post("/api/analyze/stop")
def stop_position_analysis():
    """Cooperatively stop a running position analysis right away."""
    engine = get_engine()
    if engine:
        engine.request_stop()
        return {"stopped": True}
    return {"stopped": False}


@app.post("/api/accuracy", response_model=AccuracyResponse)
def calculate_accuracy(request: AccuracyRequest):
    """Calculate Lichess-style game and move accuracy from Stockfish evals."""
    start_color = "black" if request.start_color == "black" else "white"
    result = game_accuracy(
        [(position.cp, position.mate) for position in request.positions],
        start_color,
    )
    return AccuracyResponse(
        white=result.white,
        black=result.black,
        moves=result.moves,
        white_win_percent=result.white_win_percent,
    )


@app.post("/api/explain-move")
def explain_move(request: Dict[str, Any]):
    """Explain a move: deterministic brain text instantly, LLM rewrite only if enabled."""
    item = request.get("item") or {}
    player_level = request.get("playerLevel") or item.get("playerLevel") or "intermediate"
    provider = _ai_provider()
    api_pid = _ai_api_provider() if provider == "api" else ""
    api_model = _ai_api_model(api_pid) if provider == "api" else ""
    provider_label = f"api:{api_pid}:{api_model}" if provider == "api" else "local"
    # Coach version prefix: bump it when the brain or prompt changes so old
    # cached notes are not served for the new coach style.
    cache_key = f"aybot-v17|{item.get('fen', '')}|{item.get('ply', '')}|{item.get('san', '')}|{player_level}|{provider_label}"
    enable_llm = bool(request.get("enableLlm"))
    refresh = bool(request.get("refresh"))
    try:
        from app.services.database import init_db, get_cached_explanation, set_cached_explanation
        init_db()
        cached = get_cached_explanation(cache_key)
        if cached is not None and not refresh:
            llm = get_llm_explainer()
            if enable_llm:
                llm.enable()
            return {
                "explanation": cached["explanation"],
                "concepts": cached["concepts"],
                "betterMove": cached["betterMove"],
                "available": llm.available(),
                "llmEnabled": llm.is_enabled(),
                "model": provider_label,
                "pipeline": provider,
            }
        from app.services.fact_sheet import build_fact_sheet
        from app.services.chess_brain import explain
        fact = build_fact_sheet(item, player_level)
        # Always build the brain note from fresh facts.  Stored brain fields
        # can come from an older coach version, so they are only a backup.
        brain = {}
        try:
            brain = explain(fact)
        except Exception:
            brain = {}
        if not brain.get("why"):
            brain = {
                "summary": item.get("brainSummary"),
                "why": item.get("brainWhy"),
                "betterMove": item.get("brainBetterMove"),
                "concepts": item.get("brainConcepts") or [],
                "confidence": item.get("brainConfidence") or item.get("confidence") or "medium",
                "verified": item.get("brainVerified"),
            }
        llm = get_llm_explainer()
        if enable_llm:
            llm.enable()
        # Fast path: deterministic brain text is instant and always available.
        brain_text = brain.get("why") or brain.get("summary") or ""
        if provider == "api":
            # API pipeline: use only the connected API provider. Never fall back
            # to the local model here, so the chosen pipeline is always respected.
            key = ai_model.load_key(api_pid)
            raw_text = ""
            api_text = ""
            if key:
                raw_text = ai_model.rewrite(api_pid, build_prompt(fact, brain, player_level, deep=True), key, model=api_model or None)
                try:
                    from app.services.coach_guard import validate_coach_text
                    api_text = validate_coach_text(raw_text, fact, brain_text, deep=True)
                except Exception:
                    api_text = ""
            if api_text:
                set_cached_explanation(cache_key, api_text, brain.get("concepts", []), brain.get("betterMove"))
                return {
                    "explanation": api_text,
                    "concepts": brain.get("concepts", []),
                    "betterMove": brain.get("betterMove"),
                    "available": True,
                    "llmEnabled": True,
                    "model": provider_label,
                    "pipeline": "api",
                }
            # Never cache a fallback note under the AI key: the next click can
            # try the AI again after a network error, a quota reset or a new key.
            if not key:
                api_error = "No API key is connected in Settings."
            elif not raw_text:
                api_error = "The AI provider did not answer. Showing the standard coach note."
            else:
                api_error = "The AI note failed the fact check, so AyChess shows the standard coach note."
            return {
                "explanation": brain_text,
                "concepts": brain.get("concepts", []),
                "betterMove": brain.get("betterMove"),
                "available": bool(key),
                "llmEnabled": False,
                "model": provider_label,
                "pipeline": "api",
                "apiError": api_error,
            }
        if not llm.is_enabled():
            return {
                "explanation": brain_text,
                "concepts": brain.get("concepts", []),
                "betterMove": brain.get("betterMove"),
                "available": False,
                "llmEnabled": False,
                "model": provider_label,
                "pipeline": "local",
            }
        # Enhanced path: LLM rewrite (only if enabled and model loads).
        text = ""
        local_error = ""
        if not llm.available():
            local_error = "The local AI model is not installed. Add the model file or connect an API key in Settings."
        else:
            text = llm.rewrite(fact, brain, player_level) or ""
            if not text or text == brain_text:
                local_error = "The local AI model did not give a usable note. Showing the standard coach note."
        if not text:
            return {
                "explanation": brain_text,
                "concepts": brain.get("concepts", []),
                "betterMove": brain.get("betterMove"),
                "available": llm.available(),
                "llmEnabled": llm.is_enabled(),
                "model": provider_label,
                "pipeline": "local",
                "localError": local_error,
            }
        set_cached_explanation(cache_key, text, brain.get("concepts", []), brain.get("betterMove"))
        return {
            "explanation": text,
            "concepts": brain.get("concepts", []),
            "betterMove": brain.get("betterMove"),
            "available": llm.available(),
            "llmEnabled": llm.is_enabled(),
            "model": provider_label,
            "pipeline": "local",
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Explain failed: {str(exc)}")


@app.get("/api/database/status")
def database_status():
    from app.services.database import init_db, get_db_stats
    init_db()
    return get_db_stats()


@app.post("/api/database/clear-explanations")
def database_clear_explanations():
    from app.services.database import clear_cached_explanations
    return {"deleted": clear_cached_explanations()}


@app.post("/api/database/reset")
def database_reset():
    from app.services.database import reset_database
    reset_database()
    return {"status": "ok"}


@app.post("/api/review-game")
def review_game(request: ReviewGameRequest):
    """Analyse and classify every ply of a PGN with Stockfish.

    Returns newline-delimited JSON events: progress updates followed by one
    final payload.  The backend owns all final classification decisions.
    """
    engine = get_engine()
    if not engine:
        raise HTTPException(
            status_code=503,
            detail="Stockfish engine not available. Ensure Stockfish is installed and STOCKFISH_PATH is set.",
        )
    depth = max(1, min(99, int(request.depth if request.depth is not None else 20)))
    review_id = (request.reviewId or "").strip() or uuid.uuid4().hex
    cancel_event = threading.Event()
    with _review_jobs_lock:
        previous = _review_cancel_events.get(review_id)
        if previous is not None:
            previous.set()
        _review_cancel_events[review_id] = cancel_event

    def generate():
        events: "queue.Queue[Optional[Dict[str, Any]]]" = queue.Queue()

        def run():
            try:
                review_pgn_game(
                    request.pgn,
                    depth,
                    engine,
                    progress=lambda event: events.put(event),
                    cancel_event=cancel_event,
                )
            except ReviewCancelled:
                events.put({"type": "cancelled", "reviewId": review_id})
            except ValueError as exc:
                events.put({"type": "error", "message": str(exc)})
            except Exception as exc:
                events.put({"type": "error", "message": f"Game review failed: {exc}"})
            finally:
                with _review_jobs_lock:
                    if _review_cancel_events.get(review_id) is cancel_event:
                        _review_cancel_events.pop(review_id, None)
                events.put(None)

        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        try:
            while True:
                event = events.get()
                if event is None:
                    break
                yield json.dumps(event, ensure_ascii=False) + "\n"
        finally:
            # If the client disconnects early, stop the engine work instead of
            # leaving the review running in the background.
            cancel_event.set()

    return StreamingResponse(generate(), media_type="application/x-ndjson")


@app.post("/api/review-game/stop")
def stop_review_game(request: ReviewStopRequest):
    """Cancel one running game review, or all reviews when no id is given."""
    with _review_jobs_lock:
        if request.reviewId:
            event = _review_cancel_events.get(request.reviewId)
            if event is None:
                return {"stopped": False}
            event.set()
            return {"stopped": True}
        events = list(_review_cancel_events.values())
        for event in events:
            event.set()
        return {"stopped": bool(events)}


@app.get("/api/accounts/profile")
def account_profile(platform: str, username: str):
    """Look up one public Chess.com or Lichess account by name."""
    try:
        return get_account_profile(platform, username)
    except AccountError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.message)


@app.get("/api/accounts/games")
def account_games(platform: str, username: str, response: Response, before: Optional[int] = None, limit: Optional[int] = 30, refresh: bool = False):
    """List one page of public account games, newest first."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return get_account_games(platform, username, before=before, limit=limit or 30, refresh=refresh)
    except AccountError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.message)


@app.get("/api/engine/status")
def engine_status():
    """Get engine status and configuration."""
    engine = get_engine()
    return {
        "running": engine is not None,
        "stockfish_path": get_stockfish_path(),
    }


# ---------------------------------------------------------------------------
# OwnBoard API - personal analysis workspace
# ---------------------------------------------------------------------------

class OwnBoardOpeningRequest(BaseModel):
    moves: List[str] = []
    fen: Optional[str] = None


class OwnBoardExplorerRequest(BaseModel):
    fen: str
    moves: Optional[int] = 12
    since: Optional[int] = None
    until: Optional[int] = None
    ratings: Optional[List[int]] = None
    speeds: Optional[List[str]] = None


class OwnBoardAnalyzeRequest(BaseModel):
    fen: str
    depth: Optional[int] = 18
    time_ms: Optional[int] = None
    multipv: Optional[int] = 3


class OwnBoardFenRequest(BaseModel):
    fen: str


class OwnBoardPgnRequest(BaseModel):
    pgn: str


class OwnBoardExportRequest(BaseModel):
    root: Dict[str, Any]
    headers: Optional[Dict[str, Any]] = None


def _invalid_explorer_response(source: str, fen: str, error: str) -> Dict[str, Any]:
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
        "error": error,
        "errorKind": "invalid_fen",
        "errorStatus": None,
    }


@app.get("/api/ownboard/opening/stats")
def ownboard_opening_stats():
    """Report the state of the local Lichess opening database."""
    return get_opening_database().stats()


@app.post("/api/ownboard/opening")
def ownboard_opening(request: OwnBoardOpeningRequest):
    """Recognise the deepest named opening and list local book continuations."""
    moves = [str(move) for move in (request.moves or [])][:1200]
    return get_opening_database().recognise(moves, request.fen)


@app.post("/api/ownboard/validate")
def ownboard_validate(request: OwnBoardFenRequest):
    """Validate a FEN position for the OwnBoard position editor."""
    return validate_fen(request.fen)


@app.post("/api/ownboard/explorer/masters")
def ownboard_explorer_masters(request: OwnBoardExplorerRequest):
    """Professional (masters) opening statistics for the current position."""
    check = validate_fen(request.fen)
    if not check["valid"]:
        return _invalid_explorer_response("masters", request.fen, "Invalid position: " + "; ".join(check["errors"]))
    try:
        return masters_explorer(
            check["fen"],
            moves=request.moves or 12,
            since=request.since,
            until=request.until,
        )
    except Exception as exc:  # defensive: never break the workspace
        response = _invalid_explorer_response("masters", request.fen, f"Explorer request failed: {exc}")
        return response


@app.post("/api/ownboard/explorer/lichess")
def ownboard_explorer_lichess(request: OwnBoardExplorerRequest):
    """Lichess rated-games opening statistics with optional filters."""
    check = validate_fen(request.fen)
    if not check["valid"]:
        return _invalid_explorer_response("lichess", request.fen, "Invalid position: " + "; ".join(check["errors"]))
    try:
        return lichess_explorer(
            check["fen"],
            moves=request.moves or 12,
            since=request.since,
            until=request.until,
            ratings=request.ratings,
            speeds=request.speeds,
        )
    except Exception as exc:
        return _invalid_explorer_response("lichess", request.fen, f"Explorer request failed: {exc}")


@app.post("/api/ownboard/explorer/clear-cache")
def ownboard_explorer_clear_cache():
    clear_explorer_cache()
    return {"cleared": True}


@app.post("/api/ownboard/analyze")
def ownboard_analyze(request: OwnBoardAnalyzeRequest):
    """MultiPV analysis of the current OwnBoard position using Stockfish 19."""
    check = validate_fen(request.fen)
    if not check["valid"]:
        raise HTTPException(status_code=400, detail="Invalid position: " + "; ".join(check["errors"]))
    engine = get_engine()
    if not engine:
        raise HTTPException(
            status_code=503,
            detail="Stockfish engine not available. Ensure Stockfish is installed and STOCKFISH_PATH is set.",
        )
    depth = max(1, min(99, int(request.depth if request.depth is not None else 18)))
    multipv = max(1, min(5, int(request.multipv if request.multipv is not None else 3)))
    time_ms = None
    if request.time_ms is not None:
        time_ms = max(50, min(60000, int(request.time_ms)))
    fen = check["fen"]
    # Ask for at least 3 lines so the board arrows always have the full set,
    # while the Engine panel still shows the number of lines picked there.
    search_multipv = max(multipv, 3)
    try:
        result: AnalysisResult = engine.analyse_position(
            fen=fen,
            depth=depth,
            time_ms=time_ms,
            multipv=search_multipv,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid position: {exc}")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Analysis failed: {exc}")

    lines = []
    for line in result.all_lines[:multipv]:
        pv = list(line.pv or [])[:24]
        if not pv:
            continue
        score_mate = line.score_mate if line.score_mate not in (0, None) else None
        score_cp = line.score_cp if score_mate is None else None
        lines.append({
            "multipv": line.multipv,
            "depth": line.depth or 0,
            "seldepth": line.seldepth,
            "nodes": line.nodes,
            "score_cp": score_cp,
            "score_mate": score_mate,
            "pv": pv,
            "pv_san": convert_pv_to_san(fen, pv),
        })

    evaluation_mate = result.evaluation_mate if result.evaluation_mate not in (0, None) else None
    evaluation_cp = result.evaluation_cp if evaluation_mate is None and result.best_move else None
    arrows = ownboard_arrows(engine, fen, result, depth)
    return {
        "fen": fen,
        "best_move": result.best_move,
        "best_move_san": result.best_move_san,
        "evaluation_cp": evaluation_cp,
        "evaluation_mate": evaluation_mate,
        "principal_variation": result.principal_variation,
        "depth": result.depth,
        "time_ms": result.time_ms,
        "nodes": result.nodes,
        "side_to_move": "black" if fen.split()[1] == "b" else "white",
        "multipv": multipv,
        "lines": lines,
        "bestLines": arrows["bestLines"],
        "threat": arrows["threat"],
    }


@app.post("/api/ownboard/stop")
def ownboard_stop():
    """Cooperatively stop the current Stockfish search (used by OwnBoard's Stop button)."""
    engine = get_engine()
    if engine:
        engine.request_stop()
        return {"stopped": True}
    return {"stopped": False}


@app.post("/api/ownboard/pgn/parse")
def ownboard_pgn_parse(request: OwnBoardPgnRequest):
    """Parse a PGN into a variation tree (comments and NAGs preserved)."""
    try:
        return parse_pgn(request.pgn)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/ownboard/pgn/export")
def ownboard_pgn_export(request: OwnBoardExportRequest):
    """Export an OwnBoard variation tree as PGN."""
    try:
        pgn = export_pgn(request.root, request.headers)
        return {"pgn": pgn}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# Serve the React build in the packaged app and during local development.
if getattr(sys, 'frozen', False):
    FRONTEND_DIST = BASE_DIR / "frontend"
    FRONTEND_PUBLIC = None
else:
    FRONTEND_DIST = BASE_DIR / "dist" / "frontend"
    FRONTEND_PUBLIC = BASE_DIR / "src" / "frontend" / "public"

# Mount chess piece SVGs
pieces_dir = FRONTEND_DIST / "pieces"
if not pieces_dir.exists() and FRONTEND_PUBLIC:
    pieces_dir = FRONTEND_PUBLIC / "pieces"
if pieces_dir.exists():
    app.mount("/pieces", StaticFiles(directory=str(pieces_dir)), name="pieces")

if FRONTEND_DIST.exists():
    # Serve brand PNGs through an explicit static route. The SPA catch-all
    # returns index.html for unknown paths, which otherwise makes <img> render broken.
    branding_dir = FRONTEND_DIST / "branding"
    if not branding_dir.exists() and FRONTEND_PUBLIC:
        branding_dir = FRONTEND_PUBLIC / "branding"
    if branding_dir.exists():
        app.mount("/branding", StaticFiles(directory=str(branding_dir)), name="branding")
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("assets/") or full_path.startswith("pieces/") or full_path.startswith("branding/"):
            raise HTTPException(status_code=404, detail="Not found")
        index_file = FRONTEND_DIST / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return {"error": "Frontend not built"}
else:
    branding_dir = FRONTEND_PUBLIC / "branding"
    if branding_dir.exists():
        app.mount("/branding", StaticFiles(directory=str(branding_dir)), name="branding_dev")
    @app.get("/")
    async def serve_index():
        index_file = FRONTEND_PUBLIC / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return {"message": "AyChess API - Frontend not found"}

    @app.get("/{full_path:path}")
    async def serve_spa_fallback(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("pieces/") or full_path.startswith("branding/"):
            raise HTTPException(status_code=404, detail="Not found")
        index_file = FRONTEND_PUBLIC / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return {"error": "Frontend not found"}


# Graceful shutdown
import atexit
atexit.register(shutdown_engine)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    host = os.environ.get("HOST", "127.0.0.1")
    
    print(f"Starting AyChess on http://{host}:{port}")
    print("Press Ctrl+C to quit")
    uvicorn.run(app, host=host, port=port, log_level="info")
