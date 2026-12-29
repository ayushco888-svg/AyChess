"""Simple opening ideas for the coach.

Book moves should sound like an opening lesson, not like a tactics drill.
This module looks up the opening name before and after the move in the local
Lichess opening database and turns it into one plain sentence:

  * a known opening      -> "Book move: this is the Italian Game. Both sides
                             develop fast, and White's bishop aims at f7."
  * an opening change    -> "Book move: this was the King's Pawn Game, and now
                             it turns into the Sicilian Defense. ..."
  * an unknown line      -> "Book move: a normal line so far. Your knight
                             develops toward the center."

Only opening names and the move itself are used.  No engine data.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

MAX_WORDS = 30

_CENTER_PAWN_SQUARES = {"e4", "d4", "e5", "d5"}

# Simple idea for the most common opening families.  Written so it reads well
# for either side: "This is the Sicilian Defense. ..."
_OPENING_IDEAS: Dict[str, str] = {
    "King's Pawn Game": "both sides rush to take a share of the center",
    "Queen's Pawn Game": "White takes the center with a pawn and builds a solid base",
    "Sicilian Defense": "Black trades a wing pawn for a center pawn and fights back on the queenside",
    "French Defense": "Black builds a solid pawn chain and strikes back at the center later",
    "Caro-Kann Defense": "Black supports the center with pawns and keeps a safe, solid position",
    "Scandinavian Defense": "Black challenges the center pawn right away and looks for a quick trade",
    "Pirc Defense": "Black lets White take the center first, then attacks it with pieces",
    "Modern Defense": "Black keeps the pawns back and aims at the center from far away",
    "Alekhine Defense": "Black invites White's pawns forward, then attacks them",
    "Nimzowitsch Defense": "Black puts a knight out early to surprise White and contest the center",
    "Italian Game": "both sides develop fast, and White's bishop aims at the weak f7 square",
    "Ruy Lopez": "White's bishop pressures the knight that guards the center pawn",
    "Scotch Game": "White opens the center early to get free piece play",
    "Vienna Game": "White develops fast and prepares a quick attack on the king",
    "King's Gambit": "White offers a wing pawn to pull Black's center pawn away",
    "Bishop's Opening": "White aims the bishop at Black's weak f7 square right away",
    "Petrov's Defense": "Black copies White and mirrors the fight for the center",
    "Philidor Defense": "Black defends the center and keeps a compact, solid setup",
    "Four Knights Game": "both sides bring their knights out first and fight for the center",
    "Queen's Gambit": "White offers a wing pawn to pull Black's center pawn away",
    "Queen's Gambit Declined": "Black keeps the center strong and refuses the free pawn",
    "Queen's Gambit Accepted": "Black takes the pawn and gives up the center for a moment",
    "Slav Defense": "Black defends the center pawn with a pawn and stays solid",
    "Semi-Slav Defense": "Black builds a strong pawn triangle and keeps the center flexible",
    "English Opening": "White takes space on the queenside and attacks the center from the side",
    "King's Indian Defense": "Black lets White take the center, then hits it with pawns and pieces",
    "Nimzo-Indian Defense": "Black pins White's knight and fights for the center with pieces",
    "Queen's Indian Defense": "Black controls the long diagonal and keeps the center balanced",
    "Grünfeld Defense": "Black lets White build a big center, then attacks it right away",
    "Benoni Defense": "Black gets an active game with pieces against White's big center",
    "Catalan Opening": "White's bishop watches the long diagonal while the center stays calm",
    "Dutch Defense": "Black grabs space on the kingside with a pawn and plays for an attack",
    "Indian Defense": "Black controls the center with pieces instead of pawns",
    "Zukertort Opening": "White develops a knight first and keeps the pawn moves flexible",
    "Réti Opening": "White attacks the center from the side with pieces and pawns",
    "London System": "White builds a solid setup and aims the bishop at the kingside",
    "King's Indian Attack": "White builds a solid setup and attacks on the kingside later",
    "Tarrasch Defense": "Black accepts an isolated pawn to get fast piece play",
    "Bogo-Indian Defense": "Black checks on the queenside to avoid the main lines",
    "Scotch Gambit": "White gives a pawn for fast development and open lines",
}

# First moves: the move itself is the whole lesson.
_FIRST_MOVES: Dict[str, str] = {
    "e4": "this is the most popular first move in chess. Your pawn takes the center and opens lines for your queen and bishop.",
    "d4": "this is one of the most popular first moves. Your pawn takes the center and opens the way for your pieces.",
    "Nf3": "a flexible first move. Your knight develops toward the center and controls key squares.",
    "c4": "a popular first move. Your pawn takes space on the queenside and starts the English Opening.",
    "g3": "a quiet first move. Your bishop will watch the long diagonal from the side.",
    "b3": "a quiet first move. Your bishop will watch the long diagonal from the queenside.",
    "f4": "an attacking first move. Your pawn grabs space on the kingside and eyes the center.",
    "e3": "a calm first move. Your pawn supports the center and frees your bishop.",
    "d3": "a calm first move. Your pawn supports the center and frees your pieces.",
    "c3": "a flexible first move. Your pawn supports a future push in the center.",
    "Nc3": "a flexible first move. Your knight develops fast and fights for the center.",
    "b4": "a rare first move. Your pawn grabs space on the queenside.",
    "g4": "a risky first move. Your pawn grabs space on the kingside but weakens your king.",
    "f3": "a passive first move. Your pawn supports the center but blocks your knight.",
    "a3": "a slow first move. Your pawn takes a little space on the queenside.",
    "h3": "a slow first move. Your pawn takes a little space on the kingside.",
    "a4": "a slow first move. Your pawn grabs a little space on the queenside.",
    "h4": "a risky first move. Your pawn grabs space on the kingside but weakens your king.",
    "Nh3": "a rare first move. Your knight goes to the edge and is far from the center.",
    "Na3": "a rare first move. Your knight goes to the edge and is far from the center.",
}


def _split_name(name: Optional[str]) -> Tuple[str, str]:
    if not name:
        return "", ""
    parts = str(name).split(":", 1)
    base = parts[0].strip()
    variation = parts[1].strip() if len(parts) > 1 else ""
    return base, variation


def _recognise(fen: Optional[str]) -> Dict[str, str]:
    if not fen:
        return {"name": "", "base": "", "variation": ""}
    try:
        from app.services.openings import get_opening_database
        result = get_opening_database().recognise(fen=str(fen))
        if result.get("available") and result.get("recognised") and result.get("name"):
            base, variation = _split_name(result.get("name"))
            return {"name": str(result.get("name")), "base": base, "variation": variation}
    except Exception:
        pass
    return {"name": "", "base": "", "variation": ""}


def opening_context(fs: Dict[str, Any]) -> Dict[str, Any]:
    """Opening name before and after the move, plus the change between them."""
    after = _recognise(fs.get("fenAfter") or fs.get("fen"))
    before = _recognise(fs.get("fenBefore"))
    base_after, base_before = after["base"], before["base"]
    transition = bool(base_after and base_before and base_after != base_before)
    entered = bool(base_after and not base_before)
    variation_change = bool(
        base_after and base_before and base_after == base_before
        and after["variation"] and after["variation"] != before["variation"]
    )
    return {
        "name": after["name"],
        "base": base_after,
        "variation": after["variation"],
        "previousName": before["name"],
        "previousBase": base_before,
        "transition": transition,
        "entered": entered,
        "variationChange": variation_change,
    }


def _move_idea(fs: Dict[str, Any]) -> str:
    """A simple idea for a book move when the opening name is not known."""
    if fs.get("capturedPiece"):
        return f"You take the {fs.get('capturedPiece')}."
    if fs.get("isCastle"):
        return "You castle to keep your king safe."
    piece = fs.get("movedPiece")
    to_sq = str(fs.get("toSquare") or "")
    if piece == "pawn":
        if to_sq in _CENTER_PAWN_SQUARES:
            return "Your pawn takes the center."
        return "You take a little more space with a pawn."
    if piece in ("knight", "bishop") and (fs.get("movedDevelops") or fs.get("boardFacts", {}).get("movedDevelops")):
        return f"You develop your {piece} toward the center."
    if piece in ("knight", "bishop"):
        return f"Your {piece} moves to a more active square."
    if piece == "queen":
        return "Your queen comes out to an active square."
    if piece == "rook":
        return "Your rook moves to a more active file."
    return ""


def _idea_sentence(base: str, fs: Dict[str, Any]) -> str:
    idea = _OPENING_IDEAS.get(base)
    if not idea and ", with " in base:
        idea = _OPENING_IDEAS.get(base.split(", with ")[0].strip())
    if idea:
        return idea[:1].upper() + idea[1:] + "."
    return _move_idea(fs)


def _plain_variation(variation: str) -> bool:
    """True when the variation name says something useful."""
    low = variation.lower()
    if not variation or len(variation.split()) > 6:
        return False
    return not any(w in low for w in ("normal", "standard", "main line", "main-line", "variation"))


def _fit(parts: list) -> str:
    """Join sentence parts and keep the note at or under MAX_WORDS."""
    while parts:
        text = " ".join(p for p in parts if p)
        if len(text.split()) <= MAX_WORDS:
            return text
        parts = parts[:-1]
    return ""


def book_note(fs: Dict[str, Any]) -> str:
    """One or two simple sentences for a Book move."""
    ctx = fs.get("openingContext") if isinstance(fs.get("openingContext"), dict) else {}
    if not ctx:
        ctx = opening_context(fs)
    san = str(fs.get("san") or "")
    ply = fs.get("ply")
    base = str(ctx.get("base") or "")
    prev_base = str(ctx.get("previousBase") or "")
    variation = str(ctx.get("variation") or "")
    if not base and fs.get("openingName"):
        base, variation = _split_name(fs.get("openingName"))

    # 1) The very first move of the game: teach the move itself.
    if ply == 1 and san in _FIRST_MOVES:
        return f"Book move: {_FIRST_MOVES[san]}"

    # 2) This move changes the opening (a real transposition or a new family).
    #    In the first moves the new name is simply the opening name.
    if ctx.get("transition") and prev_base and base:
        if ply and ply <= 4:
            head = f"Book move: this is the {base}."
        else:
            head = f"Book move: this was the {prev_base}, and now it turns into the {base}."
        text = _fit([head, _idea_sentence(base, fs)])
        if text:
            return text

    # 3) The game reaches a named opening for the first time.
    if base and not prev_base:
        if ply and ply > 4:
            head = f"Book move: now the game reaches the {base}."
        else:
            head = f"Book move: this is the {base}."
        idea = _idea_sentence(base, fs)
        text = _fit([head, idea])
        if text:
            return text

    # 4) Same opening family, but a new named variation that adds information.
    if base and variation and ctx.get("variationChange") and _plain_variation(variation):
        head = f"Book move: this is still the {base}, now the {variation} line."
        text = _fit([head, _idea_sentence(base, fs)])
        if text:
            return text

    # 5) Normal book move inside the same opening: talk about the move itself
    #    instead of repeating the same opening idea on every ply.
    if base:
        idea = _move_idea(fs)
        if idea:
            return _fit([f"Book move: a normal move in the {base}.", idea])
        return _fit([f"Book move: you follow the {base} line."])

    # 6) No opening name: keep it simple and about the move.
    idea = _move_idea(fs)
    if idea:
        return _fit(["Book move: a normal line so far.", idea])
    return "Book move: a normal line so far."
