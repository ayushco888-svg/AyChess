"""Quality guard for coach text from any model (local or API).

The model may change the words.  It may not change the chess.  When a model
text breaks the AyBot rules (too long, numbers, engine words, no real chess
content, a piece on a wrong square, the wrong side, or a move that is not in
the facts), we throw it away and keep the deterministic brain text.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

MAX_WORDS = 46
MAX_SENTENCES = 2
# Deep tier (AI explanation): the same strict fact rules, but room to teach.
# A short note reports an event; a deep note explains the principle, the
# consequence and the plan, so it needs several sentences.
DEEP_MAX_WORDS = 140
DEEP_MAX_SENTENCES = 6

_BANNED = (
    "winning chance", "winning chances", "centipawn", "win%", "win percent",
    "stockfish", "engine", "evaluation", "eval ", "eval.", "multipv",
    "percentage", "percent", "material advantage of", "score of",
    "win probability", "advantage of",
)
_PIECE_WORDS = (
    "pawn", "knight", "bishop", "rook", "queen", "king", "piece", "mate",
    "check", "castle", "castling", "exchange", "promotion", "promote",
    "pin", "fork", "attack", "defend", "trade", "book", "opening",
)
_SQUARE_RE = re.compile(r"\b[a-h][1-8]\b")
# Squares and move names (h5, Nd6, Qxd5, O-O) carry digits that are fine.
_CHESS_TOKEN_RE = re.compile(
    r"\b(?:[KQRBN][a-h]?[1-8]?x?[a-h][1-8]|[a-h]x[a-h][1-8](?:=[QRBN])?|[a-h][1-8](?:=[QRBN])?|O-O(?:-O)?)\b"
)
_SAN_RE = re.compile(
    r"\b(?:O-O(?:-O)?|[KQRBN][a-h]?[1-8]?x?[a-h][1-8](?:=[QRBN])?|[a-h]x[a-h][1-8](?:=[QRBN])?)[+#]?\b"
)
# "(your|the opponent's|white's|black's|their) knight on f5"
_PIECE_PAIR_RE = re.compile(
    r"\b(your|the opponent's|opponent's|their|white's|black's)?\s*(pawn|knight|bishop|rook|queen|king)s?\s+on\s+([a-h][1-8])",
    re.I,
)
# "(your|the opponent's|white's|black's|their) (light|dark)-squared bishop (on e3)?"
_BISHOP_COLOR_RE = re.compile(
    r"\b(your|the opponent's|opponent's|their|white's|black's)?\s*(light|dark)[- ]squared?\s+bishop(?:\s+on\s+([a-h][1-8]))?\b",
    re.I,
)
# A knight jumps: it cannot be blocked, pin, skewer, or attack along a ray/line.
_KNIGHT_IMPOSSIBLE_PATTERNS = (
    re.compile(r"\bblock(?:s|ed|ing)?\s+(?:the\s+)?(?:path|line|ray|diagonal|file|rank|check)?\s*(?:of\s+)?(?:the\s+|your\s+|opponent'?s\s+|their\s+|white'?s\s+|black'?s\s+)?knight\b", re.I),
    re.compile(r"\bstep(?:s|ped|ping)?\s+in\s+front\s+of\s+(?:the\s+|your\s+|opponent'?s\s+|their\s+)?knight\b", re.I),
    re.compile(r"\bscreen(?:s|ed|ing)?\s+(?:the\s+|your\s+|opponent'?s\s+|their\s+)?knight\b", re.I),
    re.compile(r"\bknight(?:'s)?\s+(?:path|ray|line|diagonal|file|rank)\b", re.I),
    re.compile(r"\bknight\s+(?:pins?|pinned|skewers?|skewered|x-?rays?)\b", re.I),
    re.compile(r"\bknight\s+(?:stands?\s+|sits?\s+|is\s+|was\s+)?behind\s+(?:the\s+|your\s+|opponent'?s\s+|their\s+)?king\b", re.I),
)
# "(your) bishop on e3 ... attacks ... c5": a named attacker and a named
# target square must fit the piece's real geometry.
_ATTACK_CLAIM_RE = re.compile(
    r"(?:your|the opponent's|opponent's|their|white's|black's)?\s*"
    r"(pawn|knight|bishop|rook|queen|king)\s+on\s+([a-h][1-8])"
    r"[^.!?,;]{0,70}?\b(?:attacks?|eyes|hits|checks|threatens|targets|controls)\b"
    r"[^.!?,;]{0,25}?(?:\bon\s+([a-h][1-8])|\b([a-h][1-8]))",
    re.I,
)
# Impossible slider geometry claims (bishops never move on files/ranks; rooks never move diagonally).
_SLIDER_GEOMETRY_IMPOSSIBLE_PATTERNS = (
    re.compile(r"\bbishop\b[^.!?]{0,45}\balong\s+(?:the\s+|a\s+|an\s+|open\s+)?(?:file|rank)\b", re.I),
    re.compile(r"\bbishop\b[^.!?]{0,30}\bon\s+(?:the\s+|an?\s+)?(?:open\s+|semi-open\s+|half-open\s+)?[a-h][- ]file\b", re.I),
    re.compile(r"\brook\b[^.!?]{0,45}\balong\s+(?:the\s+|a\s+)?diagonal\b", re.I),
)
_BLOCK_SLIDER_RE = re.compile(
    r"\bblock(?:s|ed|ing)?\s+(?:the\s+)?(?:path\s+of\s+)?(?:the\s+|your\s+|opponent'?s\s+|their\s+)?(?:(?:light|dark)[- ]squared?\s+)?(?:bishop|rook|queen)\b",
    re.I,
)
_DIGIT_RE = re.compile(r"\d|%")
# A mate distance like 'mate in 2' or 'forced mate in 2' is plain chess, not
# an engine number, so it is allowed in the coach text.
_MATE_DISTANCE_RE = re.compile(r"\b(?:forced\s+)?mate\s+in\s+[1-9]\b", re.I)
_FACT_TEXT_KEYS = (
    "motifsCreated", "motifsMissed", "motifsAllowed", "hangingAfter",
    "looseEnemy", "movedAttacks", "bestLineSan", "blockedRays",
    "exchangeSequences", "bestExchangeSequences",
    # Positional and story facts: their squares are real (they come from the
    # walked boards), so the guard must know them before the note may use them.
    "backwardPawns", "stuckDefenders", "enemyStuckDefenders",
    "weakSquaresOwn", "weakSquaresEnemy", "bestLineStory", "counterfactual",
)


def _strip(text: str) -> str:
    text = (text or "").strip()
    text = re.sub(r"^```[a-zA-Z]*", "", text).strip("`").strip()
    text = text.strip("\"'“”‘’").strip()
    text = re.sub(r"\s+", " ", text)
    return text


def _sentences(text: str) -> int:
    parts = [p for p in re.split(r"[.!?]+(?:\s|$)", text) if p.strip()]
    return len(parts)


_NUM_WORD = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
_MATE_CLAIM_RE = re.compile(
    r"\b(?:forced\s+)?mate\s+in\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b",
    re.I,
)
_MATE_WORD_RE = re.compile(r"\b(?:checkmate[ds]?|checkmating|mate)\b", re.I)
_OWNER_PIECE_RE = re.compile(
    r"\b(your|the opponent's|opponent's)\s+(pawn|knight|bishop|rook|queen|king)s?\b", re.I,
)
_TACTIC_RE = re.compile(
    r"\b(fork\w*|pins?|pinned|skewer\w*|decoy\w*|deflect\w*|discover\w*|promot\w*|castl\w*|sacrific\w*)\b",
    re.I,
)
_TACTIC_STEMS = (
    "fork", "pin", "skewer", "decoy", "deflect", "discover", "promot",
    "castl", "sacrific",
)


def _collect_text(value: Any, out: List[str]) -> None:
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, dict):
        for v in value.values():
            _collect_text(v, out)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _collect_text(v, out)


def _check_mate_claims(text: str, fact_sheet: Optional[Dict[str, Any]]) -> bool:
    """A mate claim is allowed only when the facts prove that mate."""
    if not isinstance(fact_sheet, dict):
        return True
    fm = fact_sheet.get("forcedMate") if isinstance(fact_sheet.get("forcedMate"), dict) else {}
    supported: Set[int] = set()
    if fact_sheet.get("mateInOne"):
        supported.add(1)
    if fm.get("available"):
        for key in ("in", "allowedIn"):
            try:
                n = int(fm.get(key))
                if n > 0:
                    supported.add(n)
            except (TypeError, ValueError):
                pass
    for raw in _MATE_CLAIM_RE.findall(text):
        n = int(raw) if raw.isdigit() else _NUM_WORD.get(raw.lower(), 0)
        if n not in supported:
            return False
    rest = _MATE_CLAIM_RE.sub(" ", text)
    if _MATE_WORD_RE.search(rest):
        terminal = str(fact_sheet.get("terminalAfter") or "").lower()
        if not supported and terminal != "checkmate":
            return False
    return True


def _check_owner_pieces(text: str, fact_sheet: Optional[Dict[str, Any]]) -> bool:
    """'your rook' needs a rook of the mover's side on the current board."""
    if not isinstance(fact_sheet, dict):
        return True
    valid = None
    if not _PAST_ORIGIN_RE.search(text):
        current = fact_sheet.get("validPiecesAfter")
        if isinstance(current, list) and current:
            valid = current
    if not (isinstance(valid, list) and valid):
        valid = fact_sheet.get("validPieces")
    if not isinstance(valid, list) or not valid:
        return True
    side = str(fact_sheet.get("side") or "").lower()
    if side not in ("white", "black"):
        return True
    have: Dict[str, Set[str]] = {"white": set(), "black": set()}
    for entry in valid:
        try:
            piece, _sq, color = str(entry).split("|")
        except ValueError:
            continue
        c = color.lower()
        if c in have:
            have[c].add(piece.lower())
    other = "black" if side == "white" else "white"
    for owner, piece in _OWNER_PIECE_RE.findall(text):
        piece = piece.lower()
        if piece == "king":
            continue
        want = side if owner.lower() == "your" else other
        if piece not in have[want]:
            return False
    return True


_EXCHANGE_WIN_RE = re.compile(
    r"\bwin(?:s|ning)?\s+(?:a\s+|an?\s+|the\s+|your\s+|the\s+opponent's\s+|opponent's\s+)?"
    r"(pawn|knight|bishop|rook|queen)\b",
    re.I,
)
_CLAIM_PIECE_VALUE = {"pawn": 1, "knight": 3, "bishop": 3, "rook": 5, "queen": 9}


def _check_exchange_claims(text: str, fact_sheet: Optional[Dict[str, Any]]) -> bool:
    """Reject claims like 'wins the knight' when the exchange only wins a pawn."""
    if not isinstance(fact_sheet, dict):
        return True
    bf = fact_sheet.get("boardFacts") if isinstance(fact_sheet.get("boardFacts"), dict) else {}
    raw = bf.get("exchangeSequences") or fact_sheet.get("exchangeSequences") or []
    seqs = [e for e in raw if isinstance(e, dict)]
    if not seqs:
        return True
    for m in _EXCHANGE_WIN_RE.finditer(text):
        piece = m.group(1).lower()
        value = _CLAIM_PIECE_VALUE.get(piece, 0)
        if value <= 1:
            continue
        matches = [
            e for e in seqs
            if str(e.get("targetPiece") or "").lower() == piece
        ]
        if matches and all(int(e.get("net") or 0) < value for e in matches):
            return False
    return True


def _check_tactic_words(text: str, fact_sheet: Optional[Dict[str, Any]], brain_text: str) -> bool:
    """A named tactic (fork, pin, sacrifice...) must be present in the facts."""
    tokens = _TACTIC_RE.findall(text)
    if not tokens:
        return True
    if not isinstance(fact_sheet, dict):
        corpus = (brain_text or "").lower()
        if not corpus:
            return True
    else:
        values: List[str] = [brain_text or ""]
        _collect_text(fact_sheet, values)
        sac = fact_sheet.get("sacrifice") if isinstance(fact_sheet.get("sacrifice"), dict) else {}
        if fact_sheet.get("isPromotion"):
            values.append("promotion")
        if fact_sheet.get("isCastle"):
            values.append("castle")
        if sac.get("is_sacrifice"):
            values.append("sacrifice")
        corpus = " ".join(values).lower()
    for token in tokens:
        low = token.lower()
        stem = next((s for s in _TACTIC_STEMS if low.startswith(s)), None)
        if stem and stem not in corpus:
            return False
    return True


def _has_chess_anchor(text: str, brain_text: str) -> bool:
    low = text.lower()
    if any(w in low for w in _PIECE_WORDS):
        return True
    if _SQUARE_RE.search(text):
        return True
    if re.search(r"\b[KQRBN][a-h]?[1-8]?x?[a-h][1-8]\b|\bO-O(-O)?\b", text):
        return True
    brain_words = set(re.findall(r"[a-zA-Z]{4,}", (brain_text or "").lower()))
    words = set(re.findall(r"[a-zA-Z]{4,}", low))
    return len(brain_words & words) >= 2


_PAST_ORIGIN_RE = re.compile(
    r"\b(?:was|were|had|left|from|before|moved from|came from|started on|used to be)\b",
    re.I,
)


def _piece_map_from_entries(entries: Any) -> Dict[str, List[Tuple[str, str]]]:
    piece_map: Dict[str, List[Tuple[str, str]]] = {}
    if not isinstance(entries, list):
        return piece_map
    for entry in entries:
        try:
            piece, sq, color = str(entry).split("|")
        except ValueError:
            continue
        piece_map.setdefault(sq, []).append((piece, color))
    return piece_map


def _fact_sets(fact_sheet: Optional[Dict[str, Any]]) -> Tuple[Optional[Dict[str, List[Tuple[str, str]]]],
                                                               Optional[Set[str]],
                                                               Optional[Set[str]], Optional[str]]:
    """Build (pieceMap, allowedSquares, knownMoves, moverSide) from the facts.

    Prefers ``validPiecesAfter`` (the current board after the move) when
    available so pieces from unrelated future/past lines cannot pass as
    currently occupying a square.
    """
    if not isinstance(fact_sheet, dict):
        return None, None, None, None
    valid_after = fact_sheet.get("validPiecesAfter")
    valid_pool = fact_sheet.get("validPieces")
    primary = valid_after if (isinstance(valid_after, list) and valid_after) else valid_pool
    if not isinstance(primary, list) or not primary:
        return None, None, None, None
    piece_map = _piece_map_from_entries(primary)
    allowed_squares: Set[str] = set(piece_map.keys())
    if isinstance(valid_pool, list):
        for entry in valid_pool:
            try:
                _piece, sq, _color = str(entry).split("|")
            except ValueError:
                continue
            allowed_squares.add(sq)
    for key in ("fromSquare", "toSquare"):
        v = fact_sheet.get(key)
        if isinstance(v, str) and v:
            allowed_squares.add(v)
    for key in _FACT_TEXT_KEYS:
        for t in (fact_sheet.get(key) or []):
            if isinstance(t, str):
                for sq in _SQUARE_RE.findall(t):
                    allowed_squares.add(sq)
    known_moves: Set[str] = set()
    for mv in (fact_sheet.get("knownMoves") or []):
        if isinstance(mv, str) and mv.strip():
            known_moves.add(mv.strip().rstrip("+#!?"))
    mover_side = str(fact_sheet.get("side") or "").lower() or None
    return piece_map, allowed_squares, known_moves, mover_side


def _square_is_light(sq: str) -> bool:
    file_idx = ord(sq[0].lower()) - ord("a")
    rank_idx = int(sq[1]) - 1
    return (file_idx + rank_idx) % 2 == 1


def _owner_to_side(owner: str, mover_side: Optional[str]) -> Optional[str]:
    owner_l = (owner or "").strip().lower()
    if owner_l == "white's":
        return "white"
    if owner_l == "black's":
        return "black"
    if mover_side not in ("white", "black"):
        return None
    other = "black" if mover_side == "white" else "white"
    if owner_l == "your":
        return mover_side
    if owner_l in ("the opponent's", "opponent's", "their"):
        return other
    return None


def _check_slider_geometry(text: str) -> bool:
    """Reject impossible movement lines (bishop on a file/rank, rook on a diagonal)."""
    for pat in _SLIDER_GEOMETRY_IMPOSSIBLE_PATTERNS:
        if pat.search(text):
            return False
    return True


def _check_blocked_claim(text: str, fact_sheet: Optional[Dict[str, Any]], brain_text: str) -> bool:
    """A claim that a move blocks a bishop/rook/queen needs a real blocked-ray fact."""
    if not _BLOCK_SLIDER_RE.search(text):
        return True
    if not isinstance(fact_sheet, dict):
        return True
    return bool(fact_sheet.get("blockedRays"))


def _check_attack_geometry(text: str, fact_sheet: Optional[Dict[str, Any]]) -> bool:
    """Verify 'your <piece> on <square> ... attacks ... <square>' geometry."""
    if not isinstance(fact_sheet, dict):
        return True
    piece_map, _allowed, _moves, _side = _fact_sets(fact_sheet)
    if not piece_map:
        return True
    for m in _ATTACK_CLAIM_RE.finditer(text):
        piece = m.group(1).lower()
        sq1 = m.group(2).lower()
        sq2 = (m.group(3) or m.group(4) or "").lower()
        if not sq2 or sq1 == sq2:
            continue
        entries = piece_map.get(sq1) or []
        if not any(p == piece for (p, _c) in entries):
            continue  # the square/piece check handles a wrong piece
        df = abs(ord(sq1[0]) - ord(sq2[0]))
        dr = abs(int(sq1[1]) - int(sq2[1]))
        if piece == "bishop":
            ok = df == dr and df > 0
        elif piece == "rook":
            ok = (df == 0) != (dr == 0)
        elif piece == "queen":
            ok = (df == 0) != (dr == 0) or (df == dr and df > 0)
        elif piece == "knight":
            ok = {df, dr} == {1, 2}
        elif piece == "king":
            ok = max(df, dr) <= 1
        else:
            continue  # pawn geometry depends on direction; skip
        if not ok:
            return False
    return True


def _check_knight_ray_claims(text: str) -> bool:
    """Reject impossible ray/blocking/pin/skewer claims attributed to a knight."""
    for pat in _KNIGHT_IMPOSSIBLE_PATTERNS:
        if pat.search(text):
            return False
    return True


def _check_bishop_colors(text: str, fact_sheet: Optional[Dict[str, Any]]) -> bool:
    """Verify light-squared / dark-squared bishop claims against real board parity."""
    matches = _BISHOP_COLOR_RE.findall(text)
    if not matches:
        return True
    piece_map, _allowed, _moves, mover_side = _fact_sets(fact_sheet)
    other = ("black" if mover_side == "white" else "white") if mover_side in ("white", "black") else None
    for owner, sq_color, sq in matches:
        want_light = sq_color.lower() == "light"
        want_side = _owner_to_side(owner, mover_side)
        if sq:
            sq_l = sq.lower()
            if _square_is_light(sq_l) != want_light:
                return False
            if piece_map is not None:
                entries = piece_map.get(sq_l) or []
                bishop_sides = [c for (p, c) in entries if p == "bishop"]
                if not bishop_sides:
                    return False
                if want_side and want_side not in bishop_sides:
                    return False
        elif piece_map is not None:
            found = False
            for board_sq, entries in piece_map.items():
                if _square_is_light(board_sq) != want_light:
                    continue
                for p, c in entries:
                    if p == "bishop" and (want_side is None or c == want_side):
                        found = True
                        break
                if found:
                    break
            if not found:
                return False
    return True


def _check_facts(text: str, fact_sheet: Optional[Dict[str, Any]]) -> bool:
    piece_map, allowed_squares, known_moves, mover_side = _fact_sets(fact_sheet)
    if piece_map is None or allowed_squares is None:
        return True  # no board facts available: keep the other checks only
    before_map = (
        _piece_map_from_entries(fact_sheet.get("validPiecesBefore"))
        if isinstance(fact_sheet, dict) else {}
    )
    mentions_past = bool(_PAST_ORIGIN_RE.search(text))
    # 1) Every "(piece) on (square)" pair must exist on the current board
    # (or on the previous board when the sentence clearly refers to the past).
    for owner, piece, sq in _PIECE_PAIR_RE.findall(text):
        piece = piece.lower()
        entries = piece_map.get(sq) or []
        match = [c for (p, c) in entries if p == piece]
        if not match and mentions_past and before_map:
            b_entries = before_map.get(sq) or []
            match = [c for (p, c) in b_entries if p == piece]
        if not match:
            return False
        want = _owner_to_side(owner, mover_side)
        if want and want not in match:
            return False
    # 2) Every named square must belong to the facts.
    for sq in _SQUARE_RE.findall(text):
        if sq not in allowed_squares:
            return False
    # 3) Every named piece move must be a move from the facts.
    if known_moves:
        for token in _SAN_RE.findall(text):
            if token.rstrip("+#!?") not in known_moves:
                return False
    return True


def validate_coach_text(text: Any, fact_sheet: Dict[str, Any] | None = None,
                        brain_text: str = "", deep: bool = False) -> str:
    """Return cleaned text if it passes the AyBot rules, else ''.

    ``deep=True`` is the AI-explanation tier: identical fact verification
    (no invented pieces, squares, moves or sides; no engine words; no raw
    numbers), but the length cap is raised so the note can teach the
    principle, the consequence and the plan instead of only the event.
    """
    clean = _strip(str(text or ""))
    if not clean:
        return ""
    clean = re.sub(r"^(coach note|note|coaching note)\s*:\s*", "", clean, flags=re.I).strip()
    words = clean.split()
    if len(words) > (DEEP_MAX_WORDS if deep else MAX_WORDS):
        return ""
    digit_text = _MATE_DISTANCE_RE.sub(" mate ", clean)
    if "%" in clean or _DIGIT_RE.search(_CHESS_TOKEN_RE.sub(" move ", digit_text)):
        return ""
    low = " " + clean.lower() + " "
    if any(b in low for b in _BANNED):
        return ""
    if clean.count("\n") > 1:
        return ""
    if _sentences(clean) > (DEEP_MAX_SENTENCES if deep else MAX_SENTENCES):
        return ""
    if not _has_chess_anchor(clean, brain_text):
        return ""
    if not _check_mate_claims(clean, fact_sheet):
        return ""
    if not _check_owner_pieces(clean, fact_sheet):
        return ""
    if not _check_knight_ray_claims(clean):
        return ""
    if not _check_slider_geometry(clean):
        return ""
    if not _check_blocked_claim(clean, fact_sheet, brain_text):
        return ""
    if not _check_bishop_colors(clean, fact_sheet):
        return ""
    if not _check_attack_geometry(clean, fact_sheet):
        return ""
    if not _check_exchange_claims(clean, fact_sheet):
        return ""
    if not _check_tactic_words(clean, fact_sheet, brain_text):
        return ""
    if not _check_facts(clean, fact_sheet):
        return ""
    return clean
