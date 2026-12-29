"""Book-move oracle for Game Review.

Primary source: the Lichess masters explorer (real over-the-board master games).
A played move is a book move when:

  * it appears in the position's master-game continuations, AND
  * at least ``BOOK_MIN_MASTERS_GAMES`` master games continued with it, AND
  * it accounts for at least ``BOOK_MIN_MASTERS_SHARE`` of the games played
    from that position.

Thresholds are a fixed policy, not tuned per game: a move played by masters
often enough and often *enough relative to the alternatives* is established
theory.  This is the same shape of signal Chess.com uses (a popularity /
quality weighted opening database).

The named-opening-lines dataset bundled with AyChess is kept as an offline
fallback when the explorer is unreachable.  The book phase continues for as
long as the line stays inside the masters' database (the position still has
enough master practice for a later move to qualify as theory), and ends once
the line has left it.  A single non-book move does not end the phase on its
own: master databases are thin on sidelines that are still established theory
(chess.com still calls them Book), while the next position gives the honest
signal that the game has left the book.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

import chess

from app.services.explorer import masters_explorer
from app.services.openings import get_opening_database

# At least this many master games must have continued with the move.
BOOK_MIN_MASTERS_GAMES = 25
# ...and it must be at least this share of all games from the position.
# Kept low enough to cover thinner master databases on established theory
# sidelines (e.g. Scandinavian 2.e5 is 0.36% of masters' answers to 1...d5).
BOOK_MIN_MASTERS_SHARE = 0.0025
# Opening phase cap (plies) — no move after this is labelled book.
BOOK_MAX_PLY = 30


def uci_variants(board: chess.Board, move: chess.Move) -> tuple:
    """Move names to match against the Lichess explorer.

    python-chess writes castling as ``e1g1`` / ``e1c1``.  The Lichess explorer
    writes castling in Chess960 form as ``e1h1`` / ``e1a1``.  Accept both so a
    normal castle is found in the masters database.
    """
    names = [move.uci()]
    try:
        other = board.uci(move, chess960=True)
    except Exception:
        other = None
    if other and other not in names:
        names.append(other)
    return tuple(names)


def _explorer_info(board: chess.Board, move: chess.Move) -> Dict[str, Any]:
    uci = move.uci()
    wanted = set(uci_variants(board, move))
    response = masters_explorer(board.fen(), moves=50)
    if not response.get("available"):
        return {
            "available": False,
            "uci": uci,
            "error": response.get("error"),
        }
    moves = response.get("moves") or []
    total_games = int(response.get("total") or 0)
    played = next((item for item in moves if item.get("uci") in wanted), None)
    if played is None:
        return {
            "available": True,
            "is_book": False,
            "source": "lichess-masters",
            "uci": uci,
            "count": 0,
            "total": total_games,
            "share": 0.0,
            "thresholdGames": BOOK_MIN_MASTERS_GAMES,
            "thresholdShare": BOOK_MIN_MASTERS_SHARE,
        }
    count = int(played.get("total") or 0)
    share = (count / total_games) if total_games else 0.0
    is_book = count >= BOOK_MIN_MASTERS_GAMES and share >= BOOK_MIN_MASTERS_SHARE
    return {
        "available": True,
        "is_book": bool(is_book),
        "source": "lichess-masters",
        "uci": uci,
        "san": played.get("san"),
        "count": count,
        "total": total_games,
        "share": round(share, 4),
        "averageRating": played.get("averageRating"),
        "thresholdGames": BOOK_MIN_MASTERS_GAMES,
        "thresholdShare": BOOK_MIN_MASTERS_SHARE,
    }


def local_book_lookup(board: chess.Board, move: chess.Move) -> Dict[str, Any]:
    """Offline fallback: the bundled named-opening-lines dataset."""
    try:
        database = get_opening_database()
        is_book = database.is_book_move(board, move)
    except Exception:
        is_book = False
    return {
        "is_book": bool(is_book),
        "source": "local-fallback",
        "uci": move.uci(),
    }


class BookClassifier:
    """Stateful per-review book classifier.

    The opening phase stays open while the current position still has at
    least ``BOOK_MIN_MASTERS_GAMES`` master games: a non-book move inside a
    well-practised position (a thin sideline) does not by itself mean the
    game has left theory, and the position reached after that move is what
    shows whether the line still exists in the masters' database.
    """

    def __init__(self) -> None:
        self.phase = True
        self.explorer_ok = True

    def classify(self, board: chess.Board, move: chess.Move, ply: int) -> Dict[str, Any]:
        if not self.phase:
            return {"is_book": False, "source": "out-of-book", "uci": move.uci()}
        if ply > BOOK_MAX_PLY:
            self.phase = False
            return {"is_book": False, "source": "ply-limit", "uci": move.uci()}

        if self.explorer_ok:
            info = _explorer_info(board, move)
            if not info.get("available"):
                # Network / rate limit / authorization failure: remember it and
                # use the local dataset for the rest of this review.
                self.explorer_ok = False
                info = local_book_lookup(board, move)
                info["explorerError"] = "masters explorer unavailable"
            else:
                info.pop("available", None)
        else:
            info = local_book_lookup(board, move)

        if not info.get("is_book"):
            total_games = int(info.get("total") or 0)
            if info.get("source") != "lichess-masters" or total_games < BOOK_MIN_MASTERS_GAMES:
                # Offline fallback, or the position itself has too little
                # master practice to support any theory move from here on.
                self.phase = False
        return info
