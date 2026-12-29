"""Named chess principles for the AyBot coach.

Maps the concrete facts from the fact sheet to the classical principles a
human coach would quote.  Each entry is a short principle name plus a
one-line lesson written in simple English.  The deep AI prompt gets the
principles that match this exact position, so the note can teach the idea
behind the move, not only the event.

Only facts that exist in the fact sheet can produce a principle.  Nothing is
invented here: if the detector did not find the feature, the principle is
not offered.
"""
from __future__ import annotations

from typing import Any, Dict, List

# Principle pools by theme.  Level gates: beginner sees the first entries
# that need no theory; advanced also sees the strategic ones.
_BEGINNER = "beginner"
_NOVEL = "novice"
_INTERMEDIATE = "intermediate"
_ADVANCED = "advanced"

_LEVEL_ORDER = ["beginner", "novice", "intermediate", "advanced", "grandmaster"]


def _level_rank(level: str) -> int:
    try:
        return _LEVEL_ORDER.index(level)
    except ValueError:
        return 2  # intermediate


def build_principles(fact_sheet: Dict[str, Any], player_level: str = "intermediate") -> List[Dict[str, str]]:
    """Return the principles relevant to this position, strongest first."""
    fs = fact_sheet or {}
    bf = fs.get("boardFacts") if isinstance(fs.get("boardFacts"), dict) else {}
    rank = _level_rank(player_level)
    out: List[Dict[str, str]] = []

    def add(name: str, lesson: str, min_level: str = _BEGINNER) -> None:
        if _level_rank(min_level) <= rank:
            out.append({"principle": name, "lesson": lesson})

    pawns_mover = ((bf.get("pawns") or {}).get("mover") or {})
    pawns_opp = ((bf.get("pawns") or {}).get("opponent") or {})
    act_mover = ((bf.get("activity") or {}).get("mover") or {})
    act_opp = ((bf.get("activity") or {}).get("opponent") or {})
    ks_mover = ((bf.get("kingSafety") or {}).get("mover") or {})
    weak_opp = ((bf.get("weakSquares") or {}).get("opponent") or [])
    weak_mover = ((bf.get("weakSquares") or {}).get("mover") or [])
    stuck_mover = ((bf.get("stuckDefenders") or {}).get("mover") or [])
    stuck_opp = ((bf.get("stuckDefenders") or {}).get("opponent") or [])
    hanging = fs.get("hangingAfter") or []
    loose = fs.get("looseEnemy") or []
    label = str(fs.get("label") or "")
    phase = str(bf.get("phase") or fs.get("phase") or "")
    undeveloped = int(act_mover.get("undeveloped") or 0)

    # --- Safety and material (the base layer every level needs)
    if hanging:
        add(
            "Loose pieces drop off",
            "an undefended piece is a target; before every move check what stands unprotected",
        )
    if stuck_mover:
        add(
            "Tied pieces have no freedom",
            "a piece forced to guard another cannot join the game; untie it or remove the attack",
        )
    if stuck_opp:
        add(
            "Put the opponent's pieces in handcuffs",
            "when an enemy piece must stay and guard, attack something else and it cannot help",
        )
    if (ks_mover.get("exposed")):
        add(
            "The king is a piece too",
            "an open king is a permanent target; keep the pawn shield intact and the files near it closed",
        )
    if int(fs.get("opponentKingAttackers") or 0) >= 2:
        add(
            "Attack the king with more pieces",
            "a king under attack by several pieces cracks; bring one more attacker before the defense settles",
        )
    if fs.get("mobilityWord") == "you have more freedom of movement":
        add(
            "Active pieces win games",
            "pieces with more safe squares can switch from one plan to another; keep your pieces free",
        )
    # --- Development and activity
    if phase == "opening" and undeveloped >= 2:
        add(
            "Develop with purpose",
            "bring every piece toward the center before starting a fight; idle pieces are lost tempi",
        )
    if act_mover.get("outposts"):
        add(
            "Knights love outposts",
            "a knight on a square no enemy pawn can attack is often as strong as a rook",
        )
    if weak_opp:
        add(
            "Weak squares are forever",
            "a hole no pawn can challenge stays weak the whole game; put a piece there and it commands",
        )
    if act_mover.get("openFileRooks") or act_mover.get("semiOpenFileRooks"):
        add(
            "Rooks belong on open files",
            "a rook on an open or half-open file sees the whole board and attacks down the enemy camp",
        )
    if act_opp.get("badBishops"):
        add(
            "Bad bishop behind its own pawns",
            "a bishop blocked by friendly pawns sees nothing; free it or trade it for an active piece",
        )
    if act_mover.get("bishopPair"):
        add(
            "The bishop pair is an asset",
            "two bishops cover both colours and grow stronger as pawns come off",
        )
    # --- Pawn structure
    if pawns_mover.get("isolatedFiles"):
        add(
            "Isolated pawns are islands",
            "a pawn with no neighbours cannot be defended by pawns and needs a piece forever",
        )
    if pawns_mover.get("backwardPawns"):
        add(
            "Backward pawns stay behind",
            "a pawn that cannot be defended by its neighbours is a lasting weakness on an open file",
        )
    if pawns_mover.get("islands") and int(pawns_mover.get("islands")) >= 3:
        add(
            "Keep the pawns connected",
            "pawns split into many groups cannot defend each other; each island needs its own guard",
        )
    if any(p.get("protected") for p in (pawns_mover.get("passedPawns") or [])):
        add(
            "Protected passers run alone",
            "a passed pawn guarded by another pawn cannot be stopped cheaply; push it and the enemy panics",
        )
    elif pawns_mover.get("passedPawns"):
        add(
            "Passed pawns must be pushed",
            "every step a passed pawn takes makes it stronger; race it forward before the pieces settle",
        )
    if fs.get("givesDoubledPawns") and pawns_opp.get("doubledFiles"):
        add(
            "Doubled pawns cannot defend",
            "two pawns on one file cannot protect each other; the front one and the square behind go weak",
        )
    if phase == "endgame":
        add(
            "Endgame: the king earns its keep",
            "with few pieces left the king becomes a fighting piece; walk it toward the action",
        )
    # --- Teaching moments by grade
    if label == "Blunder":
        add(
            "Checks, captures, threats",
            "before moving, look at every check, capture and threatening move; most blunders hide there",
        )
    elif label == "Miss":
        add(
            "Winning positions demand winning moves",
            "when you are better, look for the move that ends the fight; quiet moves let the opponent breathe",
        )
    # --- Advanced-only layers
    if rank >= _level_rank(_ADVANCED):
        if act_mover.get("space", 0) - act_opp.get("space", 0) >= 6:
            add(
                "Space wins slowly",
                "more room means every piece improves; trade the bad pieces, not the good ones",
            )
        if weak_mover:
            add(
                "Prophylaxis first",
                "ask what the opponent wants before planning your own move; fix your worst square early",
            )
    # Keep the list tight: the prompt shows only the strongest few.
    return out[:5]
