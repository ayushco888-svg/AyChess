"""LLM-based rewriter for the deterministic chess brain output.

Uses a local GGUF model from the Model folder.  The model is OPTIONAL and
DISABLED by default: AyChess works perfectly with the deterministic chess
brain alone.  Enable it only if you want natural-language rewrites and have
enough RAM (the 4B model uses ~3 GB).

The model is never bundled inside the executable; it is loaded from disk on
first use and can be unloaded to free RAM.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Dict, Optional

MODEL_POINTER_FILENAME = "selected_model_path.txt"


def _settings_file() -> Path:
    base = os.environ.get("APPDATA")
    root = Path(base) / "AyChess" if base else Path.home() / ".aychess"
    return root / "settings.json"


def _read_settings_json() -> Dict[str, Any]:
    try:
        data = json.loads(_settings_file().read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def _write_settings_json(data: Dict[str, Any]) -> None:
    path = _settings_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _model_pointer_dir() -> Path:
    """Folder that stores selected_model_path.txt."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "Model"
    dev_dir = Path("C:/AyChess/Model")
    if dev_dir.is_dir():
        return dev_dir
    return Path(__file__).resolve().parents[3] / "Model"


def _model_pointer_file() -> Path:
    return _model_pointer_dir() / MODEL_POINTER_FILENAME


def _read_pointer_file() -> str:
    try:
        pointer = _model_pointer_file()
        if pointer.is_file():
            for line in pointer.read_text(encoding="utf-8").splitlines():
                value = line.strip().strip('"')
                if value:
                    return value
    except Exception:
        pass
    return ""


def saved_model_path() -> str:
    """Full path of the selected local .gguf model, if any."""
    data = _read_settings_json()
    raw = data.get("llmModelPath")
    if isinstance(raw, str) and raw.strip():
        return raw.strip().strip('"')
    return _read_pointer_file()


def save_model_path(path_str: str) -> Path:
    """Validate and persist only the chosen .gguf file path."""
    path = validate_gguf_path(path_str)
    resolved = str(path.resolve())
    data = _read_settings_json()
    data["llmModelPath"] = resolved
    data["llmModelName"] = path.name
    _write_settings_json(data)
    pointer = _model_pointer_file()
    pointer.parent.mkdir(parents=True, exist_ok=True)
    pointer.write_text(resolved + "\n", encoding="utf-8")
    return path.resolve()


def clear_saved_model_path() -> None:
    """Remove the saved local model path from settings and the Model folder."""
    data = _read_settings_json()
    changed = False
    for key in ("llmModelPath", "llmModelName"):
        if key in data:
            data.pop(key, None)
            changed = True
    if changed:
        _write_settings_json(data)
    try:
        pointer = _model_pointer_file()
        if pointer.is_file():
            pointer.unlink()
    except Exception:
        pass


def validate_gguf_path(path_str: str) -> Path:
    """Ensure a user-selected path points to an existing .gguf file."""
    cleaned = (path_str or "").strip().strip('"')
    if not cleaned:
        raise ValueError("Choose a .gguf model file.")
    path = Path(cleaned)
    if path.suffix.lower() != ".gguf":
        raise ValueError("Only .gguf model files are supported right now.")
    if not path.is_file():
        raise ValueError("That .gguf file does not exist.")
    return path


def saved_model_name() -> str:
    """File name of the saved local model, if any."""
    p = saved_model_path()
    if p:
        return Path(p).name
    data = _read_settings_json()
    if isinstance(data.get("llmModelName"), str):
        return str(data.get("llmModelName") or "").strip()
    return ""


def _candidate_dirs() -> list:
    """Folders checked when resolving legacy relative paths or listing models."""
    dirs = [
        Path("C:/AyChess/Model"),
        Path(__file__).resolve().parents[3] / "Model",
    ]
    if getattr(sys, "frozen", False):
        dirs.append(Path(sys.executable).parent / "Model")
        dirs.append(Path(sys.executable).parent)
    dirs.append(Path.cwd() / "Model")
    dirs.append(Path.cwd())
    return dirs


def _gguf_files(directory: Path) -> list:
    """All GGUF files in one folder, biggest first."""
    try:
        files = [p for p in directory.iterdir() if p.is_file() and p.suffix.lower() == ".gguf"]
    except OSError:
        return []
    try:
        files.sort(key=lambda p: (-p.stat().st_size, p.name.lower()))
    except OSError:
        files.sort(key=lambda p: p.name.lower())
    return files


def list_model_files() -> list:
    """Return the selected model filename when ready, else an empty list."""
    state = resolve_local_model_state()
    if state["state"] == "ready" and state["name"]:
        return [state["name"]]
    return []


def resolve_local_model_state(explicit_path: Optional[str] = None) -> Dict[str, Any]:
    """Resolve the single local .gguf model state without scanning folders.

    Returns dict with keys: state ('none' | 'ready' | 'missing'), path, name.
    """
    env = os.environ.get("AYCHESS_MODEL_PATH")
    if env and env.strip():
        env_path = Path(env.strip().strip('"'))
        if env_path.suffix.lower() == ".gguf" and env_path.is_file():
            return {"state": "ready", "path": str(env_path), "name": env_path.name}
        return {"state": "missing", "path": str(env_path), "name": env_path.name}

    raw = saved_model_path() if explicit_path is None else (explicit_path or "").strip().strip('"')
    if not raw:
        return {"state": "none", "path": "", "name": ""}

    path = Path(raw)
    if path.suffix.lower() == ".gguf" and path.is_file():
        return {"state": "ready", "path": str(path), "name": path.name}
    return {"state": "missing", "path": raw, "name": path.name}


def find_model_path(model_name: str = "") -> Optional[Path]:
    """Find the active local .gguf model file from env or saved path only.

    If `model_name` is an explicit .gguf file path, validate and return it.
    Otherwise check AYCHESS_MODEL_PATH and the saved path. Never scans folders.
    """
    env = os.environ.get("AYCHESS_MODEL_PATH")
    if env and env.strip():
        env_path = Path(env.strip().strip('"'))
        if env_path.suffix.lower() == ".gguf" and env_path.is_file():
            return env_path
        return None
    cleaned = (model_name or "").strip().strip('"')
    if cleaned:
        p = Path(cleaned)
        if p.is_absolute() and p.suffix.lower() == ".gguf" and p.is_file():
            return p
    state = resolve_local_model_state()
    if state["state"] == "ready" and state["path"]:
        return Path(state["path"])
    return None


def browse_gguf_file() -> str:
    """Open the native Windows file explorer filtered to .gguf files only.

    Returns the selected file path, or an empty string if the user cancelled.
    """
    ps_script = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$owner = New-Object System.Windows.Forms.Form; "
        "$owner.TopMost = $true; "
        "$owner.ShowInTaskbar = $false; "
        "$owner.Opacity = 0; "
        "$dlg = New-Object System.Windows.Forms.OpenFileDialog; "
        "$dlg.Title = 'Select local GGUF model'; "
        "$dlg.Filter = 'GGUF model files (*.gguf)|*.gguf'; "
        "$dlg.CheckFileExists = $true; "
        "$dlg.Multiselect = $false; "
        "$owner.Show(); "
        "$result = $dlg.ShowDialog($owner); "
        "$owner.Close(); "
        "if ($result -eq [System.Windows.Forms.DialogResult]::OK) { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8; Write-Output $dlg.FileName }"
    )
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-Sta", "-Command", ps_script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        creationflags=creationflags,
        timeout=300,
    )
    if proc.returncode != 0:
        err = (proc.stderr or "").strip() or "Could not open file explorer."
        raise RuntimeError(err)
    return (proc.stdout or "").strip()


class LLMExplainer:
    def __init__(self):
        self._lock = threading.Lock()
        self._llm = None
        self._loaded = False
        self._failed = False
        self.enabled = False          # OPT-IN: disabled by default
        self.local_state = "none"     # 'none' | 'ready' | 'missing'
        self.saved_path = ""
        self.model_name = ""
        self.model_path: Optional[Path] = None
        self._apply_resolved_state()
        self.n_threads = 4
        self.n_gpu_layers = 0         # 0 = CPU only
        self.n_ctx = 2048
        self.max_tokens = 400

    def _apply_resolved_state(self) -> None:
        info = resolve_local_model_state()
        new_state = info["state"]
        new_path_str = info["path"]
        new_path = Path(new_path_str) if new_state == "ready" and new_path_str else None
        if self._llm is not None and new_path != self.model_path:
            try:
                del self._llm
            except Exception:
                pass
            self._llm = None
            self._loaded = False
            self._failed = False
        self.local_state = new_state
        self.saved_path = new_path_str
        self.model_path = new_path
        self.model_name = info["name"]

    def refresh_path(self) -> None:
        """Re-check the saved .gguf path when no model is loaded."""
        with self._lock:
            if self._loaded and self.model_path is not None and self.model_path.is_file():
                return
            self._apply_resolved_state()

    def refresh(self) -> None:
        """Re-check the saved .gguf path and re-apply it.

        Unloads the in-memory model if the path changed or became missing.
        """
        with self._lock:
            self._apply_resolved_state()

    def set_model_path(self, path_str: str) -> Dict[str, Any]:
        """Validate, save, and apply a single local .gguf model path."""
        resolved = save_model_path(path_str)
        with self._lock:
            if self._llm is not None:
                try:
                    del self._llm
                except Exception:
                    pass
                self._llm = None
            self._loaded = False
            self._failed = False
            self.local_state = "ready"
            self.saved_path = str(resolved)
            self.model_path = resolved
            self.model_name = resolved.name
        return self.status_dict()

    def clear_model_path(self) -> Dict[str, Any]:
        """Forget the saved local model path and unload any loaded model."""
        clear_saved_model_path()
        with self._lock:
            if self._llm is not None:
                try:
                    del self._llm
                except Exception:
                    pass
                self._llm = None
            self._loaded = False
            self._failed = False
            self._apply_resolved_state()
        return self.status_dict()

    def status_dict(self) -> Dict[str, Any]:
        return {
            "enabled": self.enabled,
            "available": self.local_state == "ready" and self.model_path is not None and self.model_path.is_file(),
            "local_state": self.local_state,
            "model_path": str(self.model_path) if self.model_path else None,
            "saved_path": self.saved_path,
            "model_name": self.model_name,
            "loaded": self._loaded,
        }

    def available(self) -> bool:
        """Model file exists on disk (regardless of enabled state)."""
        if not self._loaded or self.model_path is None or not self.model_path.is_file():
            self.refresh_path()
        return self.local_state == "ready" and self.model_path is not None and self.model_path.is_file()

    def is_enabled(self) -> bool:
        return self.enabled

    def enable(self) -> bool:
        """Turn LLM explanations on. Returns True if model file exists."""
        self.enabled = True
        self._failed = False
        self.refresh_path()
        return self.available()

    def disable(self) -> None:
        """Turn LLM explanations off and unload the model to free RAM."""
        self.enabled = False
        self.unload()

    def unload(self) -> None:
        """Unload the model from RAM immediately."""
        with self._lock:
            if self._llm is not None:
                try:
                    del self._llm
                except Exception:
                    pass
                self._llm = None
            self._loaded = False
            self._failed = False

    def _load(self) -> bool:
        if not self.enabled:
            return False
        if self._loaded:
            return self._llm is not None
        if self._failed:
            return False
        if not self.available():
            self._failed = True
            return False
        try:
            from llama_cpp import Llama
            self._llm = Llama(
                model_path=str(self.model_path),
                n_ctx=self.n_ctx,
                n_threads=self.n_threads,
                n_gpu_layers=self.n_gpu_layers,
                verbose=False,
            )
            self._loaded = True
            return True
        except Exception:
            self._failed = True
            self._llm = None
            return False

    def rewrite(self, fact_sheet: Dict[str, Any], brain: Dict[str, Any],
                player_level: str = "intermediate") -> str:
        """Return a level-appropriate explanation string.

        If LLM is disabled or unavailable, returns the deterministic brain
        text unchanged (fast, zero RAM overhead).
        """
        fallback = brain.get("why") or brain.get("summary") or ""
        if not self.enabled:
            return fallback
        if not self._load():
            return fallback
        try:
            prompt = build_prompt(fact_sheet, brain, player_level, deep=True)
            with self._lock:
                result = self._llm(
                    prompt,
                    max_tokens=self.max_tokens,
                    temperature=0.3,
                    stop=None,
                )
            text = result["choices"][0]["text"].strip()
            if "</think>" in text:
                text = text.split("</think>")[-1].strip()
            elif "<think>" in text:
                text = text.split("<think>")[0].strip()
            try:
                from app.services.coach_guard import validate_coach_text
                # The local model now uses the same deep teaching tier as the
                # API pipeline, so its note can explain the idea, not only the
                # event.
                text = validate_coach_text(text, fact_sheet, fallback, deep=True)
            except Exception:
                text = text if text else ""
            return text if text else fallback
        except Exception:
            return fallback


def build_prompt(fact_sheet: Dict[str, Any], brain: Dict[str, Any],
                 player_level: str = "intermediate", deep: bool = False) -> str:
    """Build the shared AyBot coach prompt from the chess facts.

    ``deep=True`` is the AI-explanation tier: it adds the positional layer
    (weak squares, structure, freedom), the best-line story, the
    counterfactual and the named principles, and asks for a teaching note of
    two to five sentences.  The compact mode stays for small local models.
    """
    level_words = {
        "beginner": "a beginner who is still learning the pieces",
        "novice": "a new player who wants clear, simple notes",
        "intermediate": "a club player who knows basic tactics",
        "advanced": "a strong club player",
        "grandmaster": "a strong player",
    }.get(player_level, "a club player")
    facts = []
    san = fact_sheet.get("san") or "this move"
    from app.services.fact_sheet import _mover_side
    side = _mover_side(fact_sheet) or "the player"
    side_word = "White" if str(side).lower() == "white" else ("Black" if str(side).lower() == "black" else str(side))
    other_word = "Black" if side_word == "White" else "White"
    facts.append(f"The player is {side_word}. In the note, 'you' means {side_word} and 'the opponent' means {other_word}.")
    facts.append(f"Move played: {san} by {side_word}.")
    if fact_sheet.get("phase"):
        facts.append(f"Game phase: {fact_sheet.get('phase')}.")
    board_map = fact_sheet.get("boardMap") or {}
    if isinstance(board_map, dict) and (board_map.get("you") or board_map.get("opponent")):
        facts.append("Your pieces after the move: " + ", ".join(board_map.get("you") or []) + ".")
        facts.append("Opponent pieces after the move: " + ", ".join(board_map.get("opponent") or []) + ".")
    elif fact_sheet.get("fenAfter"):
        facts.append(f"Board after the move: {fact_sheet.get('fenAfter')}.")
    bcolors = fact_sheet.get("bishopColors")
    if isinstance(bcolors, dict):
        for label, key in (("Your bishops", "you"), ("Opponent bishops", "opponent")):
            entry = bcolors.get(key) or {}
            parts = []
            if entry.get("light"):
                parts.append("light-squared on " + ", ".join(entry["light"]))
            if entry.get("dark"):
                parts.append("dark-squared on " + ", ".join(entry["dark"]))
            if parts:
                facts.append(f"{label}: " + "; ".join(parts) + ".")
    for text in (fact_sheet.get("blockedRays") or [])[:3]:
        facts.append(f"Blocked attack line: {text}.")
    if fact_sheet.get("label"):
        facts.append(f"Grade: {fact_sheet.get('label')}.")
    piece = fact_sheet.get("movedPiece")
    frm = fact_sheet.get("fromSquare")
    to = fact_sheet.get("toSquare")
    if fact_sheet.get("isCastle"):
        facts.append("The move is castling.")
    elif piece and to:
        facts.append(f"The {piece} moves from {frm} to {to}." if frm else f"The {piece} moves to {to}.")
    if fact_sheet.get("capturedPiece"):
        facts.append(f"It captures the {fact_sheet.get('capturedPiece')} on {to}.")
    if fact_sheet.get("isPromotion"):
        facts.append("It is a pawn promotion.")
    if fact_sheet.get("givesCheck"):
        facts.append("It gives check.")
    if fact_sheet.get("positionEval"):
        facts.append(f"After the move the position is {fact_sheet.get('positionEval')} for the player.")
    ev_before = fact_sheet.get("evalBeforeWord")
    ev_after = fact_sheet.get("evalAfterWord")
    if ev_before or ev_after:
        facts.append(
            f"Evaluation trend for the player: before the move the position was "
            f"{ev_before or 'unclear'}, and after the move it is {ev_after or 'unclear'}."
        )
    if fact_sheet.get("materialWord"):
        facts.append(f"Material: {fact_sheet.get('materialWord')}.")
    best_san = fact_sheet.get("bestMoveSan")
    if best_san and not fact_sheet.get("playedBestMove"):
        facts.append(f"Best move: {best_san}.")
    elif best_san:
        facts.append(f"The played move is the best move ({best_san}).")
    best_line = fact_sheet.get("bestLineSan") or []
    if best_line:
        facts.append("Best line: " + " ".join(str(m) for m in best_line[:5]) + ".")
    best_desc = fact_sheet.get("bestMoveDescription")
    if best_desc and not fact_sheet.get("playedBestMove"):
        facts.append(f"What the best move does: {best_desc}.")
    sac = fact_sheet.get("sacrifice") or {}
    if sac.get("is_sacrifice"):
        facts.append("It offers material on purpose (a sacrifice).")
    if fact_sheet.get("openingName"):
        facts.append(f"Opening: {fact_sheet.get('openingName')}.")
    octx = fact_sheet.get("openingContext") if isinstance(fact_sheet.get("openingContext"), dict) else {}
    if octx.get("base"):
        facts.append(f"Opening name after this move: {octx.get('name') or octx.get('base')}.")
    if octx.get("transition") and octx.get("previousBase") and octx.get("base"):
        facts.append(f"Opening change: the game was the {octx.get('previousBase')}, and this move turns it into the {octx.get('base')}.")
    elif octx.get("entered") and octx.get("base"):
        facts.append(f"This move enters the {octx.get('base')}.")
    elif octx.get("variationChange") and octx.get("base") and octx.get("variation"):
        facts.append(f"Opening: still the {octx.get('base')}, now the {octx.get('variation')} line.")
    if fact_sheet.get("openingBook"):
        facts.append("This is a book move.")
    if fact_sheet.get("threatSan"):
        facts.append(f"Opponent's threat: {fact_sheet.get('threatSan')}.")
    if fact_sheet.get("terminalAfter"):
        facts.append(f"Game result after the move: {fact_sheet.get('terminalAfter')}.")
    if fact_sheet.get("forcedMove"):
        facts.append("Forced move: this was the player's only legal move.")
    if fact_sheet.get("mateInOne"):
        facts.append("The move is checkmate in one.")
    fm = fact_sheet.get("forcedMate") if isinstance(fact_sheet.get("forcedMate"), dict) else {}
    if fm.get("available") and fm.get("in"):
        line_txt = " ".join(str(m) for m in (fm.get("line") or []))
        if fm.get("kept"):
            facts.append(f"Forced mate: the player has a forced mate in {fm.get('in')} moves."
                         + (f" Engine line: {line_txt}." if line_txt else ""))
        elif fm.get("missed"):
            facts.append(f"The player had a forced mate in {fm.get('in')} moves, but did not play it."
                         + (f" Engine line: {line_txt}." if line_txt else ""))
    if fm.get("allowed") and fm.get("allowedIn"):
        facts.append(f"The opponent now has a forced mate in {fm.get('allowedIn')} moves.")
    # Concrete board facts (tactics, hanging pieces, king safety, pawns).
    # Keep exact squares and bishop colors in the FACTS so the model never has
    # to guess which piece is on which square.
    for label, key in (("Tactic created by this move", "motifsCreated"),
                       ("What this move lets the opponent do", "motifsAllowed"),
                       ("Tactic the better move had", "motifsMissed"),
                       ("Piece in danger after this move", "hangingAfter")):
        for text in (fact_sheet.get(key) or [])[:3]:
            facts.append(f"{label}: {text}.")
    bfacts = fact_sheet.get("boardFacts") if isinstance(fact_sheet.get("boardFacts"), dict) else {}
    exchange_facts = fact_sheet.get("exchangeSequences")
    if not exchange_facts:
        exchange_facts = [
            e.get("text") for e in (bfacts.get("exchangeSequences") or [])
            if isinstance(e, dict) and e.get("text")
        ]
    for text in (exchange_facts or [])[:2]:
        facts.append(
            f"Capture exchange after this move: {text}. Follow the whole line to "
            "its end and give its net result."
        )
    best_exchange_facts = fact_sheet.get("bestExchangeSequences") or []
    if not best_exchange_facts:
        best_exchange_facts = [
            e.get("text") for e in (bfacts.get("bestExchangeSequences") or [])
            if isinstance(e, dict) and e.get("text")
        ]
    for text in (best_exchange_facts or [])[:1]:
        facts.append(f"Capture exchange after the best move: {text}.")
    reply = fact_sheet.get("reply") if isinstance(fact_sheet.get("reply"), dict) else {}
    reply_said = False
    if fact_sheet.get("isCapture") and fact_sheet.get("capturedPiece"):
        if reply.get("takesBack"):
            facts.append(f"The opponent's best reply is {reply.get('san')}, which takes back. This is a trade.")
            reply_said = True
        elif fact_sheet.get("wonMaterial"):
            facts.append("The capture wins material: the opponent cannot take back safely.")
        else:
            facts.append(f"The move captures the {fact_sheet.get('capturedPiece')}.")
    elif reply.get("isCapture") and reply.get("capturedPiece"):
        facts.append(f"The opponent's best reply is {reply.get('san')}, which wins your {reply.get('capturedPiece')}.")
        reply_said = True
    if fact_sheet.get("movedWasAttacked"):
        facts.append("Before this move the moved piece was under attack.")
    if fact_sheet.get("givesDoubledPawns"):
        facts.append("This move gives the opponent doubled pawns.")
    bf = fact_sheet.get("boardFacts") or {}
    if isinstance(bf, dict) and bf.get("available"):
        ks = (bf.get("kingSafety") or {}).get("mover") or {}
        if ks.get("exposed"):
            facts.append("Your king is exposed: the pawn shield is thin and a file is open near the king.")
        passed = ((bf.get("pawns") or {}).get("mover") or {}).get("passedPawns") or []
        if passed:
            facts.append(f"You have a passed pawn on {passed[0].get('square')}.")
        if (fact_sheet.get("opponentKingAttackers") or 0) >= 2:
            facts.append("You have several pieces aimed near the opponent's king, so the enemy king is under real pressure.")
        if (fact_sheet.get("ownKingAttackers") or 0) >= 2:
            facts.append("The opponent has several pieces aimed near your king.")
        if fact_sheet.get("ownKingCastled") and fact_sheet.get("ownKingShield") == 0:
            facts.append("Your castled king has no pawn shield.")
        elif fact_sheet.get("ownKingCastled") and fact_sheet.get("ownKingShield") == 1:
            facts.append("Your castled king has only one pawn shield.")
    reply_san = fact_sheet.get("opponentReplySan")
    if reply_san and not reply_said:
        facts.append(f"The opponent's best reply is {reply_san}.")
    reply_desc = fact_sheet.get("replyDescription")
    if reply_desc and not reply_said:
        facts.append(f"What the opponent's best reply does: {reply_desc}.")
    for label, key in (("Loose opponent piece your move attacks", "looseEnemy"),
                       ("Piece your moved piece attacks now", "movedAttacks")):
        for text in (fact_sheet.get(key) or [])[:2]:
            facts.append(f"{label}: {text}.")
    if fact_sheet.get("movedDevelops"):
        facts.append("The move develops a piece or castles.")
    if fact_sheet.get("opponentKingExposed"):
        facts.append("The opponent's king is exposed: the pawn shield is thin and a file is open near the king.")
    verdict = fact_sheet.get("gradeVerdict") if isinstance(fact_sheet.get("gradeVerdict"), dict) else {}
    if verdict:
        if verdict.get("before") or verdict.get("after"):
            b = verdict.get("before") or "unknown"
            a = verdict.get("after") or "unknown"
            facts.append(f"Position for the player before the move: {b}. After the move: {a}.")
        issue = verdict.get("issue") if isinstance(verdict.get("issue"), dict) else None
        if issue and issue.get("text"):
            facts.append(f"The real problem with this move: {issue.get('text')}.")
        if verdict.get("credit"):
            facts.append(f"The good point of this move: {verdict.get('credit')}.")
        if verdict.get("missed"):
            facts.append(f"What the better move did: {verdict.get('missed')}.")
        if verdict.get("reason"):
            facts.append(f"Why the grade is {fact_sheet.get('label')}: {verdict.get('reason')}")
        if verdict.get("consequence"):
            facts.append(f"How the position changed: {verdict.get('consequence')}")
        if verdict.get("position"):
            facts.append(f"Position note: {verdict.get('position')}")
    if deep:
        # Deep tier facts: structure, weak squares, freedom, the future.
        for sq in (fact_sheet.get("weakSquaresEnemy") or [])[:2]:
            facts.append(f"Weak square you could use: {sq} (no opponent pawn can ever challenge it).")
        for sq in (fact_sheet.get("weakSquaresOwn") or [])[:2]:
            facts.append(f"Your own weak square: {sq} (an enemy piece could plant itself there).")
        for text in (fact_sheet.get("backwardPawns") or [])[:2]:
            facts.append(f"Weak pawn: {text}.")
        for sq in (fact_sheet.get("protectedPassers") or [])[:2]:
            facts.append(f"You have a protected passed pawn on {sq}.")
        islands = fact_sheet.get("pawnIslands")
        if isinstance(islands, int) and islands >= 3:
            facts.append("Your pawns are split into several islands that cannot defend each other.")
        for sq in (fact_sheet.get("badBishops") or [])[:2]:
            facts.append(f"Your bishop on {sq} is blocked behind its own pawns (a bad bishop).")
        for sq in (fact_sheet.get("semiOpenRooks") or [])[:2]:
            facts.append(f"Your rook on {sq} stands on a half-open file.")
        for sq in (fact_sheet.get("openFileRooks") or [])[:2]:
            facts.append(f"Your rook on {sq} controls an open file.")
        for sq in (fact_sheet.get("outposts") or [])[:2]:
            facts.append(f"Your knight on {sq} sits on a strong square (an outpost).")
        if fact_sheet.get("spaceWord"):
            facts.append(f"Room: {fact_sheet.get('spaceWord')}.")
        if fact_sheet.get("mobilityWord"):
            facts.append(f"Freedom: {fact_sheet.get('mobilityWord')}.")
        if fact_sheet.get("centerWord"):
            facts.append(f"Center: {fact_sheet.get('centerWord')}.")
        for text in (fact_sheet.get("stuckDefenders") or [])[:2]:
            facts.append(f"Stuck defender: {text}.")
        for text in (fact_sheet.get("enemyStuckDefenders") or [])[:2]:
            facts.append(f"Enemy piece tied down: {text}.")
        story = fact_sheet.get("bestLineStory") or []
        if story:
            facts.append("The best line, step by step: " + "; ".join(str(s) for s in story) + ".")
        for text in (fact_sheet.get("counterfactual") or [])[:2]:
            facts.append(f"{text}.")
        principles = [p for p in (fact_sheet.get("principles") or []) if isinstance(p, dict)]
        if principles:
            listed = "; ".join(f"{p.get('principle')} — {p.get('lesson')}" for p in principles[:3])
            facts.append(f"PRINCIPLES that fit this position (teach at most one, in your own words): {listed}.")
    brain_text = (brain.get("why") or brain.get("summary") or "").strip()
    persona = (
        "You are AyBot, the chess coach inside AyChess.\n"
        "Who you are: curious, analytical, calm, and a little chaotic. You love to find how things "
        "work under the surface. You talk like a sharp friend who sees the board clearly. "
        "You are never a hype machine, and never an engine.\n\n"
        f"The reader is {level_words}.\n\n"
    )
    shared_rules = (
        "- Sound like a person, not a form. Vary your opening words. Do not start every note the same way.\n"
        "- First say what really happened in this move: the piece, the tactic, the problem, or the good point.\n"
        "- Then say why the move got this grade, using the WHY THE GRADE and HOW THE POSITION CHANGED facts.\n"
        "- Do not name a square every time. Say 'your bishop', not 'your bishop on b5', when the piece is clear.\n"
        "  Name a square only when it really helps the reader.\n"
        "- Book moves: teach the opening in simple words. Say which opening it is and one basic idea.\n"
        "  Do not talk about tactics in the opening. If the opening changes (a transposition), say which\n"
        "  opening it was and which one it becomes.\n"
        "- Captures and trades: if pieces are just taken and taken back, say it simply. Do not invent a tactic.\n"
        "- When FACTS gives a capture exchange (a line such as Bxe5 dxe5 Nxe5), follow every capture\n"
        "  to the end and state the net result. Never say a piece is won outright when a recapture\n"
        "  takes it back; say what the whole exchange wins.\n"
        "- Bad moves: give the real reason and what it leads to (a loose piece, a fork, a lost pawn, a lost attack).\n"
        "- Good moves in a hard position: say that the move saves or holds the game.\n"
        "- Use only the FACTS below. Do not invent moves, pieces, squares, tactics or threats.\n"
        "- Never name a square or a piece that is not in the FACTS or in the piece lists.\n"
        "- Copy each piece's exact type (bishop, knight, rook, queen, pawn, king) and bishop square color\n"
        "  (light-squared or dark-squared) directly from the FACTS. Never swap bishop and knight.\n"
        "- Knights jump: never say you blocked, screened, or stepped in front of a knight, and never say\n"
        "  a knight pins, skewers, or stands behind the king on a line or diagonal.\n"
        "- A bishop attacks along diagonals only; a rook attacks along files and ranks only. Never say\n"
        "  a bishop attacks a square off its diagonal, or a rook attacks a square off its file or rank.\n"
        "- Say 'your' only for the player's pieces, and 'the opponent' only for the other side.\n"
        "- Name a move only if it is in the FACTS (the played move, the best move, the best line,\n"
        "  or the opponent's best reply).\n"
        "- No numbers or percentages, except a mate distance from the FACTS such as 'mate in 2'. "
        "No words like eval, engine, Stockfish, winning chances, centipawn.\n"
        "- No idioms and no slang. Use words a school student understands.\n"
        "- If a better move exists, you may name it in a few words.\n"
        "- Tone: calm for Best and Excellent; real interest for Great and Brilliant; honest and calm "
        "for Mistake and Inaccuracy; no lecture for Miss and Blunder. A dry joke is fine only if it is "
        "very easy to understand, and only sometimes.\n"
        "- Do not repeat the move notation at the start.\n"
    )
    if deep:
        intro = "Write a deep coach note about this move in the game review. Rules:\n"
        length_rules = (
            "- Simple English. Short words, clear sentences. One idea per sentence.\n"
            "- Two to five sentences. Usually 40 to 90 words. You may go up to about 120 words when the\n"
            "  position is rich (a combination, a structural fight, a forced line).\n"
            "- Teach, do not only report. Think like a strong coach: connect cause and effect in this\n"
            "  exact position. When the facts allow it, follow this shape:\n"
            "  what happened, why it matters (name a principle from the PRINCIPLES fact in your own words\n"
            "  when one fits), what changed in the position, what could come next (the threat, the weak\n"
            "  square that stays weak, the piece that stays stuck), and what to prefer instead.\n"
            "- When a better move exists, compare it with the played move: say what the best move does\n"
            "  and why that idea is better, using the FACTS.\n"
            "- Explain the reason behind the reason: do not only name a loose piece, say which piece\n"
            "  stopped guarding it or which line opened. Use only links the FACTS support.\n"
            "  Never force all the parts: use only what the facts support.\n"
        )
        examples = (
            "Examples of the deep style. The squares in these examples are NOT from this game:\n"
            "Blunder (positional): Careful: the knight on f3 was the only guard of the h2 pawn, and once "
            "it leaves, the opponent's rook takes it for free. Rooks belong on open files, and that rook "
            "already eyes your king. You were clearly better, and now your king stands alone.\n"
            "Mistake (structure): The pawn push looks natural, but it opens a hole on e5 that no pawn can "
            "ever challenge. The opponent's knight wants that square: from there it hits the queen and "
            "the king at once. Weak squares are forever, so keep the pawns together. Bf4 kept the "
            "position closed and your advantage safe.\n"
            "Good (freedom): Fine move: the knight slips out of the pin and hits the loose rook on d2. "
            "That rook cannot run, because it is stuck guarding the bishop behind it. A loose piece and "
            "a tied piece in one picture, and that is why this move keeps you in the game.\n\n"
        )
        draft_line = f"AyBot's own short draft (a hint of the tone; go deeper than it, keep every chess fact): {brain_text}\n\n"
    else:
        intro = "Write one short note about the move in the game review. Rules:\n"
        length_rules = (
            "- Simple English. Short words, short sentences. One idea per sentence.\n"
            "- One or two sentences. Usually 22 words or less. You may use up to 40 words when the idea "
            "really needs it (a trade, a combination, a forced line).\n"
        )
        examples = (
            "Examples of the style. The squares in these examples are NOT from this game:\n"
            "Blunder: That is a blunder: the opponent's pawn attacks your bishop, and no piece defends it. You were winning, and now you are losing.\n"
            "Mistake: Careful: the opponent's knight attacks your rook. It hands the opponent a real chance to take over.\n"
            "Miss: You had a real chance here: with Nd6, your knight forks the queen and rook. You were better, and now the game is equal.\n"
            "Inaccuracy: Not exact: you were better, and now the game is equal. Nxe5 was the move to play.\n"
            "Great: Nice find: your knight forks the queen and rook. You were in trouble, and this move keeps you in the game.\n"
            "Brilliant: What a find: your bishop pins the knight to the king. It is the only move that works, and the sacrifice is worth it.\n"
            "Best: Exactly right: you castle and bring your king to safety.\n"
            "Best (forced mate): Exactly right. You have a forced mate in 2: Qb7 Ka4 Qa6#.\n"
            "Excellent: Solid move: your bishop attacks the opponent's bishop. It keeps your winning position almost intact.\n"
            "Good: Fine move: you trade your knight for the knight. You were in a hard spot, and this move keeps you fighting.\n"
            "Book: Book move: this is the most popular first move in chess. Your pawn takes the center and opens lines for your queen and bishop.\n"
            "Book (transposition): Book move: this was the King's Pawn Game, and now it turns into the Sicilian Defense.\n\n"
        )
        draft_line = f"AyBot's own draft (keep its idea and facts, you may improve the words): {brain_text}\n\n"
    return (
        persona
        + intro
        + length_rules
        + shared_rules
        + "\n"
        + examples
        + "FACTS:\n" + "\n".join(f"- {f}" for f in facts) + "\n\n"
        + draft_line
        + "Coach note:"
    )


_llm_singleton: Optional[Any] = None
_llm_lock = threading.Lock()


def get_llm_explainer() -> Any:
    global _llm_singleton
    with _llm_lock:
        if _llm_singleton is not None:
            return _llm_singleton
        import json
        from pathlib import Path
        settings_file = Path(__file__).resolve().parents[3] / "src" / "backend" / "app" / "settings.json"
        provider = "local"
        api_key = ""
        model = "inferdex/deepseek-v4.1-flash-1214-eco"
        base_url = "https://inferdex.dev/v1"
        if settings_file.exists():
            try:
                settings = json.loads(settings_file.read_text(encoding="utf-8"))
                provider = settings.get("llm_provider", "local")
                api_key = settings.get("llm_api_key", "")
                model = settings.get("llm_model", "inferdex/deepseek-v4.1-flash-1214-eco")
                base_url = settings.get("llm_base_url", "https://inferdex.dev/v1")
            except Exception:
                pass
        if provider == "inferdex":
            _llm_singleton = APILLMExplainer(provider="inferdex", api_key=api_key, model=model, base_url=base_url)
        else:
            _llm_singleton = LLMExplainer()
        return _llm_singleton


class APILLMExplainer:
    """Cloud LLM provider via OpenAI-compatible API (InferDex, Groq, OpenAI, Gemini, etc)."""

    def __init__(self, provider: str = "inferdex", api_key: str = "",
                 model: str = "inferdex/deepseek-v4.1-flash-1214-eco",
                 base_url: str = "https://inferdex.dev/v1"):
        self.provider = provider
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")

    def available(self) -> bool:
        return bool(self.api_key)

    def rewrite(self, fact_sheet: Dict[str, Any], brain: Dict[str, Any],
                player_level: str = "intermediate") -> str:
        fallback = brain.get("why") or brain.get("summary") or ""
        if not self.api_key:
            return fallback

        import httpx

        # Same shared prompt and guard as the API pipeline in main.py: the
        # full fact sheet (square-verified, no raw numbers) and the deep
        # coach-note tier.
        prompt = "/no_think\n" + build_prompt(fact_sheet, brain, player_level, deep=True)

        try:
            url = f"{self.base_url}/chat/completions"
            headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
            body = {
                "model": self.model or "inferdex/deepseek-v4.1-flash-1214-eco",
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 400,
                "temperature": 0.3,
            }
            with httpx.Client(timeout=30.0) as client:
                r = client.post(url, headers=headers, json=body)
                r.raise_for_status()
                data = r.json()
            text = data["choices"][0]["message"]["content"].strip()
            if not text:
                return fallback
            try:
                from app.services.coach_guard import validate_coach_text
                text = validate_coach_text(text, fact_sheet, fallback, deep=True)
            except Exception:
                pass
            return text if text else fallback
        except Exception:
            return fallback