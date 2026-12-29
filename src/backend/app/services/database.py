"""Small SQLite store for AyChess.

The app uses one database file for all features. Right now it caches AI
move explanations so the local model does not have to run twice for the
same position.
"""
import json
import os
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, Optional

_DB_LOCK = threading.Lock()


def db_path() -> Path:
    base = os.environ.get("APPDATA")
    root = Path(base) / "AyChess" if base else Path.home() / ".aychess"
    root.mkdir(parents=True, exist_ok=True)
    return root / "aychess.db"


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path()))
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db() -> None:
    with _DB_LOCK:
        conn = _connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ai_explanations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    cache_key TEXT NOT NULL UNIQUE,
                    explanation TEXT NOT NULL,
                    concepts TEXT,
                    better_move TEXT,
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                )
                """
            )
            conn.commit()
        finally:
            conn.close()


def get_cached_explanation(cache_key: str) -> Optional[Dict[str, Any]]:
    with _DB_LOCK:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT explanation, concepts, better_move FROM ai_explanations WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
            if not row:
                return None
            concepts = []
            if row[1]:
                try:
                    concepts = json.loads(row[1])
                except Exception:
                    concepts = []
            return {
                "explanation": row[0],
                "concepts": concepts,
                "betterMove": row[2],
            }
        finally:
            conn.close()


def set_cached_explanation(cache_key: str, explanation: str, concepts=None, better_move=None) -> None:
    with _DB_LOCK:
        conn = _connect()
        try:
            conn.execute(
                """
                INSERT INTO ai_explanations (cache_key, explanation, concepts, better_move)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    explanation = excluded.explanation,
                    concepts = excluded.concepts,
                    better_move = excluded.better_move
                """,
                (cache_key, explanation, json.dumps(concepts or []), better_move),
            )
            conn.commit()
        finally:
            conn.close()


def get_db_stats() -> dict:
    init_db()
    path = db_path()
    with _DB_LOCK:
        conn = _connect()
        try:
            count = conn.execute("SELECT COUNT(*) FROM ai_explanations").fetchone()[0]
        finally:
            conn.close()
    size = path.stat().st_size if path.exists() else 0
    return {
        "path": str(path),
        "sizeBytes": size,
        "tables": {"ai_explanations": count},
    }


def clear_cached_explanations() -> int:
    init_db()
    with _DB_LOCK:
        conn = _connect()
        try:
            cur = conn.execute("DELETE FROM ai_explanations")
            conn.commit()
            return cur.rowcount
        finally:
            conn.close()


def reset_database() -> None:
    with _DB_LOCK:
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(db_path()) + suffix)
            try:
                if p.exists():
                    p.unlink()
            except Exception:
                pass