"""Deterministic AyChess move classification.

The engine is the source of objective chess facts (evaluations, best moves,
candidate lines, mate scores).  This module turns those facts and the game
context into exactly one of AyChess's ten labels for one played ply.

The rules are intentionally independent from the Lichess-style accuracy
calculation: accuracy stays a win-chance percentage, while classification
uses evaluation loss, winning-chance loss, candidate-move gaps, material
sacrifices, forcing checks/mates and opening-book membership.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import chess

LABELS = (
    "Brilliant", "Great", "Best", "Excellent", "Good", "Book",
    "Inaccuracy", "Mistake", "Miss", "Blunder",
)
SYMBOLS = {
    "Brilliant": "!!", "Great": "!", "Best": "★", "Excellent": "!",
    "Good": "✓", "Book": "📖", "Inaccuracy": "?!", "Mistake": "?",
    "Miss": "X", "Blunder": "??",
}

CP_CEILING = 1000
WIN_CHANCES_MULTIPLIER = -0.00368208
MATE_CP = 10000

# Severity bands in percentage points of winning chance lost by the mover.
# They express practical significance, not raw centipawn changes alone.
# A Blunder gives up more than a third of the winning chances (the position
# has effectively flipped); a Mistake costs about 1 in 12 winning-chance
# points; an Inaccuracy is a smaller but real concession.
BLUNDER_WIN_LOSS = 36.0
MISTAKE_WIN_LOSS = 8.5
INACCURACY_WIN_LOSS = 7.0
GOOD_WIN_LOSS = 3.0
# A miss is a missed winning chance: there was a clear, unique best
# continuation and the played move let it go.  The missed move may have been
# worth a lot (even if the played move also loses the game, it is still a
# missed win, not just a blunder).  Only a position that is already
# checkmated/forced-mated (no practical chance left) falls through.
MISS_MIN_AFTER_WIN = 3.0
MISS_MIN_BEFORE_WIN = 60.0
MISS_MIN_GAP_WIN = 5.0

# In already-lost positions winning chances compress near zero.  A large
# additional evaluation loss is still a real deterioration there.
LOST_POSITION_WIN = 15.0
LOST_POSITION_MISTAKE_CP = 350
LOST_POSITION_INACCURACY_CP = 200
LOST_POSITION_GOOD_CP = 120
WINNING_POSITION_WIN = 85.0
WINNING_POSITION_GOOD_CP = 100
# A move close enough to the engine's top choice in an already winning
# position (within these bounds) is indistinguishable from Best.
BEST_NEAR_MATCH_CP = 15
BEST_NEAR_MATCH_WIN = 0.5

PIECE_VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}


@dataclass
class LineEval:
    multipv: int = 1
    uci: Optional[str] = None
    cp: Optional[int] = None
    mate: Optional[int] = None
    pv: List[str] = field(default_factory=list)
    depth: int = 0
    nodes: int = 0
    wdl: Optional[tuple[int, int, int]] = None


@dataclass
class PositionEvidence:
    """Objective Stockfish evidence for one position, from side-to-move view."""
    fen: str
    depth: int = 0
    nodes: int = 0
    time_ms: int = 0
    best_move: Optional[str] = None
    best_move_san: Optional[str] = None
    cp: Optional[int] = None
    mate: Optional[int] = None
    expected_points: Optional[float] = None
    lines: List[LineEval] = field(default_factory=list)
    terminal: Optional[str] = None  # 'checkmate', 'stalemate' or 'draw'

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fen": self.fen,
            "depth": self.depth,
            "nodes": self.nodes,
            "time_ms": self.time_ms,
            "best_move": self.best_move,
            "best_move_san": self.best_move_san,
            "cp": self.cp,
            "mate": self.mate,
            "expected_points": self.expected_points,
            "terminal": self.terminal,
            "lines": [
                {
                    "multipv": line.multipv,
                    "uci": line.uci,
                    "cp": line.cp,
                    "mate": line.mate,
                    "pv": line.pv[:6],
                    "depth": line.depth,
                    "nodes": line.nodes,
                }
                for line in self.lines
            ],
        }


@dataclass
class MoveClassification:
    ply: int
    label: Optional[str]
    confidence: str
    status: str
    explanation: str
    analysis_depth: int
    evidence: Dict[str, Any] = field(default_factory=dict)
    needs_verification: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ply": self.ply,
            "label": self.label,
            "symbol": SYMBOLS.get(self.label or "", ""),
            "confidence": self.confidence,
            "status": self.status,
            "explanation": self.explanation,
            "analysis_depth": self.analysis_depth,
            "evidence": self.evidence,
        }


def clamp_cp(cp: int) -> int:
    return max(-CP_CEILING, min(CP_CEILING, int(cp)))


def win_percent(cp: Optional[int], mate: Optional[int]) -> Optional[float]:
    """Lichess-style winning chances in [0, 100] from one side's view."""
    if mate is not None:
        if mate > 0:
            return 100.0
        if mate < 0:
            return 0.0
        return 0.0
    if cp is None:
        return None
    bounded = clamp_cp(cp)
    chances = 2.0 / (1.0 + math.exp(WIN_CHANCES_MULTIPLIER * bounded)) - 1.0
    return 50.0 + 50.0 * max(-1.0, min(1.0, chances))


def eval_cp_for_loss(cp: Optional[int], mate: Optional[int]) -> int:
    if mate is not None:
        if mate > 0:
            return MATE_CP
        if mate < 0:
            return -MATE_CP
        return -MATE_CP
    return int(cp or 0)


def _mover_values(before: PositionEvidence, after: Optional[PositionEvidence],
                  side: str, terminal_after: Optional[str]) -> Dict[str, Any]:
    """Convert both position evaluations to the mover's point of view."""
    if before.terminal is not None or (before.cp is None and before.mate is None and before.terminal is None):
        return {
            "before_cp": None, "before_mate": None, "before_win": None,
            "after_cp": None, "after_mate": None, "after_win": None,
            "loss_cp": None, "loss_win": None,
        }
    before_cp, before_mate = before.cp, before.mate
    before_win = win_percent(before_cp, before_mate)

    if terminal_after == "checkmate":
        # The mover delivered checkmate.  Stockfish has no normal score for
        # the terminal position, so treat it as a forced win for the mover.
        after_cp, after_mate, after_win = None, 1, 100.0
    elif terminal_after in ("stalemate", "draw"):
        after_cp, after_mate, after_win = 0, None, 50.0
    elif after is None or (after.cp is None and after.mate is None):
        after_cp = after_mate = after_win = None
    else:
        # The engine score after the move is from the opponent's point of view.
        after_cp = None if after.cp is None else -after.cp
        after_mate = None if after.mate is None else -after.mate
        after_win = win_percent(after_cp, after_mate)

    if before_win is None or after_win is None:
        loss_cp = loss_win = None
    else:
        before_for_loss = eval_cp_for_loss(before_cp, before_mate)
        after_for_loss = MATE_CP if terminal_after == "checkmate" else eval_cp_for_loss(after_cp, after_mate)
        loss_cp = max(0, before_for_loss - after_for_loss)
        loss_win = max(0.0, before_win - after_win)
    return {
        "before_cp": before_cp, "before_mate": before_mate, "before_win": before_win,
        "after_cp": after_cp, "after_mate": after_mate, "after_win": after_win,
        "loss_cp": loss_cp, "loss_win": loss_win,
    }


def _line_uci(line: LineEval) -> Optional[str]:
    return line.uci or (line.pv[0] if line.pv else None)


def _played_line(before: PositionEvidence, played_uci: str) -> Optional[LineEval]:
    for line in before.lines:
        if _line_uci(line) == played_uci:
            return line
    return None


def _candidate_gap(before: PositionEvidence, played_uci: str) -> Dict[str, Any]:
    """Compare the played/top move with the next distinct engine candidate."""
    lines = [line for line in before.lines if _line_uci(line)]
    lines.sort(key=lambda line: line.multipv)
    if not lines:
        return {"only_line": False, "gap_win": None, "gap_cp": None, "second_uci": None}
    first = lines[0]
    first_win = win_percent(first.cp, first.mate)
    second = None
    for line in lines[1:]:
        if _line_uci(line) != _line_uci(first):
            second = line
            break
    if second is None:
        # Missing candidate lines are not proof of a unique move.  A forced
        # move, or a position where the engine returned only one line, must not
        # become Great or Brilliant from an invented 100-point gap.
        return {"only_line": True, "gap_win": None, "gap_cp": None, "second_uci": None}
    second_win = win_percent(second.cp, second.mate)
    gap_win = None if first_win is None or second_win is None else max(0.0, first_win - second_win)
    if first.mate is not None or second.mate is not None:
        gap_cp = None
    else:
        gap_cp = None if first.cp is None or second.cp is None else max(0, first.cp - second.cp)
    return {
        "only_line": False,
        "gap_win": gap_win,
        "gap_cp": gap_cp,
        "second_uci": _line_uci(second),
        "second_win": second_win,
        "top_win": first_win,
    }


def sacrifice_info(board_before: chess.Board, move: chess.Move) -> Dict[str, Any]:
    """Estimate whether the move offers material for compensation/initiative."""
    moved_piece = board_before.piece_at(move.from_square)
    if moved_piece is None:
        return {"is_sacrifice": False, "amount": 0}
    moved_value = PIECE_VALUES.get(moved_piece.piece_type, 0)
    captured_value = 0
    if board_before.is_en_passant(move):
        captured_value = 1
    elif board_before.is_capture(move):
        captured = board_before.piece_at(move.to_square)
        captured_value = PIECE_VALUES.get(captured.piece_type, 0) if captured else 0

    after = board_before.copy()
    after.push(move)
    opponent = after.turn  # after.push flips turn; this is the defender
    attackers = after.attackers(opponent, move.to_square)
    defenders = after.attackers(not opponent, move.to_square)
    if not attackers:
        return {
            "is_sacrifice": False,
            "amount": 0,
            "moved_value": moved_value,
            "captured_value": captured_value,
        }

    cheapest_attacker = min(
        (PIECE_VALUES.get(after.piece_at(sq).piece_type, 0) for sq in attackers if after.piece_at(sq)),
        default=0,
    )
    # If the moved piece can be won by a cheaper piece (or is undefended),
    # the material given up is the piece value minus what it captured.
    can_be_won = cheapest_attacker < moved_value or not defenders
    if not can_be_won:
        return {
            "is_sacrifice": False,
            "amount": 0,
            "moved_value": moved_value,
            "captured_value": captured_value,
        }
    amount = max(0, moved_value - captured_value)
    # A queen-for-bishop trade or a piece left hanging is a sacrifice when at
    # least two points of material are offered beyond the immediate capture.
    is_sacrifice = amount >= 2 and moved_value >= 3
    return {
        "is_sacrifice": is_sacrifice,
        "amount": amount,
        "moved_value": moved_value,
        "captured_value": captured_value,
        "moved_piece": moved_piece.symbol(),
        "attacker_value": cheapest_attacker,
        "defended": bool(defenders),
    }


def _boundary_close(loss_win: float, loss_cp: int | None, win_before: float | None) -> bool:
    """Only verify moves sitting on a severity boundary (not every quiet move)."""
    if win_before is not None and win_before < LOST_POSITION_WIN:
        if loss_cp is not None:
            return any(abs(loss_cp - threshold) <= 10 for threshold in (
                LOST_POSITION_INACCURACY_CP, LOST_POSITION_MISTAKE_CP,
            ))
    return any(abs(loss_win - threshold) <= 0.25 for threshold in (
        INACCURACY_WIN_LOSS, MISTAKE_WIN_LOSS, BLUNDER_WIN_LOSS,
    ))


def _book_explanation(book_info: Optional[Dict[str, Any]]) -> str:
    """Human-readable evidence string for a Book label."""
    if book_info and book_info.get("source") == "lichess-masters":
        count = book_info.get("count")
        share = book_info.get("share")
        if count is not None and share is not None:
            percent = round(float(share) * 100.0, 1)
            return (
                f"Book: {count} master games ({percent}% of games at this position) "
                f"continued with this move."
            )
    return "Book: this exact continuation appears in the AyChess opening database."


def classify_move(
    *,
    board_before: chess.Board,
    move: chess.Move,
    played_uci: str,
    ply: int,
    side: str,
    move_number: int,
    before: Optional[PositionEvidence],
    after: Optional[PositionEvidence],
    is_book: bool = False,
    book_info: Optional[Dict[str, Any]] = None,
    terminal_after: Optional[str] = None,
    previous_move_loss_win: Optional[float] = None,
    previous_move_uci: Optional[str] = None,
    previous_move_was_capture: Optional[bool] = None,
    analysis_depth: int = 20,
    verified: bool = False,
) -> MoveClassification:
    """Return exactly one deterministic classification for one played ply."""
    if before is None or (before.cp is None and before.mate is None and before.terminal is None):
        return MoveClassification(
            ply=ply, label=None, confidence="low", status="failed",
            explanation="Stockfish evidence is missing for the position before this move.",
            analysis_depth=analysis_depth,
            evidence={"side": side, "moveNumber": move_number, "uci": played_uci},
        )
    values = _mover_values(before, after, side, terminal_after)
    if values["loss_win"] is None:
        return MoveClassification(
            ply=ply, label=None, confidence="low", status="failed",
            explanation="Stockfish evidence is missing for the position after this move.",
            analysis_depth=analysis_depth,
            evidence={"side": side, "moveNumber": move_number, "uci": played_uci},
        )

    loss_win = float(values["loss_win"])
    loss_cp = int(values["loss_cp"] or 0)
    win_before = float(values["before_win"])
    win_after = float(values["after_win"])
    best_uci = before.best_move or (before.lines[0].uci if before.lines else None)
    is_best = bool(best_uci and played_uci == best_uci)
    if not is_best:
        line = _played_line(before, played_uci)
        if line is not None and line.multipv == 1:
            is_best = True
    if not is_best and best_uci:
        # Different move strings can transpose into the same position, so
        # compare the resulting board state rather than the notation.  Clocks
        # are excluded because they depend on the path, not the position.
        try:
            played_board = board_before.copy()
            played_board.push(move)
            best_board = board_before.copy()
            best_board.push_uci(best_uci)
            played_key = " ".join(played_board.fen().split(" ")[:4])
            best_key = " ".join(best_board.fen().split(" ")[:4])
            is_best = played_key == best_key
        except Exception:
            pass
    gap = _candidate_gap(before, played_uci)
    gap_win = gap.get("gap_win")
    played_line = _played_line(before, played_uci)
    is_capture = board_before.is_capture(move) or board_before.is_en_passant(move)
    sacrifice = sacrifice_info(board_before, move)
    moved_value = int(sacrifice.get("moved_value", 0))
    captured_value = int(sacrifice.get("captured_value", 0))
    try:
        gives_check = board_before.gives_check(move)
    except Exception:
        gives_check = None

    # Is this move an immediate recapture on the square where the opponent
    # just captured?  Routine piece recaptures (taking back with a knight,
    # bishop, rook or queen to restore the material balance) are expected
    # tactical replies, not "Great" finds.  A pawn recapture can still be
    # Great because it can punish a bad exchange (e.g. pawn takes the bishop
    # that just took a knight).
    is_recapture = False
    if previous_move_uci and previous_move_was_capture is not False:
        try:
            prev_move = chess.Move.from_uci(str(previous_move_uci))
            is_recapture = bool(prev_move.to_square == move.to_square)
        except Exception:
            is_recapture = False

    # Check if this is a forced move (only one legal move, or only one checking move)
    forced_move = False
    try:
        legal_moves = list(board_before.legal_moves)
        if len(legal_moves) == 1:
            forced_move = True
        elif gives_check:
            checking_moves = [m for m in legal_moves if board_before.gives_check(m)]
            if len(checking_moves) == 1:
                forced_move = True
    except Exception:
        pass

    needs_verification = False
    candidate_label: Optional[str] = None
    decision: Dict[str, Any] = {}
    label: str
    explanation: str

    # 1. Opening book: the played move must be a known master-game
    # continuation (Lichess masters explorer) or, offline, an exact
    # continuation in the bundled named-opening dataset.  A recognised
    # opening name alone is never enough.
    if terminal_after == "checkmate":
        # The side that just moved delivered checkmate.  This is always a
        # game-winning move and must never become a Blunder or Mistake, and
        # its label is Best even when the move also appears in master games.
        label = "Best"
        explanation = "Best: the move delivers checkmate and ends the game."
        decision = {"code": "best-checkmate"}
    elif is_book:
        label = "Book"
        explanation = _book_explanation(book_info)
        decision = {"code": "book"}
        if isinstance(book_info, dict):
            for key in ("source", "count", "share"):
                if book_info.get(key) is not None:
                    decision[key] = book_info.get(key)
    else:
        # 2. Brilliant: a sound, best-move material sacrifice with compensation.
        # The position must not already be completely decided: giving material
        # when you are already winning by a huge margin is conversion, not a
        # Brilliant find.
        winning_before = 15.0 <= win_before < 90.0
        sound_after = win_after >= 50.0 and win_after >= win_before - 4.0
        # Uniqueness: the sacrifice must be clearly better than the next
        # distinct engine line.  A tiny gap means an equally good alternative
        # exists, so the move is not the *only* solution.
        unique_enough = gap_win is not None and gap_win >= 2.0
        brilliant_candidate = bool(
            is_best and sacrifice.get("is_sacrifice") and winning_before
            and sound_after and unique_enough
        )
        if brilliant_candidate:
            candidate_label = "Brilliant"
            needs_verification = True
            if verified:
                label = "Brilliant"
                explanation = (
                    f"Brilliant: sound sacrifice ({sacrifice.get('amount', 0)} points offered), "
                    f"the engine's top move, and the position stays playable "
                    f"({round(win_after, 1)}% winning chances)."
                )
                decision = {
                    "code": "brilliant-sacrifice",
                    "sacrificeAmount": sacrifice.get("amount", 0),
                    "gapWin": gap_win,
                }
            else:
                # Never publish an unverified Brilliant.  Great is the safe
                # provisional label until the deeper check is complete.
                label = "Great"
                explanation = "Strong sacrifice candidate; deeper verification is running before finalising the label."
                decision = {
                    "code": "great-sacrifice",
                    "sacrificeAmount": sacrifice.get("amount", 0),
                    "gapWin": gap_win,
                }
        else:
            # 3. Great: an exceptional critical move.  It must be the engine's
            # top move and either save a difficult position, be the only move
            # that keeps the result, or be the unique decisive continuation.
            great = False
            great_reason = ""
            great_code = "great-unique"
            if is_best and terminal_after != "checkmate":
                # "Great" means the move was uniquely necessary.  The measure
                # of necessity is the gap to the next-best line, not whether
                # the move improved the evaluation: holding a difficult
                # position while every alternative collapses is equally great.
                unique = gap_win or 0.0
                # Routine recaptures and pawn grabs in an already decided
                # position are expected continuations, not Great finds.
                routine_recapture = bool(is_recapture and moved_value >= 3)
                routine_winning_pawn_grab = bool(
                    is_capture and win_before >= 90.0 and captured_value <= 1
                    and not gives_check
                )
                routine = routine_recapture or routine_winning_pawn_grab
                # Great = the move is clearly the only good continuation.
                # The measure is the gap to the next engine line, not a small
                # evaluation change.  A move in an already decided position
                # (winning chances >= 85%) is Best or Good, never Great: the
                # winning-chance scale saturates near 100%, so routine
                # captures and checks there would show a falsely large gap.
                # Quiet moves in a winning position are Best, not Great,
                # unless the gap is big and the move forces something
                # (capture, check, sacrifice).
                forcing = bool(is_capture or gives_check or sacrifice.get("is_sacrifice"))
                if (not routine and win_before < WINNING_POSITION_WIN
                        and unique >= 8.0 and (win_before < 55.0 or forcing)):
                    great = True
                    if win_before < 35.0:
                        great_reason = "the only move that keeps a difficult position alive"
                        great_code = "great-unique-defense"
                    else:
                        great_reason = "the only move that keeps the position on track"
                        great_code = (
                            "great-unique-sacrifice" if sacrifice.get("is_sacrifice")
                            else "great-unique-check" if gives_check
                            else "great-unique-capture" if is_capture
                            else "great-unique-forcing"
                        )
            if great:
                label = "Great"
                needs_verification = True
                candidate_label = "Great"
                explanation = f"Great: {great_reason}; the next-best engine line drops by {round(gap_win or 0, 1)} winning-chance points."
                decision = {
                    "code": great_code,
                    "gapWin": gap_win,
                    "forcing": forcing,
                    "winBefore": win_before,
                }
            else:
                # A missed opportunity is defined by the size of the chance
                # that was on the board, not by who created it.  The best
                # line's winning chance is win_before, so loss_win already
                # measures the opportunity the played move gave up.
                before_mate_win = values["before_mate"] is not None and values["before_mate"] > 0
                after_mate_win = values["after_mate"] is not None and values["after_mate"] > 0
                lost_forced_mate = bool((not is_best) and before_mate_win and not after_mate_win)

                # Miss = a clearly winning position had a unique best
                # continuation and the played move let the win slip.  This
                # stays a Miss even when the loss is large enough to also look
                # like a Blunder: the defining fact is the chance that was
                # missed.  A move that ends in a forced loss/mate with no
                # practical chance left falls through to the normal bands.
                major_before = win_before >= MISS_MIN_BEFORE_WIN or before_mate_win
                still_has_chance = win_after >= MISS_MIN_AFTER_WIN
                clear_miss = gap_win is not None and gap_win >= MISS_MIN_GAP_WIN

                missed_normal = bool(
                    (not is_best) and major_before and loss_win >= 8.0
                    and still_has_chance and not forced_move
                    and clear_miss
                )
                missed_mate = bool(lost_forced_mate and still_has_chance)
                missed = missed_normal or missed_mate
                if missed:
                    label = "Miss"
                    needs_verification = True
                    candidate_label = "Miss"
                    decision = {
                        "code": "missed-mate" if missed_mate else "missed-chance",
                        "gapWin": gap_win,
                    }
                    if missed_mate:
                        explanation = (
                            f"Miss: a forced mate was available, but the played move did not "
                            f"keep a forced mate. The position still has {round(win_after, 1)}% "
                            f"winning chances."
                        )
                    else:
                        explanation = (
                            f"Miss: a major opportunity existed ({round(win_before, 1)}% winning chances) "
                            f"and the played move gave up {round(loss_win, 1)} points of winning chance."
                        )
                elif is_best or (
                    win_before >= WINNING_POSITION_WIN and win_after >= WINNING_POSITION_WIN
                    and loss_win <= BEST_NEAR_MATCH_WIN and loss_cp <= BEST_NEAR_MATCH_CP
                ):
                    if is_best:
                        # 5. Best: the engine's first choice (including a mating move).
                        label = "Best"
                        explanation = "Best: the played move is Stockfish's top choice in this position."
                        decision = {"code": "best-top"}
                    else:
                        label = "Best"
                        explanation = (
                            "Best: the move matches the engine's top evaluation within "
                            f"{BEST_NEAR_MATCH_WIN} winning-chance points and "
                            f"{BEST_NEAR_MATCH_CP} centipawns."
                        )
                        decision = {"code": "best-eval-match"}
                else:
                    # 6-10. Severity bands, with a context correction in lost
                    # positions where winning chances are compressed near zero.
                    if win_before < LOST_POSITION_WIN:
                        before_mate_against = (values["before_mate"] or 0) < 0
                        after_mate_against = (values["after_mate"] or 0) < 0
                        new_forced_mate = after_mate_against and not before_mate_against
                        if new_forced_mate and loss_cp >= LOST_POSITION_INACCURACY_CP:
                            label = "Mistake"
                            explanation = "Mistake: the move turns a lost position into a forced mate against the mover."
                            decision = {"code": "lost-mate"}
                        elif loss_cp >= LOST_POSITION_MISTAKE_CP:
                            label = "Mistake"
                            explanation = f"Mistake: in an already lost position, the evaluation fell by a further {loss_cp} centipawns."
                            decision = {"code": "lost-mistake", "lossCp": loss_cp}
                        elif loss_cp >= LOST_POSITION_INACCURACY_CP:
                            label = "Inaccuracy"
                            explanation = f"Inaccuracy: the move worsens an already difficult position by {loss_cp} centipawns."
                            decision = {"code": "lost-inaccuracy", "lossCp": loss_cp}
                        elif loss_cp >= LOST_POSITION_GOOD_CP:
                            label = "Good"
                            explanation = f"Good: holds the position without giving up {loss_cp} centipawns in an already difficult game."
                            decision = {"code": "lost-good", "lossCp": loss_cp}
                        else:
                            label = "Excellent"
                            explanation = "Excellent: a strong practical continuation in a difficult position."
                            decision = {"code": "lost-excellent"}
                    elif win_before >= WINNING_POSITION_WIN and win_after >= WINNING_POSITION_WIN:
                        # Clearly winning before and after: winning chances are
                        # saturated near 100%, so a moderate evaluation drop is
                        # not an Inaccuracy.  A real engine concession is Good,
                        # otherwise the move is Excellent.
                        if loss_cp >= WINNING_POSITION_GOOD_CP:
                            label = "Good"
                            explanation = f"Good: keeps a winning position, but concedes {loss_cp} centipawns of evaluation."
                            decision = {"code": "good-win-concession", "lossCp": loss_cp}
                        else:
                            label = "Excellent"
                            explanation = "Excellent: a strong move close to the engine's top choice."
                            decision = {"code": "excellent"}
                    elif loss_win >= BLUNDER_WIN_LOSS:
                        label = "Blunder"
                        explanation = f"Blunder: the move loses {round(loss_win, 1)} percentage points of winning chances."
                        decision = {"code": "blunder"}
                    elif loss_win >= MISTAKE_WIN_LOSS:
                        label = "Mistake"
                        explanation = f"Mistake: the move loses {round(loss_win, 1)} percentage points of winning chances."
                        decision = {"code": "mistake"}
                    elif loss_win >= INACCURACY_WIN_LOSS:
                        label = "Inaccuracy"
                        explanation = f"Inaccuracy: the move loses {round(loss_win, 1)} percentage points of winning chances."
                        decision = {"code": "inaccuracy"}
                    elif loss_win >= GOOD_WIN_LOSS:
                        label = "Good"
                        explanation = "Good: a solid move that keeps the position playable."
                        decision = {"code": "good"}
                    else:
                        label = "Excellent"
                        explanation = "Excellent: a strong move close to the engine's top choice."
                        decision = {"code": "excellent"}

    if candidate_label is None and _boundary_close(loss_win, loss_cp, win_before):
        needs_verification = True
    if label in ("Brilliant", "Great", "Miss") and not verified:
        needs_verification = True

    if label in ("Brilliant", "Great", "Miss"):
        confidence = "high" if verified else "medium"
    elif needs_verification and not verified:
        confidence = "medium"
    elif _boundary_close(loss_win, loss_cp, win_before):
        confidence = "medium"
    elif analysis_depth < 12:
        confidence = "low"
    else:
        confidence = "high"
    status = "final" if (verified or not needs_verification) else "provisional"

    # Engine rank of the played move.  When it falls outside the MultiPV
    # window its exact rank is unknown, so report one past the last returned
    # line instead of None (which reads as "not measured").
    if played_line is not None:
        played_rank: Optional[int] = played_line.multipv
    elif is_best:
        played_rank = 1
    else:
        played_rank = (len(before.lines) + 1) if before.lines else None

    evidence: Dict[str, Any] = {
        "side": side,
        "moveNumber": move_number,
        "uci": played_uci,
        "bestMoveUci": best_uci,
        "playedBestMove": is_best,
        "playedEngineRank": played_rank,
        "playedGapWinPercent": round(loss_win, 2),
        "book": book_info,
        "analysisDepth": analysis_depth,
        "verified": verified,
        "evaluation": {
            "beforeCpForMover": values["before_cp"],
            "beforeMateForMover": values["before_mate"],
            "afterCpForMover": values["after_cp"],
            "afterMateForMover": values["after_mate"],
            "winPercentBefore": round(win_before, 2),
            "winPercentAfter": round(win_after, 2),
            "winPercentLoss": round(loss_win, 2),
            "centipawnLoss": loss_cp,
        },
        "candidateGapWinPercent": None if gap_win is None else round(gap_win, 2),
        "candidateGapCp": gap.get("gap_cp"),
        "onlyEngineLine": bool(gap.get("only_line")),
        "isCapture": bool(is_capture),
        "givesCheck": gives_check,
        "sacrifice": sacrifice,
        "openingBook": bool(is_book),
        "terminalAfter": terminal_after,
        "previousMoveLossWinPercent": None if previous_move_loss_win is None else round(previous_move_loss_win, 2),
        "candidateLabel": candidate_label,
        "labelDecision": dict(decision, winBefore=round(win_before, 2), winAfter=round(win_after, 2),
                              winLoss=round(loss_win, 2)) if decision else None,
    }
    return MoveClassification(
        ply=ply,
        label=label,
        confidence=confidence,
        status=status,
        explanation=explanation,
        analysis_depth=analysis_depth,
        evidence=evidence,
        needs_verification=needs_verification,
    )


def count_classifications(records: List[Dict[str, Any]], expected_white: int,
                          expected_black: int, start_color: str = "white") -> Dict[str, Any]:
    """Count one classification per ply and verify the move-count invariant."""
    by_ply: Dict[int, Dict[str, Any]] = {}
    duplicates: List[int] = []
    for record in records:
        ply = int(record.get("ply", 0))
        if ply <= 0:
            continue
        if ply in by_ply:
            duplicates.append(ply)
        else:
            by_ply[ply] = record

    white = {label: 0 for label in LABELS}
    black = {label: 0 for label in LABELS}
    unclassified = 0
    wrong_side = 0
    provisional: List[int] = []
    first_side = "black" if start_color == "black" else "white"
    for ply, record in sorted(by_ply.items()):
        label = record.get("label")
        if ply % 2 == 1:
            expected_side = first_side
        else:
            expected_side = "white" if first_side == "black" else "black"
        record_side = record.get("side")
        evidence_side = (record.get("evidence") or {}).get("side")
        if record_side and record_side != expected_side:
            wrong_side += 1
        if evidence_side and evidence_side != expected_side:
            wrong_side += 1
        if label not in LABELS:
            unclassified += 1
            continue
        if record.get("status") == "provisional":
            provisional.append(ply)
        target = white if expected_side == "white" else black
        target[label] += 1

    white_total = sum(white.values())
    black_total = sum(black.values())
    unique_total = white_total + black_total
    total_actual = expected_white + expected_black
    valid = (
        not duplicates
        and unclassified == 0
        and wrong_side == 0
        and white_total == expected_white
        and black_total == expected_black
        and unique_total == total_actual
        and len(by_ply) == total_actual
    )
    return {
        "white": white,
        "black": black,
        "total": {label: white[label] + black[label] for label in LABELS},
        "whiteClassified": white_total,
        "blackClassified": black_total,
        "totalClassified": unique_total,
        "whitePlies": expected_white,
        "blackPlies": expected_black,
        "totalPlies": total_actual,
        "uniquePlyRecords": len(by_ply),
        "unclassified": unclassified,
        "duplicates": duplicates,
        "wrongSide": wrong_side,
        "provisional": provisional,
        "valid": valid,
    }
