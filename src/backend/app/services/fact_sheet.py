"""Build the structured fact sheet used by the deterministic chess brain.

The fact sheet is the only input the brain and the LLM see.  It is built
from data already produced by Stockfish and the classifier.  No new chess
knowledge is added here.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

import chess


VALID_LEVELS = ("beginner", "novice", "intermediate", "advanced", "grandmaster")


def _get(item: Dict[str, Any], key: str, default: Any = None) -> Any:
    value = item.get(key, default)
    return default if value is None else value


def _mover_side(item: Dict[str, Any]) -> Optional[str]:
    """Side that made the move: 'white' or 'black'.

    The item's own ``side`` field is the mover in a game review.  When it is
    missing, use the board before the move (side to move = mover), then the
    board after the move (mover = other side), then the ply number.
    """
    raw = str(item.get("side") or "").strip().lower()
    if raw in ("white", "black"):
        return raw
    fen_before = item.get("fenBefore")
    if fen_before:
        try:
            board = chess.Board(str(fen_before))
            return "white" if board.turn == chess.WHITE else "black"
        except Exception:
            pass
    fen_after = item.get("fen") or item.get("fenAfter")
    if fen_after:
        try:
            board = chess.Board(str(fen_after))
            return "black" if board.turn == chess.WHITE else "white"
        except Exception:
            pass
    try:
        ply = int(item.get("ply"))
        if ply > 0:
            return "white" if ply % 2 == 1 else "black"
    except (TypeError, ValueError):
        pass
    return None


def _evidence(item: Dict[str, Any]) -> Dict[str, Any]:
    ev = item.get("evidence")
    return ev if isinstance(ev, dict) else {}


def _eval_fields(ev: Dict[str, Any]) -> Dict[str, Any]:
    ef = ev.get("evaluation")
    return ef if isinstance(ef, dict) else {}


def _num_or_none(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _engine_lines(item: Dict[str, Any]) -> list:
    """Pick the best available engine evidence (before the move preferred)."""
    for key in ("evidenceBefore", "evidenceAfter"):
        ev = item.get(key)
        if isinstance(ev, dict):
            lines = ev.get("lines")
            if isinstance(lines, list) and lines:
                return lines
    return []


def _second_line(lines: list) -> Optional[Dict[str, Any]]:
    if not lines:
        return None
    first_uci = lines[0].get("uci")
    for line in lines[1:]:
        if line.get("uci") != first_uci:
            return line
    return None


_PIECE_NAMES = {
    chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop",
    chess.ROOK: "rook", chess.QUEEN: "queen", chess.KING: "king",
}


def _move_summary(fen_before: Any, uci: Any) -> str:
    """Plain-English one-line description of a legal move on the board."""
    if not fen_before or not uci:
        return ""
    try:
        board = chess.Board(str(fen_before))
        move = chess.Move.from_uci(str(uci))
        if move not in board.legal_moves:
            return ""
        san = board.san(move)
    except Exception:
        return ""
    piece = board.piece_at(move.from_square)
    piece_name = _PIECE_NAMES.get(piece.piece_type, "piece") if piece else "piece"
    dest = chess.square_name(move.to_square)
    if board.is_castling(move):
        return f"{san} castles to safety"
    captured = board.piece_at(move.to_square)
    is_ep = board.is_en_passant(move)
    if is_ep:
        offset = -8 if board.turn == chess.WHITE else 8
        captured = board.piece_at(move.to_square + offset)
    cap_name = _PIECE_NAMES.get(captured.piece_type, "piece") if captured else None
    if move.promotion is not None:
        promo = _PIECE_NAMES.get(move.promotion, "queen")
        if cap_name:
            return f"{san} captures the {cap_name} and promotes the pawn to a {promo}"
        return f"{san} promotes the pawn to a {promo}"
    if cap_name:
        suffix = " en passant" if is_ep else ""
        return f"{san} captures the {cap_name} on {dest}{suffix}"
    try:
        gives_check = board.gives_check(move)
    except Exception:
        gives_check = False
    text = f"{san} moves the {piece_name} to {dest}"
    if gives_check:
        text += " and gives check"
    return text


def _describe_move(fen_before: Any, uci: Any) -> Dict[str, Any]:
    """Describe the played move in plain words, using only board facts."""
    out: Dict[str, Any] = {
        "movedPiece": None, "fromSquare": None, "toSquare": None,
        "capturedPiece": None, "isCastle": False, "isPromotion": False,
    }
    if not fen_before or not uci:
        return out
    try:
        board = chess.Board(str(fen_before))
        move = chess.Move.from_uci(str(uci))
    except Exception:
        return out
    if move not in board.legal_moves:
        return out
    piece = board.piece_at(move.from_square)
    if piece is not None:
        out["movedPiece"] = _PIECE_NAMES.get(piece.piece_type)
    out["fromSquare"] = chess.square_name(move.from_square)
    out["toSquare"] = chess.square_name(move.to_square)
    captured = board.piece_at(move.to_square)
    if board.is_en_passant(move):
        offset = -8 if board.turn == chess.WHITE else 8
        captured = board.piece_at(move.to_square + offset)
    if captured is not None:
        out["capturedPiece"] = _PIECE_NAMES.get(captured.piece_type)
    out["isCastle"] = bool(board.is_castling(move))
    out["isPromotion"] = move.promotion is not None
    return out


def _pv_san(fen_before: Any, uci_moves: Any) -> list:
    """Convert the engine principal variation to SAN for the coach text."""
    if not fen_before or not isinstance(uci_moves, list) or not uci_moves:
        return []
    try:
        from app.services.position_service import convert_pv_to_san
        return convert_pv_to_san(str(fen_before), [str(m) for m in uci_moves])
    except Exception:
        return []


def _square_color_name(sq: int) -> str:
    return "light" if (chess.square_file(sq) + chess.square_rank(sq)) % 2 == 1 else "dark"


def _board_map(fen: Any, mover_side: Any) -> Dict[str, list]:
    """List pieces by side for the prompt, labeling light/dark-squared bishops."""
    out: Dict[str, list] = {"you": [], "opponent": []}
    if not fen:
        return out
    try:
        board = chess.Board(str(fen))
    except Exception:
        return out
    mover = chess.WHITE if str(mover_side or "").lower() == "white" else chess.BLACK
    for sq, piece in sorted(board.piece_map().items(), key=lambda kv: (chess.square_rank(kv[0]), chess.square_file(kv[0]))):
        name = _PIECE_NAMES.get(piece.piece_type, "piece")
        if piece.piece_type == chess.BISHOP:
            name = f"{_square_color_name(sq)}-squared bishop"
        ref = f"{name} {chess.square_name(sq)}"
        out["you" if piece.color == mover else "opponent"].append(ref)
    return out


def _bishop_colors(fen: Any, mover_side: Any) -> Dict[str, Dict[str, list]]:
    """Return light/dark-squared bishop squares for each side."""
    out: Dict[str, Dict[str, list]] = {
        "you": {"light": [], "dark": []},
        "opponent": {"light": [], "dark": []},
    }
    if not fen:
        return out
    try:
        board = chess.Board(str(fen))
    except Exception:
        return out
    mover = chess.WHITE if str(mover_side or "").lower() == "white" else chess.BLACK
    for sq, piece in sorted(board.piece_map().items(), key=lambda kv: (chess.square_rank(kv[0]), chess.square_file(kv[0]))):
        if piece.piece_type != chess.BISHOP:
            continue
        side_key = "you" if piece.color == mover else "opponent"
        out[side_key][_square_color_name(sq)].append(chess.square_name(sq))
    return out


def _reply_info(fen_after: Any, reply_uci: Any, played_to: Any) -> Dict[str, Any]:
    """Describe the opponent's best reply (if the engine gave one)."""
    out: Dict[str, Any] = {
        "san": None, "piece": None, "toSquare": None,
        "capturedPiece": None, "isCapture": False, "takesBack": False,
    }
    if not fen_after or not reply_uci:
        return out
    try:
        board = chess.Board(str(fen_after))
        move = chess.Move.from_uci(str(reply_uci))
        if move not in board.legal_moves:
            return out
        out["san"] = board.san(move)
        mover = board.piece_at(move.from_square)
        if mover is not None:
            out["piece"] = _PIECE_NAMES.get(mover.piece_type)
        out["toSquare"] = chess.square_name(move.to_square)
        captured = board.piece_at(move.to_square)
        if board.is_en_passant(move):
            offset = -8 if board.turn == chess.WHITE else 8
            captured = board.piece_at(move.to_square + offset)
        if captured is not None:
            out["capturedPiece"] = _PIECE_NAMES.get(captured.piece_type)
            out["isCapture"] = True
            out["takesBack"] = bool(played_to and chess.square_name(move.to_square) == str(played_to))
    except Exception:
        return out
    return out


def _moved_was_attacked(fen_before: Any, uci: Any) -> bool:
    """True when the moved piece (not a pawn or king) was under attack before the move."""
    if not fen_before or not uci:
        return False
    try:
        board = chess.Board(str(fen_before))
        move = chess.Move.from_uci(str(uci))
        if move not in board.legal_moves:
            return False
        piece = board.piece_at(move.from_square)
        if piece is None or piece.piece_type not in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
            return False
        attackers = [a for a in board.attackers(not piece.color, move.from_square)
                     if board.piece_at(a) is not None and board.piece_at(a).piece_type != chess.KING]
        return bool(attackers)
    except Exception:
        return False


def _doubled_pawn_files(board: chess.Board, color: bool) -> int:
    counts = [0] * 8
    for sq, piece in board.piece_map().items():
        if piece.piece_type == chess.PAWN and piece.color == color:
            counts[sq % 8] += 1
    return sum(1 for c in counts if c >= 2)


def _gives_doubled_pawns(fen_before: Any, fens: Any, side: Any) -> bool:
    """True when the move (or the forced recapture) gives the opponent doubled pawns."""
    if not fen_before or not side:
        return False
    try:
        before = chess.Board(str(fen_before))
        mover = chess.WHITE if str(side).lower() == "white" else chess.BLACK
        opp = not mover
        base = _doubled_pawn_files(before, opp)
        for fen in fens or []:
            if not fen:
                continue
            board = chess.Board(str(fen))
            if _doubled_pawn_files(board, opp) > base:
                return True
    except Exception:
        return False
    return False


def _board_fingerprints(fens: Any) -> set:
    """Set of 'piece|square|white|black' entries for all given FENs."""
    out: set = set()
    for fen in fens:
        if not fen:
            continue
        try:
            board = chess.Board(str(fen))
        except Exception:
            continue
        for sq, piece in board.piece_map().items():
            out.add(f"{_PIECE_NAMES.get(piece.piece_type, 'piece')}|{chess.square_name(sq)}|{'white' if piece.color else 'black'}")
    return out


def _known_moves(fs: Dict[str, Any], bf: Dict[str, Any]) -> list:
    """Every move name (SAN) the coach may mention for this item."""
    moves = []
    if not (isinstance(fs.get("bestMoveSan"), str) and fs.get("bestMoveSan")):
        try:
            if fs.get("fenBefore") and fs.get("bestMoveUci"):
                board = chess.Board(str(fs.get("fenBefore")))
                move = chess.Move.from_uci(str(fs.get("bestMoveUci")))
                if move in board.legal_moves:
                    fs["bestMoveSan"] = board.san(move)
                    moves.append(fs["bestMoveSan"])
        except Exception:
            pass
    for key in ("san", "bestMoveSan", "threatSan", "opponentReplySan"):
        v = fs.get(key)
        if isinstance(v, str) and v.strip():
            moves.append(v.strip())
    for m in (fs.get("bestLineSan") or []):
        if isinstance(m, str) and m.strip():
            moves.append(m.strip())
    # The opponent's reply in SAN is also on the board facts.
    if isinstance(bf, dict) and bf.get("replySan"):
        moves.append(str(bf["replySan"]))
    # Capture exchange lines use real moves that the note may mention.
    if isinstance(bf, dict):
        for key in ("exchangeSequences", "bestExchangeSequences"):
            for ex in (bf.get(key) or []):
                if not isinstance(ex, dict):
                    continue
                for mv in (ex.get("line") or []):
                    if isinstance(mv, str) and mv.strip():
                        moves.append(mv.strip())
    # Clean trailing check/mate marks so 'Qd1+' and 'Qd1' compare equal.
    cleaned = []
    for m in moves:
        cleaned.append(m)
        cleaned.append(m.rstrip("+#!?"))
    return sorted(set(cleaned))


def _verify_engine_line(fen_before: Any, pv_uci: Any) -> Dict[str, Any]:
    """Replay an engine line with python-chess: legal moves, ends in mate."""
    out: Dict[str, Any] = {"ok": False, "san": [], "mover_moves": 0, "mate": False}
    if not fen_before or not isinstance(pv_uci, list) or not pv_uci:
        return out
    try:
        board = chess.Board(str(fen_before))
    except Exception:
        return out
    sans = []
    for uci in pv_uci:
        try:
            move = chess.Move.from_uci(str(uci))
        except Exception:
            return out
        if move not in board.legal_moves:
            return out
        sans.append(board.san(move))
        board.push(move)
        if board.is_checkmate():
            break
    out["ok"] = True
    out["san"] = sans
    out["mate"] = bool(board.is_checkmate())
    # The line starts with the side to move.  Mover moves = 1, 2, 3...
    out["mover_moves"] = (len(sans) + 1) // 2 if sans else 0
    return out


def _mate_num(value: Any) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _forced_mate(fs: Dict[str, Any], item: Dict[str, Any], lines: list) -> Dict[str, Any]:
    """Forced mate facts from the engine's mate score and its own line."""
    fm: Dict[str, Any] = {
        "available": False, "in": None, "kept": False, "missed": False,
        "allowed": False, "allowedIn": None, "line": [], "text": "",
    }
    before_mate = _mate_num(fs.get("beforeMate"))
    after_mate = _mate_num(fs.get("afterMate"))
    top = lines[0] if lines and isinstance(lines[0], dict) else {}
    if before_mate is None:
        before_mate = _mate_num(top.get("mate"))
    if after_mate is None:
        ev_after = item.get("evidenceAfter")
        if isinstance(ev_after, dict):
            after_lines = ev_after.get("lines") or []
            if after_lines and isinstance(after_lines[0], dict):
                m = _mate_num(after_lines[0].get("mate"))
                if m is not None:
                    after_mate = -m  # after position is from the opponent's view
    pv = top.get("pv") if isinstance(top.get("pv"), list) else []
    fen_before = fs.get("fenBefore") or item.get("fenBefore")
    played_uci = fs.get("uci") or item.get("uci")

    if before_mate is not None and before_mate > 0:
        n = before_mate
        fm["available"] = True
        fm["in"] = n
        if n >= 2:
            verified = _verify_engine_line(fen_before, pv)
            line_san = (verified["san"] if (verified["ok"] and verified["mate"]
                                           and verified["mover_moves"] == n) else [])
            kept = bool(after_mate is not None and 0 < after_mate <= n - 1)
            fm["kept"] = kept
            fm["missed"] = not kept
            if kept:
                if line_san and pv and str(pv[0]) == str(played_uci):
                    fm["line"] = line_san
                    fm["text"] = f"you have a forced mate in {n}: {' '.join(line_san)}"
                else:
                    fm["text"] = f"you have a forced mate in {n}"
            else:
                if line_san:
                    fm["line"] = line_san
                    fm["text"] = f"you had a forced mate in {n}: {' '.join(line_san)}"
                else:
                    fm["text"] = f"you had a forced mate in {n}"
    elif after_mate is not None and after_mate < 0:
        n = abs(after_mate)
        if n >= 2:
            fm["allowed"] = True
            fm["allowedIn"] = n
            fm["text"] = f"the opponent now has a forced mate in {n}"
    return fm


def _eval_word(win_after: Optional[float]) -> Optional[str]:
    """One plain word for the position after the move (mover's view)."""
    if win_after is None:
        return None
    if win_after >= 75.0:
        return "winning"
    if win_after >= 60.0:
        return "better"
    if win_after > 40.0:
        return "roughly equal"
    if win_after > 25.0:
        return "worse"
    return "losing"


_STORY_VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3,
                  chess.ROOK: 5, chess.QUEEN: 9}


def _story_material(board: "chess.Board", color: bool) -> int:
    total = 0
    for sq, piece in board.piece_map().items():
        if piece.color == color:
            total += _STORY_VALUES.get(piece.piece_type, 0)
    return total


def _story_swing_word(diff: int) -> str:
    """A plain phrase for a material difference, written without digits."""
    if diff <= 0:
        return ""
    if diff == 1:
        return "a pawn"
    if diff == 2:
        return "two pawns"
    if diff <= 4:
        return "a piece"
    if diff <= 6:
        return "a rook's worth of material"
    return "more than a rook's worth of material"


def _story_hanging(board: "chess.Board", victim: bool):
    """First valuable piece of one side that is attacked and undefended."""
    for sq, piece in board.piece_map().items():
        if piece.color != victim or piece.piece_type in (chess.PAWN, chess.KING):
            continue
        if _STORY_VALUES.get(piece.piece_type, 0) < 3:
            continue
        if board.is_attacked_by(not victim, sq) and not board.is_attacked_by(victim, sq):
            return sq, piece
    return None


def _pv_story(fen_before: Any, pv_uci: Any) -> Dict[str, Any]:
    """Walk the engine's best line and note the events, in plain words.

    Only real events are narrated: captures (what taken by whom), checks,
    castling, promotion, checkmate at the end, pieces that hang along the
    line (future threats for either side) and where the material ends up.
    The walked positions are returned so the fact guard can accept the
    squares that appear later in the line.
    """
    out: Dict[str, Any] = {"texts": [], "fens": []}
    if not fen_before or not isinstance(pv_uci, list) or not pv_uci:
        return out
    try:
        board = chess.Board(str(fen_before))
    except Exception:
        return out
    mover = board.turn
    start_material = _story_material(board, mover) - _story_material(board, not mover)
    texts: list = []
    fens: list = []
    threat_notes = 0
    for index, uci in enumerate(pv_uci[:8]):
        try:
            move = chess.Move.from_uci(str(uci))
        except Exception:
            break
        if move not in board.legal_moves:
            break
        side = board.turn
        ours = side == mover
        san = board.san(move)
        piece = board.piece_at(move.from_square)
        piece_name = _PIECE_NAMES.get(piece.piece_type, "piece") if piece else "piece"
        captured = board.piece_at(move.to_square)
        if board.is_en_passant(move):
            captured = board.piece_at(move.to_square + (-8 if side == chess.WHITE else 8))
        if board.is_castling(move):
            texts.append(f"{san}: the {'player' if ours else 'opponent'} castles")
        elif captured is not None:
            cap_name = _PIECE_NAMES.get(captured.piece_type, "piece")
            texts.append(f"{san}: {'you take' if ours else 'the opponent takes'} the {cap_name}")
        elif move.promotion is not None:
            texts.append(f"{san}: the {'player' if ours else 'opponent'} promotes a pawn")
        elif board.gives_check(move):
            texts.append(f"{san}: the {'player' if ours else 'opponent'} gives check")
        elif index == 0:
            texts.append(f"{san}: the best move, a {piece_name} move")
        board.push(move)
        fens.append(board.fen())
        # Future threats along the line: a piece left with no defense right
        # after a move.  Skip the square of the move just played: a piece
        # standing on a captured square is usually waiting for the recapture.
        if threat_notes < 2:
            hanging = _story_hanging(board, not side)
            if hanging and hanging[0] != move.to_square:
                hsq, hpiece = hanging
                who = "your" if (not side) == mover else "the opponent's"
                texts.append(
                    f"in the line, {who} "
                    f"{_PIECE_NAMES.get(hpiece.piece_type, 'piece')} on "
                    f"{chess.square_name(hsq)} has no defense"
                )
                threat_notes += 1
        if board.is_checkmate():
            texts.append("the line ends in checkmate")
            break
    end_material = _story_material(board, mover) - _story_material(board, not mover)
    swing = end_material - start_material
    if swing > 0:
        word = _story_swing_word(swing)
        if word:
            texts.append(f"and the line ends with you ahead by {word}")
    elif swing < 0:
        word = _story_swing_word(-swing)
        if word:
            texts.append(f"and the line ends with the opponent ahead by {word}")
    out["texts"] = [t for t in texts[:9] if t]
    out["fens"] = fens[:8]
    return out


def _shield_pawns(board: chess.Board, mover: bool) -> int | None:
    king_sq = board.king(mover)
    if king_sq is None:
        return None
    kr, kf = chess.square_rank(king_sq), chess.square_file(king_sq)
    if kr not in (0, 7):
        return None
    front = kr + (1 if kr == 0 else -1)
    count = 0
    for f in range(max(0, kf - 1), min(7, kf + 1) + 1):
        piece = board.piece_at(chess.square(f, front))
        if piece is not None and piece.color == mover and piece.piece_type == chess.PAWN:
            count += 1
    return count


def _hanging_pieces(board: chess.Board, mover: bool) -> int:
    count = 0
    for sq, piece in board.piece_map().items():
        if piece.color != mover or piece.piece_type in (chess.PAWN, chess.KING):
            continue
        if board.is_attacked_by(not mover, sq) and not board.is_attacked_by(mover, sq):
            count += 1
    return count


def _passed_count(board: "chess.Board", mover: bool) -> int:
    enemy = not mover
    enemy_pawns = [(chess.square_file(sq), chess.square_rank(sq))
                   for sq, p in board.piece_map().items()
                   if p.color == enemy and p.piece_type == chess.PAWN]
    count = 0
    for sq, p in board.piece_map().items():
        if p.color != mover or p.piece_type != chess.PAWN:
            continue
        f, r = chess.square_file(sq), chess.square_rank(sq)
        direction = 1 if mover == chess.WHITE else -1
        blocked = any(abs(ef - f) <= 1 and (er - r) * direction > 0
                      for ef, er in enemy_pawns)
        if not blocked:
            count += 1
    return count


def _counterfactual(fs: Dict[str, Any], bf: Dict[str, Any]) -> list:
    """Compare the position after the played move with the best move's position.

    Only differences that matter are narrated: king shield, piece safety and
    passed pawns.  The squares and pieces named exist on the boards the guard
    already knows, so the note cannot drift from the truth.
    """
    texts: list = []
    played_fen = fs.get("fenAfter") or fs.get("fen")
    best_fen = (bf or {}).get("bestFen")
    if not played_fen or not best_fen or str(played_fen) == str(best_fen):
        return texts
    side = fs.get("side") or _mover_side(fs)
    mover = chess.WHITE if side == "white" else chess.BLACK
    try:
        played = chess.Board(str(played_fen))
        best = chess.Board(str(best_fen))
    except Exception:
        return texts
    try:
        shield_played = _shield_pawns(played, mover)
        shield_best = _shield_pawns(best, mover)
        if shield_played is not None and shield_best is not None and shield_best > shield_played:
            texts.append("with the best move your king would keep a fuller pawn shield")
    except Exception:
        pass
    try:
        hang_played = _hanging_pieces(played, mover)
        hang_best = _hanging_pieces(best, mover)
        if hang_played > 0 and hang_best < hang_played:
            texts.append("with the best move your pieces would be safer")
    except Exception:
        pass
    try:
        if _passed_count(best, mover) > _passed_count(played, mover):
            texts.append("with the best move you would have a passed pawn")
    except Exception:
        pass
    return texts[:3]


def build_fact_sheet(item: Dict[str, Any], player_level: str = "intermediate") -> Dict[str, Any]:
    """Convert one game-review item into the fact sheet contract (Step 2)."""
    if player_level not in VALID_LEVELS:
        player_level = "intermediate"

    ev = _evidence(item)
    ef = _eval_fields(ev)
    lines = _engine_lines(item)
    top = lines[0] if lines else None
    second = _second_line(lines)

    sacrifice = ev.get("sacrifice")
    if not isinstance(sacrifice, dict):
        sacrifice = {"is_sacrifice": False, "amount": 0}

    move_desc = _describe_move(item.get("fenBefore"), item.get("uci"))
    threat = item.get("threat")
    threat_san = threat.get("san") if isinstance(threat, dict) else None

    terminal_after = ev.get("terminalAfter")
    if terminal_after is None:
        terminal_after = item.get("terminalAfter")

    fs: Dict[str, Any] = {
        # Identity
        "ply": item.get("ply"),
        "side": _mover_side(item),
        "moveNumber": item.get("moveNumber"),
        "san": item.get("san"),
        "uci": item.get("uci"),
        "fenBefore": item.get("fenBefore"),
        "fenAfter": item.get("fen"),
        # Classification
        "label": item.get("label"),
        "status": item.get("status"),
        "confidence": item.get("confidence"),
        "analysisDepth": item.get("analysisDepth"),
        "verified": bool(ev.get("verified", False)),
        # Evaluation (mover view)
        "winPercentBefore": ef.get("winPercentBefore"),
        "winPercentAfter": ef.get("winPercentAfter"),
        "winPercentLoss": ef.get("winPercentLoss"),
        "centipawnLoss": ef.get("centipawnLoss"),
        "beforeCp": ef.get("beforeCpForMover"),
        "beforeMate": ef.get("beforeMateForMover"),
        "afterCp": ef.get("afterCpForMover"),
        "afterMate": ef.get("afterMateForMover"),
        "whiteEvaluation": item.get("whiteEvaluation"),
        "terminalAfter": terminal_after,
        # Candidate and best move
        "bestMoveUci": ev.get("bestMoveUci"),
        "bestMoveSan": item.get("recommendedMove"),
        "playedBestMove": bool(ev.get("playedBestMove", False)),
        "playedEngineRank": ev.get("playedEngineRank"),
        "candidateGapWinPercent": ev.get("candidateGapWinPercent"),
        "candidateGapCp": ev.get("candidateGapCp"),
        "onlyEngineLine": bool(ev.get("onlyEngineLine", False)),
        # Positional and tactical
        "isCapture": bool(ev.get("isCapture", False)),
        "givesCheck": ev.get("givesCheck"),
        "sacrifice": sacrifice,
        "openingBook": bool(ev.get("openingBook", False)),
        "book": ev.get("book"),
        "labelDecision": ev.get("labelDecision") if isinstance(ev.get("labelDecision"), dict) else {},
        "previousMoveLossWinPercent": ev.get("previousMoveLossWinPercent"),
        # Engine lines
        "topLineUci": (top.get("uci") if isinstance(top, dict) else None),
        "topLinePv": (list(top.get("pv", []))[:8] if isinstance(top, dict) else []),
        "topLineCp": (top.get("cp") if isinstance(top, dict) else None),
        "topLineMate": (top.get("mate") if isinstance(top, dict) else None),
        "secondLineUci": (second.get("uci") if isinstance(second, dict) else None),
        "secondLineCp": (second.get("cp") if isinstance(second, dict) else None),
        # Opening
        "openingName": item.get("openingName"),
        "openingVariation": item.get("openingVariation"),
        # Concrete move description (derived from the board before the move)
        "movedPiece": move_desc["movedPiece"],
        "fromSquare": move_desc["fromSquare"],
        "toSquare": move_desc["toSquare"],
        "capturedPiece": move_desc["capturedPiece"],
        "isCastle": move_desc["isCastle"],
        "isPromotion": move_desc["isPromotion"],
        "bestLineSan": _pv_san(item.get("fenBefore"), (top.get("pv") if isinstance(top, dict) else None)),
        "threatSan": threat_san,
        "positionEval": _eval_word(_num_or_none(ef.get("winPercentAfter"))),
        # Player level
        "playerLevel": player_level,
    }
    # Best-line story: walk the engine's line and note the real events.  The
    # walked positions join the guard's known boards below.
    try:
        story = _pv_story(fs.get("fenBefore"), fs.get("topLinePv") or [])
    except Exception:
        story = {"texts": [], "fens": []}
    fs["bestLineStory"] = story["texts"]

    # Board facts layer (tactics, king safety, pawns, activity, threats).  It is
    # computed from the board before the move and the engine's lines.  Any
    # failure leaves the field empty and never breaks the review.
    try:
        from app.services.board_facts import analyze as analyze_board, best_reply_uci
        bf = analyze_board(
            item.get("fenBefore"),
            item.get("uci"),
            best_uci=ev.get("bestMoveUci"),
            opponent_reply_uci=best_reply_uci(item),
            move_number=int(item.get("moveNumber") or 20),
        )
    except Exception:
        bf = {"available": False}
    fs["boardFacts"] = bf
    # Forced mate in N from the engine's mate score and its own line.  Any
    # failure leaves the field inactive and never breaks the review.
    try:
        fm = _forced_mate(fs, item, lines)
    except Exception:
        fm = {"available": False, "kept": False, "missed": False, "allowed": False}
    fs["forcedMate"] = fm
    if bf.get("available") and isinstance(fm, dict):
        if fm.get("kept") and fm.get("text"):
            bf.setdefault("created", []).insert(0, {
                "type": "forcedMate", "text": fm["text"], "moverPiece": False,
            })
        if fm.get("missed") and fm.get("text"):
            bf.setdefault("missed", []).insert(0, {
                "type": "forcedMate", "text": fm["text"], "moverPiece": False,
            })
        if fm.get("allowed") and fm.get("text"):
            bf.setdefault("allowed", []).insert(0, {
                "type": "forcedMate", "text": fm["text"], "moverPiece": False,
            })
    if bf.get("available"):
        fs["motifsCreated"] = [m.get("text") for m in bf.get("created", [])]
        fs["motifsMissed"] = [m.get("text") for m in bf.get("missed", [])]
        fs["motifsAllowed"] = [m.get("text") for m in bf.get("allowed", [])]
        fs["hangingAfter"] = [h.get("text") for h in bf.get("hangingAfter", [])]
        fs["movedPieceSafe"] = bf.get("movedPieceSafe")
        fs["phase"] = bf.get("phase")
        fs["materialWord"] = (bf.get("material") or {}).get("word")
        fs["movedAttacks"] = [
            (a.get("text") or f"{a.get('piece')} on {a.get('square')}")
            for a in bf.get("movedAttacks", [])
        ]
        fs["looseEnemy"] = [h.get("text") for h in bf.get("looseEnemy", []) if h.get("text")]
        fs["opponentReplySan"] = bf.get("replySan")
        fs["opponentReplyUci"] = bf.get("replyUci")
        fs["movedDevelops"] = bool(bf.get("movedDevelops"))
        fs["movedFrom"] = bf.get("movedFrom")
        fs["isCastle"] = fs.get("isCastle") or bool(bf.get("isCastle"))
        fs["isPromotion"] = fs.get("isPromotion") or bool(bf.get("isPromotion"))
        fs["wonMaterial"] = bool(bf.get("wonMaterial"))
        fs["exchangeSequences"] = [
            e.get("text") for e in (bf.get("exchangeSequences") or [])
            if isinstance(e, dict) and e.get("text")
        ]
        fs["bestExchangeSequences"] = [
            e.get("text") for e in (bf.get("bestExchangeSequences") or [])
            if isinstance(e, dict) and e.get("text")
        ]
        fs["forcedMove"] = bool(bf.get("forcedMove"))
        fs["mateInOne"] = bool(bf.get("mateInOne"))
        king_safety = bf.get("kingSafety") or {}
        fs["moverKingExposed"] = bool((king_safety.get("mover") or {}).get("exposed"))
        fs["opponentKingExposed"] = bool((king_safety.get("opponent") or {}).get("exposed"))
        # Positional layer (structure, weak squares, freedom).  Written from
        # the player's point of view like every other fact.
        pawns_m = (bf.get("pawns") or {}).get("mover") or {}
        pawns_o = (bf.get("pawns") or {}).get("opponent") or {}
        act_m = (bf.get("activity") or {}).get("mover") or {}
        act_o = (bf.get("activity") or {}).get("opponent") or {}
        fs["backwardPawns"] = [
            f"your pawn on {p.get('square')} is backward: no pawn can ever defend it"
            for p in (pawns_m.get("backwardPawns") or [])
        ]
        fs["protectedPassers"] = [
            p.get("square") for p in (pawns_m.get("passedPawns") or []) if p.get("protected")
        ]
        fs["pawnIslands"] = pawns_m.get("islands")
        fs["badBishops"] = act_m.get("badBishops") or []
        fs["semiOpenRooks"] = act_m.get("semiOpenFileRooks") or []
        fs["openFileRooks"] = act_m.get("openFileRooks") or []
        fs["outposts"] = act_m.get("outposts") or []
        space_m = int(act_m.get("space") or 0)
        space_o = int(act_o.get("space") or 0)
        if space_m - space_o >= 6:
            fs["spaceWord"] = "you control more room"
        elif space_o - space_m >= 6:
            fs["spaceWord"] = "the opponent controls more room"
        else:
            fs["spaceWord"] = None
        weak = bf.get("weakSquares") or {}
        fs["weakSquaresEnemy"] = [w.get("square") for w in (weak.get("mover") or []) if w.get("square")]
        fs["weakSquaresOwn"] = [w.get("square") for w in (weak.get("opponent") or []) if w.get("square")]
        # Freedom, center and king pressure: extra board facts that help the
        # coach explain WHY the move matters beyond the tactic of the moment.
        mob_m = int(act_m.get("mobility") or 0)
        mob_o = int(act_o.get("mobility") or 0)
        if mob_m - mob_o >= 6:
            fs["mobilityWord"] = "you have more freedom of movement"
        elif mob_o - mob_m >= 6:
            fs["mobilityWord"] = "the opponent has more freedom of movement"
        else:
            fs["mobilityWord"] = None
        ctr_m = int(act_m.get("centerControl") or 0)
        ctr_o = int(act_o.get("centerControl") or 0)
        if ctr_m - ctr_o >= 2:
            fs["centerWord"] = "you control more of the center"
        elif ctr_o - ctr_m >= 2:
            fs["centerWord"] = "the opponent controls more of the center"
        else:
            fs["centerWord"] = None
        ks_mover = king_safety.get("mover") or {}
        ks_enemy = king_safety.get("opponent") or {}
        fs["ownKingAttackers"] = int(ks_mover.get("attackersNearKing") or 0)
        fs["opponentKingAttackers"] = int(ks_enemy.get("attackersNearKing") or 0)
        fs["ownKingShield"] = int(ks_mover.get("shieldPawns") or 0)
        fs["opponentKingShield"] = int(ks_enemy.get("shieldPawns") or 0)
        fs["ownKingCastled"] = bool(ks_mover.get("castled"))
        fs["opponentKingCastled"] = bool(ks_enemy.get("castled"))
        stuck = bf.get("stuckDefenders") or {}
        fs["stuckDefenders"] = [s.get("text") for s in (stuck.get("mover") or []) if s.get("text")]
        fs["enemyStuckDefenders"] = [s.get("text") for s in (stuck.get("opponent") or []) if s.get("text")]
        # Data for the fact guard and the prompt
        current_fen = fs.get("fenAfter") or item.get("fen")
        fs["boardMap"] = _board_map(current_fen, fs.get("side"))
        fs["bishopColors"] = _bishop_colors(current_fen, fs.get("side"))
        fs["blockedRays"] = [r.get("text") for r in (bf.get("blockedRays") or []) if isinstance(r, dict) and r.get("text")]
        fs["validPiecesAfter"] = sorted(_board_fingerprints([current_fen]))
        fs["validPiecesBefore"] = sorted(_board_fingerprints([item.get("fenBefore")]))
        fs["validPieces"] = sorted(_board_fingerprints([
            item.get("fenBefore"), item.get("fen"), item.get("fenAfter"),
            bf.get("replyFen"), bf.get("bestFen"),
        ] + list(story.get("fens") or [])))
        fs["knownMoves"] = _known_moves(fs, bf)
    # Opening context (name before and after the move) and the opponent's
    # best reply in words.  Any failure leaves the fields empty.
    try:
        from app.services.opening_ideas import opening_context
        fs["openingContext"] = opening_context(fs)
    except Exception:
        fs["openingContext"] = {}
    try:
        reply = _reply_info(fs.get("fenAfter"), bf.get("replyUci"), fs.get("toSquare"))
        if bf.get("replySan"):
            reply["san"] = bf.get("replySan")
        fs["reply"] = reply
        fs["materialAfter"] = ((bf.get("material") or {}).get("diffForMover")
                               if isinstance(bf, dict) and bf.get("available") else None)
    except Exception:
        fs["reply"] = {}
        fs["materialAfter"] = None
    fs["movedWasAttacked"] = _moved_was_attacked(fs.get("fenBefore"), fs.get("uci"))
    fs["givesDoubledPawns"] = _gives_doubled_pawns(
        fs.get("fenBefore"), [fs.get("fenAfter"), bf.get("replyFen")], fs.get("side"))
    # Counterfactual: what the best move's position would look like.
    try:
        fs["counterfactual"] = _counterfactual(fs, bf)
    except Exception:
        fs["counterfactual"] = []
    # Evaluation trend in plain words (before -> after).
    fs["evalBeforeWord"] = _eval_word(_num_or_none(ef.get("winPercentBefore")))
    fs["evalAfterWord"] = _eval_word(_num_or_none(ef.get("winPercentAfter")))
    # What the best move and the opponent's best reply really do on the board.
    try:
        fs["bestMoveDescription"] = _move_summary(fs.get("fenBefore"), ev.get("bestMoveUci"))
    except Exception:
        fs["bestMoveDescription"] = ""
    try:
        fs["replyDescription"] = _move_summary(fs.get("fenAfter"), bf.get("replyUci"))
    except Exception:
        fs["replyDescription"] = ""
    # Prefer an explicit level stored on the item when present.
    if isinstance(item.get("playerLevel"), str) and item["playerLevel"] in VALID_LEVELS:
        fs["playerLevel"] = item["playerLevel"]
    # Plain-English verdict for the grade: what really happened, why this
    # label, and how the position changed.  The brain and the prompt use it.
    try:
        from app.services.label_reason import explain_grade
        fs["gradeVerdict"] = explain_grade(fs)
    except Exception:
        fs["gradeVerdict"] = {}
    # Named chess principles that fit this exact position.  The deep prompt
    # offers them to the model so the note can teach the idea, not only the
    # event.  Nothing is offered when the detectors found nothing.
    try:
        from app.services.coach_principles import build_principles
        fs["principles"] = build_principles(fs, fs.get("playerLevel") or player_level)
    except Exception:
        fs["principles"] = []
    return fs