"""Explain the GRADE of a move in plain English.

The classifier decides the label.  This module looks at the classifier's
decision (``evidence.labelDecision``), the evaluation before and after the
move, and the concrete board facts (tactics, hanging pieces, the better move)
and answers three questions:

  * what really happened in this move?      -> ``issue`` / ``credit`` / ``missed``
  * why does the move get this grade?       -> ``reason``
  * how did the position change?            -> ``consequence``

Every sentence is simple English, uses no numbers, no percentages and no
engine words.  It is written from the player's point of view.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.services.coach_lang import plain


def _num(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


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


def _word(win: Optional[float]) -> Optional[str]:
    """One plain word for a winning chance (mover's view)."""
    if win is None:
        return None
    if win >= 75.0:
        return "winning"
    if win >= 60.0:
        return "better"
    if win > 40.0:
        return "equal"
    if win > 25.0:
        return "worse"
    return "losing"


_ORDER = ["losing", "worse", "equal", "better", "winning"]


def _swing(before: Optional[str], after: Optional[str], label: str) -> str:
    """Describe the real change in the position after a bad move."""
    if not before or not after:
        return ""
    if before == after:
        if label not in ("Inaccuracy", "Mistake", "Blunder", "Miss"):
            return ""
        if after == "winning":
            return "You are still winning, but the move lets the opponent back into the game."
        if after == "better":
            return "You are still better, but the move gives back part of your lead."
        if after == "losing":
            return "You were already losing, and the move makes it worse."
        if after == "equal" and label in ("Mistake", "Blunder"):
            # An Inaccuracy keeps its concrete story (a won pawn, a small
            # slip); this generic line is only for the heavier grades.
            return "The game stays about level, but this move gives the opponent a chance."
        return ""
    if _ORDER.index(after) > _ORDER.index(before):
        return ""
    if before == "winning" and after == "equal":
        return "You had a winning game, and now it is equal."
    if before == "winning" and after == "better":
        return "You had a winning game, and now you are only better."
    if before == "winning":
        return f"You were winning, and now you are {after}."
    if before == "better" and after == "equal":
        return "You were better, and now the game is equal."
    if before == "better":
        return f"You were better, and now you are {after}."
    if before == "equal":
        return f"The game was equal, and now you are {after}."
    if before == "worse" and after == "losing":
        return "You were already worse, and now you are losing."
    return f"You were {before}, and now you are {after}."


def _issue(fs: Dict[str, Any], bf: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """The concrete problem in a bad move, strongest fact first."""
    before_mate = _num(fs.get("beforeMate"))
    after_mate = _num(fs.get("afterMate"))
    allows_mate = after_mate is not None and after_mate < 0 and not (
        before_mate is not None and before_mate < 0
    )
    allowed = _texts(fs.get("motifsAllowed") or bf.get("allowed"))
    if allows_mate:
        # Prefer the exact forced-mate distance when the engine gave one, then
        # the concrete mate-in-one reply (with its SAN), then a plain fallback.
        forced_text = next((t for t in allowed if "forced mate in" in t.lower()), "")
        mate_text = next((t for t in allowed if "checkmate" in t.lower()), "")
        return {"kind": "mate", "text": forced_text or mate_text or "you allow a forced checkmate"}
    hanging = _texts(fs.get("hangingAfter") or bf.get("hangingAfter"))
    reply = fs.get("reply") if isinstance(fs.get("reply"), dict) else {}
    if hanging:
        text = hanging[0]
        # Name the concrete refutation when the opponent's reply simply takes
        # the piece that was left hanging (for example "bxc5 wins it").
        rep_san = reply.get("san")
        rep_cap = reply.get("capturedPiece")
        if (reply.get("isCapture") and rep_san and rep_cap
                and f"your {rep_cap}" in text and "no piece defends it" in text
                and "your king" not in text):
            return {"kind": "hanging", "text": f"{text}, so {rep_san} wins it"}
        return {"kind": "hanging", "text": text}
    # A multi-capture exchange gives the real net result (for example a
    # bishop takes a knight, a pawn takes the bishop, a knight takes the pawn:
    # the opponent only wins a pawn, not the knight).
    exchanges = _texts(fs.get("exchangeSequences") or bf.get("exchangeSequences"))
    if exchanges:
        return {"kind": "exchange", "text": exchanges[0]}
    if allowed:
        return {"kind": "allowed", "text": allowed[0]}
    # The opponent's best reply simply wins a piece or a pawn.
    if reply.get("isCapture") and reply.get("capturedPiece"):
        san = reply.get("san")
        piece = reply.get("capturedPiece")
        if san:
            return {"kind": "reply-capture", "text": f"the opponent can win your {piece} with {san}"}
        return {"kind": "reply-capture", "text": f"the opponent can win your {piece}"}
    return None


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


def _credit(fs: Dict[str, Any], bf: Dict[str, Any]) -> str:
    """The concrete good thing this move does, if any."""
    raw_created = bf.get("created") or []
    if isinstance(raw_created, list) and raw_created:
        created = _texts([
            m for m in raw_created
            if not (isinstance(m, dict) and m.get("type") in ("forced", "mateIn1"))
        ])
    else:
        created = _texts([
            t for t in (fs.get("motifsCreated") or [])
            if isinstance(t, str) and t.strip() not in ("you had only one legal move",)
            and not t.strip().endswith("delivers mate")
        ])
    if created:
        return created[0]
    blocked_rays = _texts(fs.get("blockedRays") or bf.get("blockedRays"))
    if blocked_rays:
        return blocked_rays[0]
    loose = _texts(fs.get("looseEnemy") or bf.get("looseEnemy"))
    if loose:
        return loose[0]
    if fs.get("wonMaterial") and fs.get("capturedPiece") and fs.get("toSquare"):
        return f"you win the opponent's {fs.get('capturedPiece')} on {fs.get('toSquare')}"
    if fs.get("isCastle"):
        return "you castle and bring your king to safety"
    moved_piece = fs.get("movedPiece")
    if moved_piece == "bishop":
        moved_piece = _bishop_label_for(fs, fs.get("toSquare"))
    moved_attacks = _texts(fs.get("movedAttacks") or bf.get("movedAttacks"))
    if moved_attacks and moved_piece and fs.get("toSquare"):
        return f"your {moved_piece} on {fs.get('toSquare')} attacks {moved_attacks[0]}"
    if fs.get("givesCheck") and moved_piece and fs.get("toSquare"):
        return f"your {moved_piece} on {fs.get('toSquare')} gives check"
    if fs.get("movedDevelops") and moved_piece and fs.get("toSquare"):
        return f"your {moved_piece} goes to {fs.get('toSquare')} and joins the game"
    if moved_piece and fs.get("toSquare"):
        if fs.get("capturedPiece"):
            return f"your {moved_piece} takes the {fs.get('capturedPiece')} on {fs.get('toSquare')}"
        return f"your {moved_piece} goes to {fs.get('toSquare')}"
    return ""


def _missed_text(fs: Dict[str, Any], bf: Dict[str, Any]) -> str:
    """What the better move did that the played move did not."""
    missed = _texts(bf.get("missed") or fs.get("motifsMissed"))
    if missed:
        return missed[0]
    return ""


def _reason(label: str, code: str, fs: Dict[str, Any], before: Optional[str],
            after: Optional[str], issue_kind: str = "") -> str:
    """One short sentence: why the move gets this exact grade."""
    best_san = fs.get("bestMoveSan")
    played_best = bool(fs.get("playedBestMove"))
    fm = fs.get("forcedMate") if isinstance(fs.get("forcedMate"), dict) else {}
    in_trouble_before = before in ("losing", "worse")
    improved = bool(
        after and before and _ORDER.index(after) > _ORDER.index(before)
    )
    if label == "Brilliant":
        return "It is the only move that works, and the material you give up is worth less than the attack."
    if label == "Great":
        if in_trouble_before:
            if after == "equal" or improved:
                return "It is the only move that saves the game."
            if after in ("losing", "worse"):
                return "It is the only move that keeps you in the game."
        if code == "great-unique-defense":
            return "It is the only move that keeps your position alive."
        if code == "great-unique-sacrifice":
            return "It is the only move that works, and the sacrifice is worth it."
        if code == "great-unique-check":
            return "It is the only check that works here."
        if code == "great-unique-capture":
            return "It is the only capture that works here."
        if code == "great-unique-continuation":
            return "It is the only move that keeps your win safe."
        if code == "great-sacrifice":
            return "Only this move gives up material and stays safe."
        return "It is the only move that keeps your position on track."
    if label == "Best":
        if fm.get("kept") and (fm.get("in") or 0) >= 2:
            return "It starts a forced mate."
        if code == "best-checkmate" or fs.get("mateInOne"):
            return "It is checkmate in one."
        if in_trouble_before:
            if after == "equal" or improved:
                return "It is the move that saves the game."
            return "In a hard position, it is the best move."
        if after == "winning":
            return "It is the best move and keeps your winning position."
        if after == "better":
            return "It is the best move and keeps your lead."
        if after == "equal":
            return "It is the best move and keeps the game level."
        return "It is the best move in the position."
    if label == "Excellent":
        if in_trouble_before:
            if after == "equal" or improved:
                return "It is a strong move that saves the game."
            return "In a hard position, it is still a strong move."
        if after == "winning":
            return "It keeps your winning position almost intact."
        return "It is a strong move, very close to the best one."
    if label == "Good":
        if in_trouble_before:
            return "In a hard position, it holds things together."
        if code == "lost-good":
            return "In a hard position, it holds things together."
        if code == "good-win-concession" or (after == "winning" and not played_best):
            return "It keeps your winning position, but you had a sharper move."
        if after == "winning":
            return "It keeps your winning position safe."
        if after == "better":
            return "It keeps your lead without any risk."
        if after == "worse" or after == "losing":
            return "It is a safe move in a hard position."
        return "It is a safe move that keeps your position playable."
    if label == "Book":
        return "It follows a known opening line."
    if label == "Inaccuracy":
        if code == "lost-inaccuracy":
            return "It makes a hard position a little harder."
        if issue_kind == "hanging":
            return "It leaves a piece loose for no reason."
        return "It is only a small slip, and your game is still fine."
    if label == "Mistake":
        if code == "lost-mate":
            return "In a lost position, it allows a quick checkmate."
        if code == "lost-mistake" or (in_trouble_before and after in ("losing", "worse")):
            return "It makes a hard position even harder."
        if before == "winning":
            return "It gives back most of your winning advantage."
        if before == "better":
            return "It gives back part of your advantage."
        if before == "equal":
            return "It hands the opponent a real chance to take over."
        return "It gives the opponent a real chance to take over."
    if label == "Miss":
        if fm.get("missed") and (fm.get("in") or 0) >= 2:
            return "You had a forced mate and did not play it."
        if code == "missed-mate":
            return "You had a forced checkmate here and let it go."
        if before in ("winning", "better"):
            return "You had a real chance to finish the game."
        return "You had a real chance to win here and did not take it."
    if label == "Blunder":
        if before == "winning":
            return "It throws away your winning position."
        if before == "better":
            return "It gives back your whole advantage."
        if before == "equal":
            return "It hands the opponent a winning position."
        if in_trouble_before:
            return "In a bad position, this move makes things much worse."
        return "A blunder is a move that gives the game away."
    return ""


def _position_note(label: str, before: Optional[str], after: Optional[str]) -> str:
    """How the game stands when a good move comes in a hard position."""
    if label not in ("Brilliant", "Great", "Best", "Excellent", "Good"):
        return ""
    if before not in ("losing", "worse") or not after:
        return ""
    improved = _ORDER.index(after) > _ORDER.index(before)
    if after == "equal" or improved:
        if after == "winning":
            return "You were in trouble, and this move turns the game around."
        return "You were in trouble, and this move keeps you in the game."
    if after in ("losing", "worse"):
        # Only the rare moves that keep a bad game alive get this note.
        if label in ("Brilliant", "Great"):
            return "You were in a hard spot, and this move keeps you fighting."
        return ""
    return ""


def explain_grade(fs: Dict[str, Any]) -> Dict[str, Any]:
    """Return the plain-English verdict for the move's grade."""
    fs = fs or {}
    bf = fs.get("boardFacts") if isinstance(fs.get("boardFacts"), dict) else {}
    label = str(fs.get("label") or "")
    decision = fs.get("labelDecision") if isinstance(fs.get("labelDecision"), dict) else {}
    code = str(decision.get("code") or "")
    before = _word(_num(fs.get("winPercentBefore")))
    after = _word(_num(fs.get("winPercentAfter")))
    loss = _num(fs.get("winPercentLoss"))

    # Old stored reviews have no labelDecision.  Rebuild the usual code from
    # the label and the loss so the text still explains the grade.
    if not code:
        if label == "Blunder":
            code = "blunder"
        elif label == "Mistake":
            code = "mistake"
        elif label == "Inaccuracy":
            code = "inaccuracy"
        elif label == "Miss":
            code = "missed-chance"
        elif label == "Good":
            code = "good"
        elif label == "Excellent":
            code = "excellent"
        elif label == "Best":
            code = "best-top"
        elif label == "Book":
            code = "book"
        elif label == "Great":
            code = "great-unique-forcing" if (loss is not None and loss <= 0.15) else "great-unique"
        elif label == "Brilliant":
            code = "brilliant-sacrifice"

    bad = label in ("Inaccuracy", "Mistake", "Blunder", "Miss")
    issue = _issue(fs, bf) if label in ("Inaccuracy", "Mistake", "Blunder") else None
    credit = plain(_credit(fs, bf))
    missed = plain(_missed_text(fs, bf)) if label in ("Inaccuracy", "Mistake", "Miss", "Blunder") else ""
    if issue and issue.get("text"):
        issue["text"] = plain(issue["text"])
    consequence = _swing(before, after, label)
    if issue and issue.get("kind") == "mate" and before in ("worse", "losing"):
        consequence = "The game was already hard, and now checkmate is forced."
    issue_kind = str((issue or {}).get("kind") or "")
    reason = _reason(label, code, fs, before, after, issue_kind)
    position_note = _position_note(label, before, after)

    best_san = fs.get("bestMoveSan")
    san = fs.get("san")
    best = best_san if best_san and san and best_san != san else ""

    return {
        "label": label,
        "code": code,
        "before": before,
        "after": after,
        "issue": issue,
        "credit": credit,
        "missed": missed,
        "best": best,
        "reason": reason,
        "consequence": consequence,
        "position": position_note,
        "decision": dict(decision) if decision else {},
    }
