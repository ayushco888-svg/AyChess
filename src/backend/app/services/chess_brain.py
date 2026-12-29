"""Deterministic AyBot chess brain.

Turns a fact sheet into a short coach note in AyBot's voice: calm, curious,
analytical, a little dry, and always in simple English.  No LLM is used.

Rules:
  * one or two short sentences, about 22 words at most
  * name the real thing on the board: piece, tactic, idea or opening
  * use simple words; do not add a square when the piece is clear enough
  * use only facts from the fact sheet; never invent a piece or a tactic
  * every fact text is written from the player's point of view ("your" /
    "the opponent's"), so the note never mixes up the two sides
  * no numbers, no percentages, no engine words
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from app.services.coach_lang import plain
from app.services.fact_sheet import VALID_LEVELS

# Cumulative concept allow-lists per level (kept for the concepts field).
_LEVEL_CONCEPTS = {
    "beginner": {"checkmate", "mateIn1", "stalemate", "draw", "blunder", "check", "basic-tactic"},
    "novice": {"missed-opportunity", "mistake", "inaccuracy", "best-move", "piece-activity", "simple-plan", "sacrifice", "forced"},
    "intermediate": {"king-safety", "opening-book", "pawn-structure", "weak-square", "evaluation-trend", "positional-note",
                     "fork", "pin", "skewer", "discoveredAttack", "discoveredCheck", "doubleCheck", "backRank",
                     "smotheredMate", "trappedPiece", "overloaded", "promotion", "deflection", "decoy",
                     "capturingDefender", "doubleAttack", "development", "loose-piece", "threat",
                     "forced", "mateIn1", "forcedMate"},
    "advanced": {"positional-theme", "calculation", "endgame", "unique-move"},
    "grandmaster": {"brilliant-sacrifice", "great-move", "candidate-move", "strategic-theme", "prophylaxis", "evaluation-gap"},
}

MAX_WORDS = 42

# Reasons that only repeat the grade name.  They add no chess idea, so the
# brain leaves them out when it already said something concrete.
_GENERIC_REASONS = (
    "it is the best move",
    "it is a strong move, very close",
    "it is a safe move that keeps your position playable",
    "a blunder is a move that gives the game away",
    "it follows a known opening line",
    "it is only a small slip",
    "in a hard position, it is the best move",
    "in a hard position, it is still a strong move",
)


def _allowed(tag: str, level: str) -> bool:
    order = ["beginner", "novice", "intermediate", "advanced", "grandmaster"]
    idx = order.index(level) if level in order else 2
    for name in order[: idx + 1]:
        if tag in _LEVEL_CONCEPTS.get(name, set()):
            return True
    return False


def _g(fs: Dict[str, Any], key: str, default: Any = None) -> Any:
    v = fs.get(key, default)
    return default if v is None else v


def _cap(text: str) -> str:
    text = (text or "").strip()
    if not text:
        return ""
    return text[0].upper() + text[1:]


def _end(text: str) -> str:
    text = (text or "").strip()
    if text and text[-1] not in ".!?":
        text += "."
    return text


# Pawn moves like d3, exd5, dxc4, e8=Q must stay lowercase at a sentence start.
_PAWN_MOVE_RE = re.compile(r"^[a-h](?:x?[a-h])?[1-8](?:=[QRBN])?[+#]?[.,!?]?$")


def _sentence(text: str) -> str:
    text = _end(_cap(text))
    # Capitalise the first letter after a full stop too ("Nice find. The knight..."),
    # but never capitalise a pawn move like exd5 or d3.
    parts = re.split(r"(?<=[.!?])\s+", text)
    out = []
    for p in parts:
        if not p:
            out.append(p)
            continue
        first = p.split()[0] if p.split() else ""
        if _PAWN_MOVE_RE.match(first):
            out.append(p)
        else:
            out.append(p[:1].upper() + p[1:])
    return " ".join(out)


def _join(*parts: str) -> str:
    return " ".join(p.strip() for p in parts if p and p.strip())


def _lower_first(text: str) -> str:
    text = (text or "").strip()
    if not text:
        return ""
    return text[0].lower() + text[1:]


def _pick(options: List[str], key: str) -> str:
    """Deterministic small variety so the coach does not repeat one line."""
    if not options:
        return ""
    total = sum(ord(c) for c in (key or "")) + len(options)
    return options[total % len(options)]


def _sentences(text: str) -> int:
    return len([p for p in re.split(r"[.!?]+(?:\s|$)", text or "") if p.strip()])


def _generic(reason: str) -> bool:
    low = (reason or "").strip().lower()
    return any(low.startswith(g) for g in _GENERIC_REASONS)


def _say(opener: str, detail: str) -> str:
    """'Careful' + 'you leave a knight loose.' -> 'Careful: you leave a knight loose.'"""
    opener = (opener or "").strip()
    detail = (detail or "").strip()
    if not detail:
        return opener if opener.endswith((".", "!", "?")) else opener + "."
    if ": " in detail:
        return f"{_end(opener)} {_sentence(detail)}"
    return f"{opener.rstrip('.').strip()}: {_lower_first(detail)}"


def _compose(first: str, second: str = "") -> str:
    """Join one or two sentences and keep the note short."""
    first = (first or "").strip()
    second = (second or "").strip()
    if first and first[-1] not in ".!?":
        first = first + "."
    if second:
        second = second[0].upper() + second[1:] if second[0].islower() and not _PAWN_MOVE_RE.match(second.split()[0]) else second
        joined = _join(first, second)
        if len(joined.split()) > MAX_WORDS or _sentences(first) >= 2:
            second = ""
        elif _sentences(first) == 1 and _sentences(second) > 1:
            # Keep only the first sentence of the second part.
            second = re.split(r"(?<=[.!?])\s+", second)[0]
    return _sentence(_join(first, second))


def _texts(items: Any) -> List[str]:
    out: List[str] = []
    for item in items or []:
        if isinstance(item, dict):
            text = item.get("text")
        else:
            text = item
        if isinstance(text, str) and text.strip() and text.strip() not in out:
            out.append(text.strip())
    return out


def _created_texts(fs: Dict[str, Any], bf: Dict[str, Any]) -> List[str]:
    """Tactic texts the move created, without the forced/mate status lines."""
    raw = bf.get("created")
    if isinstance(raw, list) and raw:
        return _texts([
            m for m in raw
            if not (isinstance(m, dict) and m.get("type") in ("forced", "mateIn1"))
        ])
    return _texts([
        t for t in (fs.get("motifsCreated") or [])
        if isinstance(t, str) and t.strip() != "you had only one legal move"
        and not t.strip().endswith("delivers mate")
    ])


def _bishop_label_for(fs: Dict[str, Any], sq: Optional[str]) -> str:
    """Return 'light-squared bishop' / 'dark-squared bishop' when known."""
    if not sq:
        return "bishop"
    bcolors = fs.get("bishopColors") if isinstance(fs.get("bishopColors"), dict) else {}
    you = bcolors.get("you") if isinstance(bcolors.get("you"), dict) else {}
    if sq in (you.get("light") or []):
        return "light-squared bishop"
    if sq in (you.get("dark") or []):
        return "dark-squared bishop"
    return "bishop"


def _short_piece_move(fs: Dict[str, Any], key: str = "") -> str:
    """'your knight takes the pawn' / 'your light-squared bishop develops' / 'you castle'."""
    piece = fs.get("movedPiece")
    captured = fs.get("capturedPiece")
    develops = bool(fs.get("movedDevelops"))
    if fs.get("isCastle"):
        return _pick(["you castle", "you castle to safety"], key)
    if fs.get("isPromotion"):
        return "your pawn promotes"
    if piece == "bishop":
        bishop_label = _bishop_label_for(fs, fs.get("toSquare"))
        if captured:
            return f"your {bishop_label} takes the {captured}"
        if develops:
            return _pick([f"your {bishop_label} develops toward the center", f"your {bishop_label} comes out to a good square"], key)
        return _pick([f"your {bishop_label} moves to a better diagonal", f"your {bishop_label} moves to a new square"], key)
    if captured and piece:
        return f"your {piece} takes the {captured}"
    if piece:
        if develops and piece in ("knight", "bishop"):
            return _pick([f"your {piece} develops toward the center", f"your {piece} comes out to a good square"], key)
        if piece == "king":
            return _pick(["your king steps to a safer square", "your king moves out of the way", "your king steps aside"], key)
        if piece == "rook":
            return _pick(["your rook moves to a more active file", "your rook slides to a better file", "your rook moves to a better square"], key)
        if piece == "queen":
            return _pick(["your queen moves out", "your queen steps to a better square"], key)
        if piece == "pawn":
            return _pick(["your pawn moves forward", "you push a pawn", "your pawn takes a bit more space"], key)
        if piece == "knight":
            return _pick(["your knight jumps to a better square", "your knight moves to a new square"], key)
        if piece == "bishop":
            return _pick(["your bishop moves to a better diagonal", "your bishop moves to a new square"], key)
        return f"your {piece} moves"
    return ""


def _capture_line(fs: Dict[str, Any], key: str) -> str:
    """Plain words for a capture, a trade or a free piece."""
    if not fs.get("isCapture"):
        return ""
    cap = fs.get("capturedPiece")
    piece = fs.get("movedPiece")
    if not cap:
        return ""
    reply = fs.get("reply") if isinstance(fs.get("reply"), dict) else {}
    takes_back = bool(reply.get("takesBack"))
    if takes_back and piece:
        if piece == cap:
            return _pick([
                f"you trade {cap}s",
                f"you swap {cap}s",
            ], key)
        return _pick([
            f"you trade your {piece} for the {cap}",
            f"you take the {cap}, and the opponent takes back your {piece}",
        ], key)
    if fs.get("wonMaterial"):
        mat = fs.get("materialAfter")
        if isinstance(mat, (int, float)) and mat > 0:
            return _pick([
                f"you win the {cap}, and nothing can take it back",
                f"you take the {cap} for free",
            ], key)
        return _pick([
            f"you take the {cap}, and nothing can take it back",
            f"you take the {cap}",
        ], key)
    return f"you take the {cap}"


def _loose_line(bf: Dict[str, Any], fs: Dict[str, Any]) -> str:
    """'your queen attacks the opponent's knight, and no piece defends it'."""
    raw = bf.get("looseEnemy") if isinstance(bf.get("looseEnemy"), list) else []
    for h in raw:
        if isinstance(h, dict) and h.get("attacker") and h.get("piece"):
            text = f"your {h['attacker']} attacks the opponent's {h['piece']}"
            if not h.get("defended"):
                text += ", and no piece defends it"
            return text
    loose = _texts(fs.get("looseEnemy"))
    if loose:
        text = plain(loose[0])
        m = re.match(r"the opponent's (\w+) is attacked by your (\w+)", text)
        if m:
            active = f"your {m.group(2)} attacks the opponent's {m.group(1)}"
            if "no piece defends it" in text:
                active += ", and no piece defends it"
            return active
        return text
    return ""


def _attacks_line(fs: Dict[str, Any], piece: Optional[str]) -> str:
    """'your queen attacks the opponent's knight and pawn'."""
    raw = _texts(fs.get("movedAttacks"))
    if not raw or not piece:
        return ""
    names: List[str] = []
    for t in raw[:3]:
        name = plain(t).replace("the opponent's ", "").strip()
        if name and name not in names:
            names.append(name)
    if not names:
        return ""
    if len(names) == 1:
        targets = f"the opponent's {names[0]}"
    else:
        targets = "the opponent's " + " and ".join(names[:2])
    return f"your {piece} attacks {targets}"


def _best_phrase(best_san: Optional[str], san: str, key: str) -> str:
    if not best_san or best_san == san:
        return ""
    return _pick([
        f"{best_san} was better.",
        f"You should have played {best_san}.",
        f"{best_san} was the move to play.",
        f"Better was {best_san}.",
    ], key)


def _opening_base(name: Optional[str]) -> str:
    if not name:
        return ""
    base = str(name).split(":")[0].strip()
    return base


def explain(fact_sheet: Dict[str, Any]) -> Dict[str, Any]:
    """Return summary, why, betterMove, concepts, confidence and verified.

    ``why`` is the complete AyBot note (one or two sentences, simple English).
    """
    fs = fact_sheet or {}
    level = _g(fs, "playerLevel", "intermediate")
    if level not in VALID_LEVELS:
        level = "intermediate"

    label = _g(fs, "label", "")
    san = _g(fs, "san", "")
    ply = fs.get("ply")
    terminal = _g(fs, "terminalAfter")
    best_san = _g(fs, "bestMoveSan")
    played_best = bool(_g(fs, "playedBestMove", False))
    is_book = bool(_g(fs, "openingBook", False))
    opening_name = _g(fs, "openingName")
    gives_check = bool(_g(fs, "givesCheck"))
    is_castle = bool(_g(fs, "isCastle"))
    is_capture = bool(_g(fs, "isCapture"))
    sacrifice = _g(fs, "sacrifice", {}) or {}
    confidence = _g(fs, "confidence", "medium")
    verified_in = bool(_g(fs, "verified", False))
    moved_piece = _g(fs, "movedPiece")
    captured_piece = _g(fs, "capturedPiece")

    bf = fs.get("boardFacts") if isinstance(fs.get("boardFacts"), dict) else {}
    mover_exposed = bool(fs.get("moverKingExposed"))
    forced_move = bool(fs.get("forcedMove") or bf.get("forcedMove"))
    mate_in_one = bool(fs.get("mateInOne") or bf.get("mateInOne"))
    fm = fs.get("forcedMate") if isinstance(fs.get("forcedMate"), dict) else {}

    created = _created_texts(fs, bf)
    missed = _texts(bf.get("missed") or fs.get("motifsMissed"))
    allowed = _texts(bf.get("allowed") or fs.get("motifsAllowed"))
    hanging = _texts(bf.get("hangingAfter") or fs.get("hangingAfter"))
    loose = _texts(bf.get("looseEnemy") or fs.get("looseEnemy"))
    key = f"{san}|{ply}|{label}"
    piece_move = _short_piece_move(fs, key)

    # Plain-English verdict for the grade, built from the classifier decision
    # and the concrete board facts.  It says what really happened, why the
    # move gets this label, and how the position changed.
    verdict = fs.get("gradeVerdict") if isinstance(fs.get("gradeVerdict"), dict) else {}
    grade = verdict.get("issue") if isinstance(verdict.get("issue"), dict) else {}
    issue_text = plain(str((grade or {}).get("text") or "").strip())
    credit_text = plain(str(verdict.get("credit") or "").strip())
    missed_s = plain(str(verdict.get("missed") or "").strip())
    grade_reason = plain(str(verdict.get("reason") or "").strip())
    consequence = plain(str(verdict.get("consequence") or "").strip())
    position_note = plain(str(verdict.get("position") or "").strip())
    grade_code = str(verdict.get("code") or "").strip()
    verdict_after = str(verdict.get("after") or "").strip()
    content = plain(created[0]) if created else ""
    forced_missed = bool(missed_s.lower().startswith("you had a forced mate"))

    capture_line = _capture_line(fs, key)
    loose_line = _loose_line(bf, fs)
    attacks_line = _attacks_line(fs, moved_piece)
    reply = fs.get("reply") if isinstance(fs.get("reply"), dict) else {}
    takes_back = bool(reply.get("takesBack"))
    save_line = ""
    if fs.get("movedWasAttacked") and moved_piece:
        save_line = _pick([
            f"your {moved_piece} was under attack, and this move saves it",
            f"your {moved_piece} steps out of danger",
        ], key)

    def good_detail() -> str:
        # A concrete tactic the move creates is the clearest story, even when
        # the move also captures (for example a pinning capture).
        if content:
            return content
        # A recapture/trade is the clearest story for a plain capture.
        if takes_back and capture_line:
            return capture_line
        if capture_line:
            return capture_line
        blocked_rays = _texts(fs.get("blockedRays") or bf.get("blockedRays"))
        if blocked_rays:
            return blocked_rays[0]
        if loose_line:
            return loose_line
        if save_line:
            return save_line
        # Positional gains: an outpost, an open file or a lasting weak spot is
        # a richer reason than a plain "piece moves" line.
        outposts = _texts(fs.get("outposts"))
        if outposts and moved_piece == "knight":
            return f"your knight on {outposts[0]} reaches a strong outpost no pawn can attack"
        protected = _texts(fs.get("protectedPassers"))
        if protected:
            return f"your protected passed pawn on {protected[0]} is hard to stop"
        open_rooks = _texts(fs.get("openFileRooks"))
        if open_rooks and moved_piece == "rook":
            return f"your rook on {open_rooks[0]} takes the open file"
        semi_rooks = _texts(fs.get("semiOpenRooks"))
        if semi_rooks and moved_piece == "rook":
            return f"your rook on {semi_rooks[0]} takes the half-open file"
        weak_squares = _texts(fs.get("weakSquaresEnemy"))
        if weak_squares and moved_piece in ("queen", "rook", "pawn"):
            return f"your move eyes the weak square on {weak_squares[0]}"
        # A normal developing move reads better than a list of attacked pieces.
        if moved_piece in ("knight", "bishop") and fs.get("movedDevelops") and piece_move:
            return piece_move
        if attacks_line:
            return attacks_line
        return piece_move

    best_phrase = _best_phrase(best_san, san, key)
    miss_with_best = ""
    if best_san and best_san != san and missed_s:
        if missed_s.lower().startswith("with "):
            miss_with_best = missed_s
        else:
            miss_with_best = f"with {best_san}, {_lower_first(missed_s)}"

    concepts: List[str] = []

    def add(tag: str) -> None:
        if tag and tag not in concepts and _allowed(tag, level):
            concepts.append(tag)

    for m in (bf.get("created") or []):
        if isinstance(m, dict) and m.get("type"):
            add(m["type"])
    for m in (bf.get("missed") or []):
        if isinstance(m, dict) and m.get("type"):
            add(m["type"])
    if sacrifice.get("is_sacrifice"):
        add("sacrifice")
    if loose:
        add("loose-piece")
    if hanging or allowed:
        add("threat")
    if fs.get("movedDevelops"):
        add("development")

    first = ""
    second = ""

    # ---------------------------------------------------------------- terminal
    if terminal == "checkmate":
        mate_line = next(
            (m.get("text") for m in (bf.get("created") or [])
             if isinstance(m, dict) and m.get("type") == "mateIn1"),
            "",
        )
        if mate_line:
            first = f"That is checkmate in one: {_lower_first(plain(mate_line))}."
            add("mateIn1")
        elif san:
            first = f"{san} delivers checkmate."
        else:
            first = "That is checkmate. Clean finish."
        add("checkmate")
    elif terminal == "stalemate":
        first = "That is stalemate. The game is a draw."
        add("stalemate")
    elif terminal == "draw":
        first = "That ends the game as a draw."
        add("draw")

    # -------------------------------------------------------------------- book
    elif is_book or label == "Book":
        note = ""
        try:
            from app.services.opening_ideas import book_note
            note = book_note(fs)
        except Exception:
            note = ""
        if not note:
            base = _opening_base(opening_name)
            note = f"Book move: this is the {base}." if base else "Book move: a normal line so far."
        first = note
        add("opening-book")

    # ------------------------------------------------------- good labels
    elif label == "Brilliant":
        add("brilliant-sacrifice")
        add("candidate-move")
        detail = good_detail()
        opener = _pick(["What a find.", "Brilliant move.", "Sharp eye.", "Lovely move."], key)
        first = _say(opener, detail) if detail else opener
        second = position_note or grade_reason
        if not second and sacrifice.get("is_sacrifice"):
            second = "You give up material on purpose, and the attack is worth more."
        add("great-move")

    elif label == "Great":
        add("great-move")
        detail = good_detail()
        opener = _pick(["Nice find.", "Great move.", "Big move.", "Well spotted."], key)
        first = _say(opener, detail) if detail else opener
        if position_note:
            second = position_note
        elif detail and grade_reason and not _generic(grade_reason) and grade_reason.lower() not in detail.lower():
            second = grade_reason
        elif not detail:
            second = grade_reason or "It is the only move that keeps your position on track."

    elif label == "Best":
        add("best-move")
        detail = good_detail()
        if not detail and grade_reason and not _generic(grade_reason):
            detail = _lower_first(grade_reason)
        opener = _pick(["Exactly right.", "Best move.", "Good call.", "Top move."], key)
        first = _say(opener, detail) if detail else opener
        if position_note:
            second = position_note
        elif detail and grade_reason and not _generic(grade_reason) and grade_reason.lower() not in detail.lower():
            second = grade_reason
        elif not detail:
            second = grade_reason if not _generic(grade_reason) else "It keeps your position strong."

    elif label == "Excellent":
        add("positional-note")
        detail = good_detail()
        if not detail and grade_reason and not _generic(grade_reason):
            detail = _lower_first(grade_reason)
        opener = _pick(["Solid move.", "Strong move.", "Very good.", "Good choice."], key)
        first = _say(opener, detail) if detail else opener
        if position_note:
            second = position_note
        elif detail and grade_reason and not _generic(grade_reason) and (
                grade_code == "lost-excellent" or len(detail.split()) <= 7):
            second = grade_reason
        elif not detail:
            second = grade_reason if not _generic(grade_reason) else "It keeps your position safe and active."

    elif label == "Good":
        add("positional-note")
        detail = good_detail()
        if not detail and grade_reason and not _generic(grade_reason):
            detail = _lower_first(grade_reason)
        opener = _pick(["Fine move.", "Normal move.", "Safe move.", "Okay move."], key)
        first = _say(opener, detail) if detail else opener
        if position_note:
            second = position_note
        elif detail and grade_reason and grade_code == "good-win-concession":
            second = grade_reason
        elif not detail:
            second = grade_reason if not _generic(grade_reason) else "It keeps your position steady."

    # ------------------------------------------------------- bad labels
    elif label in ("Inaccuracy", "Mistake", "Miss", "Blunder"):
        if label == "Inaccuracy":
            add("inaccuracy")
            opener = _pick(["Small slip.", "Not exact.", "Slightly off.", "Imprecise."], key)
        elif label == "Mistake":
            add("mistake")
            opener = _pick(["Careful.", "That is a mistake.", "Wrong idea.", "That hurts."], key)
        elif label == "Miss":
            add("missed-opportunity")
            opener = _pick(["You had a real chance here.", "Big chance missed.", "You missed a chance.", "There was a real chance here."], key)
        else:
            add("blunder")
            opener = _pick(["That is a blunder.", "Careful.", "That gives the game away.", "Ouch."], key)

        use_issue = issue_text if label in ("Inaccuracy", "Mistake", "Blunder") else ""
        if forced_missed:
            first = _sentence(_cap(missed_s))
            second = "You let it slip." if label in ("Miss", "Inaccuracy", "Mistake") else (consequence or best_phrase)
        elif use_issue:
            first = _say(opener, use_issue)
            second = consequence or miss_with_best or (
                best_phrase if best_phrase and (best_san or "") not in first else ""
            ) or (grade_reason if not _generic(grade_reason) else "")
        elif miss_with_best:
            first = _say(opener, miss_with_best)
            second = consequence or (
                grade_reason if not _generic(grade_reason) else ""
            ) or (best_phrase if best_phrase and (best_san or "") not in first else "")
        elif consequence:
            first = _say(opener, _lower_first(consequence))
            second = miss_with_best or (
                best_phrase if best_phrase and (best_san or "") not in first else ""
            ) or (grade_reason if not _generic(grade_reason) else "")
        elif best_phrase:
            # Say what the move does, then why it is not exact.
            what = loose_line or credit_text or capture_line
            if what and label == "Inaccuracy":
                first = _say(opener, what)
                second = _cap(best_phrase)
            else:
                first = _say(opener, _lower_first(best_phrase))
                second = grade_reason if not _generic(grade_reason) else ""
        elif missed_s:
            first = _say(opener, missed_s)
            second = ""
        elif piece_move:
            first = _say(opener, piece_move)
            second = grade_reason if not _generic(grade_reason) else ""
        else:
            first = opener
            second = grade_reason if not _generic(grade_reason) else ""
        if _sentences(_compose(first, second)) < 2 and not second:
            defaults = {
                "Inaccuracy": "Your game is still fine.",
                "Mistake": "It gives the opponent a chance to take over.",
                "Miss": "You let the chance go.",
                "Blunder": "That move gives the game away.",
            }
            if not use_issue and not miss_with_best and not consequence and not best_phrase:
                second = defaults.get(label, "")

    else:
        add("positional-note")
        if piece_move:
            first = _sentence(_cap(piece_move))
        else:
            first = "The move is played."

    # Pawn structure: a capture or recapture that leaves the opponent with
    # doubled pawns is a real, simple idea worth one short sentence.
    if not second and label in ("Best", "Excellent", "Good", "Great") and fs.get("givesDoubledPawns"):
        second = "You also give the opponent doubled pawns."
        add("pawn-structure")

    # Forced move: only one legal move existed in the position.
    if forced_move and not mate_in_one and not second and "only legal move" not in first.lower() and "only move" not in first.lower():
        if label in ("Best", "Excellent", "Good"):
            second = "It was your only legal move."
            add("forced")
        elif label in ("Inaccuracy", "Mistake", "Blunder"):
            second = "You had no other legal move."
            add("forced")

    # Extra colour: check on a good move, or a king-safety note on a bad one.
    if not second and label in ("Best", "Excellent", "Good", "Great") and gives_check and "check" not in first.lower() and not is_castle:
        second = "The check gives the opponent no time to rest."
        add("check")
    if not second and label in ("Mistake", "Blunder", "Inaccuracy") and mover_exposed and "king" not in first.lower():
        second = "Your king is also open now."
        add("king-safety")
    if not first:
        first = "This move is worth a closer look."

    text = _compose(first, second)

    better_move = None
    if label in ("Inaccuracy", "Mistake", "Miss", "Blunder") or not played_best:
        if best_san and best_san != san:
            better_move = best_san

    if label in ("Brilliant", "Great", "Miss"):
        verified = verified_in
    elif confidence in ("medium", "low"):
        verified = False
    else:
        verified = True
    if not verified_in and confidence != "high":
        verified = False

    return {
        "concepts": concepts,
        "summary": first,
        "why": text,
        "betterMove": better_move,
        "confidence": confidence,
        "verified": verified,
    }
