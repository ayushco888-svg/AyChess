"""Local Lichess opening-name database for OwnBoard.

Data source: https://github.com/lichess-org/chess-openings (CC0).
The merged TSV lives in app/data/openings.tsv and is loaded once, lazily.

Two clearly separate concepts are exposed:
  * opening recognition  -> the deepest named opening that matches the position
  * book continuations   -> moves that appear in at least one named opening line
A recognised name never implies that a later move is a book move.
"""
from __future__ import annotations

import csv
import io
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import chess
import chess.pgn

_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "openings.tsv"


class OpeningDatabase:
    def __init__(self, path: Path = _DATA_PATH):
        self._path = path
        self._lock = threading.Lock()
        self._loaded = False
        self._load_error: Optional[str] = None
        # epd -> (eco, name)
        self._names: Dict[str, Tuple[str, str]] = {}
        # epd -> {uci: {"san", "count", "eco", "name"}}
        self._continuations: Dict[str, Dict[str, Dict[str, Any]]] = {}
        self._entries = 0

    def ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            try:
                self._load()
                self._load_error = None
            except Exception as exc:  # pragma: no cover - guarded by API layer
                self._load_error = str(exc)
            finally:
                self._loaded = True

    def _load(self) -> None:
        if not self._path.exists():
            raise FileNotFoundError(f"Opening dataset not found at {self._path}")
        names: Dict[str, Tuple[str, str]] = {}
        continuations: Dict[str, Dict[str, Dict[str, Any]]] = {}
        entries = 0
        with self._path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, delimiter="\t")
            for row in reader:
                pgn = (row.get("pgn") or "").strip()
                eco = (row.get("eco") or "").strip()
                name = (row.get("name") or "").strip()
                if not pgn or not name:
                    continue
                try:
                    game = chess.pgn.read_game(io.StringIO(pgn))
                except Exception:
                    continue
                if game is None:
                    continue
                board = chess.Board()
                node = game
                moved = False
                while node.variations:
                    child = node.variations[0]
                    move = child.move
                    if move is None or move not in board.legal_moves:
                        break
                    parent_epd = board.epd()
                    san = board.san(move)
                    board.push(move)
                    epd = board.epd()
                    # Only the *final* position of an opening line carries its
                    # name. Intermediate positions are shared by many openings,
                    # so naming them here would let the last parsed line
                    # overwrite every earlier (shallower) opening.
                    if not child.variations:
                        names[epd] = (eco, name)
                    bucket = continuations.setdefault(parent_epd, {})
                    entry = bucket.get(move.uci())
                    if entry is None:
                        bucket[move.uci()] = {
                            "san": san,
                            "count": 1,
                            "eco": eco,
                            "name": name,
                        }
                    else:
                        entry["count"] += 1
                        entry["eco"] = eco
                        entry["name"] = name
                    node = child
                    moved = True
                if moved:
                    entries += 1
        self._names = names
        self._continuations = continuations
        self._entries = entries

    def stats(self) -> Dict[str, Any]:
        self.ensure_loaded()
        return {
            "loaded": self._load_error is None,
            "error": self._load_error,
            "openings": self._entries,
            "positions": len(self._names),
            "dataset": "lichess-org/chess-openings",
        }

    def _lookup(self, board: chess.Board) -> Optional[Tuple[str, str]]:
        return self._names.get(board.epd())

    def _book_moves(self, board: chess.Board) -> List[Dict[str, Any]]:
        bucket = self._continuations.get(board.epd())
        if not bucket:
            return []
        moves: List[Dict[str, Any]] = []
        legal = {move.uci(): move for move in board.legal_moves}
        for uci, data in bucket.items():
            if uci not in legal:
                continue
            moves.append({
                "uci": uci,
                "san": data["san"],
                "count": data["count"],
                "eco": data["eco"],
                "name": data["name"],
            })
        moves.sort(key=lambda item: (-item["count"], item["san"]))
        return moves

    def is_book_move(self, board: chess.Board, move: chess.Move) -> bool:
        """Return True only when this exact move is in a named opening line."""
        self.ensure_loaded()
        if self._load_error:
            return False
        bucket = self._continuations.get(board.epd())
        return bool(bucket and move.uci() in bucket)

    def recognise(self, moves: Optional[List[str]] = None, fen: Optional[str] = None) -> Dict[str, Any]:
        """Return the deepest recognised opening and the local book continuations.

        If ``moves`` is supplied they are replayed from the standard starting
        position (used for normal OwnBoard trees rooted at the start position).
        Otherwise ``fen`` is looked up directly, which also covers transpositions
        and custom starting positions.
        """
        self.ensure_loaded()
        if self._load_error:
            return {
                "available": False,
                "error": f"Opening database could not be loaded: {self._load_error}",
                "recognised": False,
                "eco": None,
                "name": None,
                "matchedPly": None,
                "bookMoves": [],
            }

        board: chess.Board
        matched: Optional[Tuple[str, str]] = None
        matched_ply = 0
        valid_moves = False

        if moves:
            board = chess.Board()
            valid_moves = True
            matched = self._lookup(board)
            for index, uci in enumerate(moves):
                try:
                    move = chess.Move.from_uci(str(uci))
                except ValueError:
                    valid_moves = False
                    break
                if move not in board.legal_moves:
                    valid_moves = False
                    break
                board.push(move)
                hit = self._lookup(board)
                if hit is not None:
                    matched = hit
                    matched_ply = index + 1

        if not moves or not valid_moves:
            if not moves and fen:
                try:
                    board = chess.Board(fen)
                except ValueError:
                    return {
                        "available": True,
                        "recognised": False,
                        "eco": None,
                        "name": None,
                        "matchedPly": None,
                        "bookMoves": [],
                        "error": "Invalid FEN.",
                    }
                matched = self._lookup(board)
                matched_ply = 0 if matched else None
            elif valid_moves:
                pass
            else:
                # Invalid move list: still answer for the supplied FEN if any.
                try:
                    board = chess.Board(fen) if fen else chess.Board()
                except ValueError:
                    board = chess.Board()
                matched = self._lookup(board)
                matched_ply = 0 if matched else None

        book = self._book_moves(board)
        return {
            "available": True,
            "recognised": matched is not None,
            "eco": matched[0] if matched else None,
            "name": matched[1] if matched else None,
            "matchedPly": matched_ply if matched else None,
            "bookMoves": book,
            "position": board.epd(),
            "entries": self._entries,
        }


_db: Optional[OpeningDatabase] = None
_db_lock = threading.Lock()


def get_opening_database() -> OpeningDatabase:
    global _db
    if _db is None:
        with _db_lock:
            if _db is None:
                _db = OpeningDatabase()
    return _db
