"""Chess position / PGN helpers for OwnBoard.

Uses python-chess as the single source of truth for legality, FEN validation,
SAN/UCI conversion and PGN (with variations + comments + NAGs) parsing.
"""
from __future__ import annotations

import io
import re
from typing import Any, Dict, List, Optional

import chess
import chess.pgn

START_FEN = chess.STARTING_FEN

# Hard limits so imported input can never exhaust memory or the call stack.
MAX_TREE_NODES = 20000
MAX_PGN_CHARS = 2_000_000
MAX_PLY = 1200

_STATUS_MESSAGES = [
    (chess.STATUS_EMPTY, "The board is empty."),
    (chess.STATUS_NO_WHITE_KING, "White has no king. Add one."),
    (chess.STATUS_NO_BLACK_KING, "Black has no king. Add one."),
    (chess.STATUS_TOO_MANY_KINGS, "There are too many kings on the board."),
    (chess.STATUS_TOO_MANY_WHITE_PAWNS, "White has more than 8 pawns."),
    (chess.STATUS_TOO_MANY_BLACK_PAWNS, "Black has more than 8 pawns."),
    (chess.STATUS_PAWNS_ON_BACKRANK, "A pawn cannot stand on the first or eighth rank."),
    (chess.STATUS_TOO_MANY_WHITE_PIECES, "White has more than 16 pieces."),
    (chess.STATUS_TOO_MANY_BLACK_PIECES, "Black has more than 16 pieces."),
    (chess.STATUS_INVALID_EP_SQUARE, "The en passant square is not correct for this position."),
    (chess.STATUS_OPPOSITE_CHECK, "The side that is not to move is in check."),
    (chess.STATUS_TOO_MANY_CHECKERS, "The side to move is in check from too many pieces."),
    (chess.STATUS_IMPOSSIBLE_CHECK, "The check is not possible in a real game."),
    (chess.STATUS_BAD_CASTLING_RIGHTS, "Castling is on, but the king and rook are not on their start squares."),
]

_IGNORED_STATUS = (
    getattr(chess, "STATUS_RACE_CHECK", 0)
    | getattr(chess, "STATUS_RACE_MATERIAL", 0)
    | getattr(chess, "STATUS_RACE_OVER", 0)
)


def validate_fen(fen: str) -> Dict[str, Any]:
    """Validate a FEN string and return structured, human-readable feedback."""
    if not isinstance(fen, str) or not fen.strip():
        return {"valid": False, "errors": ["Enter a position code (FEN)."], "warnings": [], "fen": None}
    text = " ".join(fen.strip().split())
    try:
        board = chess.Board(text)
    except ValueError:
        return {"valid": False, "errors": ["This position code is not valid. Check the text and try again."], "warnings": [], "fen": None}

    errors: List[str] = []
    status = board.status() & ~_IGNORED_STATUS
    if status:
        for flag, message in _STATUS_MESSAGES:
            if status & flag and message not in errors:
                errors.append(message)
        # STATUS_IMPOSSIBLE_CHECK is often set together with TOO_MANY_CHECKERS;
        # only show it on its own when nothing else explained it.
        if not errors:
            errors.append("This position is not possible in a real game.")

    warnings: List[str] = []
    halfmove = board.halfmove_clock
    fullmove = board.fullmove_number
    if fullmove < 1:
        errors.append("The move number must be 1 or more.")
    if halfmove < 0:
        errors.append("Moves since capture cannot be negative.")
    if board.is_checkmate():
        warnings.append("This position is checkmate.")
    elif board.is_stalemate():
        warnings.append("This position is stalemate.")
    elif board.is_insufficient_material():
        warnings.append("Neither side has enough pieces to checkmate.")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "fen": board.fen(),
        "sideToMove": "white" if board.turn == chess.WHITE else "black",
        "isCheck": board.is_check(),
        "isCheckmate": board.is_checkmate(),
        "isStalemate": board.is_stalemate(),
        "isInsufficientMaterial": board.is_insufficient_material(),
    }


def convert_pv_to_san(fen: str, uci_moves: List[str]) -> List[str]:
    """Convert a UCI principal variation to SAN, stopping at the first illegal move."""
    try:
        board = chess.Board(fen)
    except ValueError:
        return []
    result: List[str] = []
    for uci in uci_moves or []:
        try:
            move = chess.Move.from_uci(str(uci))
        except ValueError:
            break
        if move not in board.legal_moves:
            break
        result.append(board.san(move))
        board.push(move)
    return result


def _build_tree(node: chess.pgn.GameNode, board: chess.Board, counter: List[int]) -> List[Dict[str, Any]]:
    children: List[Dict[str, Any]] = []
    for variation in node.variations:
        move = variation.move
        if move is None or move not in board.legal_moves:
            continue
        counter[0] += 1
        if counter[0] > MAX_TREE_NODES:
            raise ValueError("This PGN contains too many moves to import.")
        san = board.san(move)
        board.push(move)
        entry = {
            "san": san,
            "uci": move.uci(),
            "fen": board.fen(),
            "comment": variation.comment or "",
            "nags": sorted(str(int(nag)) for nag in variation.nags if str(nag).isdigit()),
            "children": _build_tree(variation, board, counter),
        }
        board.pop()
        children.append(entry)
    return children


def parse_pgn(pgn: str) -> Dict[str, Any]:
    """Parse a PGN (keeping variations, comments and NAGs) into a JSON tree."""
    if not isinstance(pgn, str) or not pgn.strip():
        raise ValueError("Paste a PGN game first.")
    if len(pgn) > MAX_PGN_CHARS:
        raise ValueError("This PGN is too large to import.")
    try:
        game = chess.pgn.read_game(io.StringIO(pgn))
    except Exception as exc:  # parser can raise on badly broken text
        raise ValueError(f"Could not read this PGN: {exc}") from exc
    if game is None:
        raise ValueError("Could not find a game in this PGN.")

    board = game.board()
    try:
        children = _build_tree(game, board, [0])
    except RecursionError as exc:
        raise ValueError("This PGN is too deeply nested to import.") from exc

    if not children:
        details = "; ".join(str(err) for err in game.errors[:3]) if game.errors else ""
        raise ValueError("This PGN contains no legal moves." + (f" {details}" if details else ""))

    headers = {str(key): str(value) for key, value in game.headers.items()}
    warnings = [str(err) for err in game.errors[:5]]
    return {
        "headers": headers,
        "root": {
            "fen": board.fen(),
            "children": children,
        },
        "warnings": warnings,
    }


def _add_children(parent_node: chess.pgn.GameNode, board: chess.Board, children: Any, counter: List[int], depth: int) -> None:
    if children is None:
        return
    if not isinstance(children, list):
        raise ValueError("Malformed move tree.")
    if depth > MAX_PLY:
        raise ValueError("This analysis is too deep to export as PGN.")
    for child in children:
        if not isinstance(child, dict):
            raise ValueError("Malformed move tree.")
        counter[0] += 1
        if counter[0] > MAX_TREE_NODES:
            raise ValueError("This analysis is too large to export as PGN.")
        uci = str(child.get("uci") or "")
        try:
            move = chess.Move.from_uci(uci)
        except ValueError as exc:
            raise ValueError(f"Invalid move in analysis tree: {uci or '(empty)'}") from exc
        if move not in board.legal_moves:
            label = child.get("san") or uci
            raise ValueError(f"Illegal move in analysis tree: {label}")
        board.push(move)
        node = parent_node.add_variation(move)
        comment = child.get("comment")
        if isinstance(comment, str) and comment.strip():
            node.comment = comment.strip()
        nags = child.get("nags") or []
        if isinstance(nags, list):
            for nag in nags:
                try:
                    value = int(str(nag).lstrip("$"))
                except (TypeError, ValueError):
                    continue
                if 0 < value < 256:
                    node.nags.add(value)
        _add_children(node, board, child.get("children") or [], counter, depth + 1)
        board.pop()


def export_pgn(root: Dict[str, Any], headers: Optional[Dict[str, Any]] = None) -> str:
    """Build a PGN (including variations, comments and NAGs) from a JSON move tree."""
    if not isinstance(root, dict):
        raise ValueError("Malformed move tree.")
    root_fen = str(root.get("fen") or START_FEN)
    try:
        board = chess.Board(root_fen)
    except ValueError as exc:
        raise ValueError(f"Invalid starting FEN: {exc}") from exc

    game = chess.pgn.Game()
    if board.fen() != chess.STARTING_FEN:
        game.setup(board.fen())

    default_headers = {
        "Event": "AyChess OwnBoard study",
        "Site": "OwnBoard",
        "Date": "????.??.??",
        "Round": "?",
        "White": "?",
        "Black": "?",
        "Result": "*",
    }
    if isinstance(headers, dict):
        for key, value in headers.items():
            if not isinstance(key, str):
                continue
            clean_key = re.sub(r"[^A-Za-z0-9_]", "", key)[:40]
            if not clean_key:
                continue
            clean_value = str(value).replace("\r", " ").replace("\n", " ")[:300]
            default_headers[clean_key] = clean_value

    _add_children(game, board.copy(), root.get("children") or [], [0], 0)
    for key, value in default_headers.items():
        # SetUp/FEN headers come only from game.setup() for a custom start position.
        if key in ("SetUp", "FEN"):
            continue
        game.headers[key] = value
    if "Result" in default_headers and default_headers["Result"] not in ("1-0", "0-1", "1/2-1/2", "*"):
        game.headers["Result"] = "*"
    return str(game)
