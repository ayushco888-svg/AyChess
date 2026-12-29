"""Backend Game Review pipeline: PGN -> Stockfish evidence -> classifications.

Every played mainline move becomes exactly one ply record.  Analysis results
are cached by (FEN, depth, MultiPV); a retry or reanalysis replaces the review
result and can never append a second classification for the same ply.
"""
from __future__ import annotations

import copy
import io
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple

import chess
import chess.pgn

from app.services.accuracy import division_from_boards, game_accuracy, phase_accuracies
from app.services.classification import (
    MoveClassification,
    PositionEvidence,
    _mover_values,
    classify_move,
    count_classifications,
    win_percent,
)
from app.services.fact_sheet import build_fact_sheet
from app.services.chess_brain import explain
from app.services.book import BookClassifier
from app.services.stockfish_engine import AnalysisCancelled, AnalysisResult, StockfishEngine

MULTIPV = 3
MAX_CACHE_ENTRIES = 1024
MAX_VERIFY_CANDIDATES = 32


class ReviewCancelled(Exception):
    """Raised when the caller cancels a game review."""
_analysis_cache: Dict[Tuple[str, int, int], PositionEvidence] = {}
_cache_lock = threading.Lock()


def _clear_cache() -> None:
    with _cache_lock:
        _analysis_cache.clear()


def _to_evidence(fen: str, result: AnalysisResult, depth: int) -> PositionEvidence:
    lines = []
    for line in sorted(result.all_lines, key=lambda item: item.multipv):
        lines.append({
            "multipv": line.multipv,
            "uci": line.pv[0] if line.pv else None,
            "cp": line.score_cp,
            "mate": line.score_mate,
            "pv": list(line.pv or []),
            "depth": line.depth or 0,
            "nodes": line.nodes or 0,
            "wdl": line.wdl,
        })
    # Convert line dicts to LineEval objects.
    from app.services.classification import LineEval
    return PositionEvidence(
        fen=fen,
        depth=result.depth or depth,
        nodes=result.nodes or 0,
        time_ms=result.time_ms or 0,
        best_move=result.best_move,
        best_move_san=result.best_move_san,
        cp=result.evaluation_cp,
        mate=result.evaluation_mate,
        expected_points=result.expected_points,
        lines=[LineEval(**line) for line in lines],
    )


def _terminal_evidence(board: chess.Board) -> Optional[PositionEvidence]:
    # Use automatic game-ending rules only.  A position where a player could
    # claim a draw but the game continued is not the end of the game.
    outcome = board.outcome(claim_draw=False)
    if outcome is None:
        return None
    terminal = "checkmate" if outcome.termination == chess.Termination.CHECKMATE else "draw"
    if board.is_stalemate():
        terminal = "stalemate"
    # Side to move has already been checkmated (mate score 0 is never used by
    # the classifier for terminal positions; the terminal flag carries it).
    return PositionEvidence(
        fen=board.fen(), depth=0, nodes=0, time_ms=0,
        best_move=None, best_move_san=None, cp=None, mate=None,
        expected_points=0.5 if terminal != "checkmate" else (0.0 if board.turn == chess.WHITE else 1.0),
        lines=[], terminal=terminal,
    )


def _analyse_position(engine: StockfishEngine, board: chess.Board, depth: int,
                      multipv: int = MULTIPV,
                      cancel_event: Optional[threading.Event] = None) -> PositionEvidence:
    if cancel_event is not None and cancel_event.is_set():
        raise ReviewCancelled("Game review cancelled")
    terminal = _terminal_evidence(board)
    if terminal is not None:
        return terminal
    fen = board.fen()
    key = (fen, depth, multipv)
    with _cache_lock:
        cached = _analysis_cache.get(key)
    if cached is not None:
        return copy.deepcopy(cached)

    last_error: Optional[Exception] = None
    for attempt in range(2):
        try:
            if cancel_event is not None and cancel_event.is_set():
                raise ReviewCancelled("Game review cancelled")
            if attempt > 0 or not engine.is_alive():
                engine.start()
            try:
                result = engine.analyse_position(
                    fen, depth=depth, multipv=multipv, cancel_event=cancel_event,
                )
            except TypeError:
                # Test doubles may not accept the newer cancel_event argument.
                result = engine.analyse_position(fen, depth=depth, multipv=multipv)
            # Reject an empty result instead of caching it forever.  A usable
            # non-terminal position needs a legal best move and at least one
            # scored engine line.
            has_score = any(
                line.score_cp is not None or line.score_mate is not None
                for line in (result.all_lines or [])
            )
            if not result.best_move or not has_score:
                raise RuntimeError("Stockfish returned incomplete evidence")
            evidence = _to_evidence(fen, result, depth)
            with _cache_lock:
                if len(_analysis_cache) >= MAX_CACHE_ENTRIES:
                    _analysis_cache.clear()
                _analysis_cache[key] = copy.deepcopy(evidence)
            return evidence
        except (AnalysisCancelled, ReviewCancelled):
            raise
        except Exception as exc:  # engine crash / timeout: one restart retry
            last_error = exc
            try:
                engine.stop()
            except Exception:
                pass
    raise RuntimeError(f"Stockfish could not analyse position: {last_error}")


def _null_board(board: chess.Board) -> Optional[chess.Board]:
    """Same position with the other side to move, used to find threats."""
    if board.is_check() or board.outcome(claim_draw=False) is not None:
        return None
    null = board.copy(stack=False)
    null.turn = not null.turn
    null.ep_square = None
    return null


PIECE_VALUE = {
    chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 330,
    chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 0,
}
THREAT_MIN_GAIN = 100  # centipawns; a won pawn is the smallest real threat


def _see(board: chess.Board, move: chess.Move, depth: int = 0) -> int:
    """Material gain (centipawns) of a capture for the side to move."""
    if depth > 6:
        return 0
    piece = board.piece_at(move.from_square)
    if piece is None:
        return 0
    if board.is_en_passant(move):
        gain = PIECE_VALUE[chess.PAWN]
    else:
        target = board.piece_at(move.to_square)
        gain = PIECE_VALUE[target.piece_type] if target is not None else 0
    board.push(move)
    try:
        best_reply = 0
        for recapture in board.legal_moves:
            if recapture.to_square != move.to_square or not (board.is_capture(recapture) or board.is_en_passant(recapture)):
                continue
            value = _see(board, recapture, depth + 1)
            if value > best_reply:
                best_reply = value
    finally:
        board.pop()
    return gain - best_reply


def _immediate_gain(board: chess.Board, mover: bool) -> int:
    """Best material the side to move can win in one move, or 800 for a
    pawn that is ready to promote.  `mover` must be the side to move."""
    best = 0
    for move in board.legal_moves:
        if board.is_capture(move) or board.is_en_passant(move):
            value = _see(board.copy(stack=False), move)
            if value > best:
                best = value
        piece = board.piece_at(move.from_square)
        if (piece is not None and piece.color == mover
                and piece.piece_type == chess.PAWN
                and chess.square_rank(move.to_square) in (0, 7)):
            if 800 > best:
                best = 800
    return best


def _concrete_threat(board: chess.Board, move: chess.Move) -> bool:
    """True if `move` (side to move in `board`) is a real threat: it mates,
    wins material now, or sets up a mate or a winning capture next move
    (hanging piece, fork, pin, skewer, discovered attack, promotion)."""
    mover = board.turn
    if (board.is_capture(move) or board.is_en_passant(move)) and _see(board.copy(stack=False), move) >= THREAT_MIN_GAIN:
        return True
    after = board.copy(stack=False)
    try:
        after.push(move)
    except Exception:
        return False
    if after.is_checkmate():
        return True
    if after.is_stalemate():
        return False
    if after.is_check():
        # The defender must answer the check.  It is a real threat only if
        # every legal answer still lets `mover` win material on the next move.
        answers = list(after.legal_moves)
        if not answers:
            return False
        for answer in answers:
            reply = after.copy(stack=False)
            reply.push(answer)
            if _immediate_gain(reply, mover) < THREAT_MIN_GAIN:
                return False
        return True
    free = _null_board(after)
    if free is None:
        return False
    return _immediate_gain(free, mover) >= THREAT_MIN_GAIN


def find_threat(
    engine: StockfishEngine,
    board: chess.Board,
    depth: int,
    cancel_event: Optional[threading.Event] = None,
) -> Optional[Dict[str, Any]]:
    """Opponent's best free move against `board`'s side to move, but only when
    it is a concrete threat.  Shared by Game review and OwnBoard arrows."""
    null = _null_board(board)
    if null is None:
        return None
    try:
        null_ev = _analyse_position(
            engine, null, depth, multipv=1, cancel_event=cancel_event,
        )
    except (ReviewCancelled, AnalysisCancelled):
        raise ReviewCancelled("Game review cancelled")
    except Exception:
        return None
    dangerous = False
    if null_ev.best_move:
        # The opponent's best free move is a real threat only if it is a
        # concrete tactic: mate, a hanging piece, fork, pin, skewer, discovered
        # attack or a promotion threat.  The engine score is not used here,
        # because it also rises for quiet moves and falls when the defender is
        # already lost.
        if null_ev.mate is not None and null_ev.mate > 0:
            dangerous = True
        else:
            try:
                candidate = chess.Move.from_uci(null_ev.best_move)
            except Exception:
                candidate = None
            dangerous = (
                candidate is not None
                and candidate in null.legal_moves
                and _concrete_threat(null, candidate)
            )
    if not (dangerous and null_ev.best_move):
        return None
    san = None
    try:
        san = null.san(chess.Move.from_uci(null_ev.best_move))
    except Exception:
        san = None
    return {
        "uci": null_ev.best_move, "san": san,
        "cp": null_ev.cp, "mate": null_ev.mate,
    }


def ownboard_arrows(
    engine: StockfishEngine,
    fen: str,
    result: AnalysisResult,
    depth: int,
) -> Dict[str, Any]:
    """Best-move lines and threat arrow for one OwnBoard position."""
    board = chess.Board(fen)
    best_lines: List[Dict[str, Any]] = []
    for line in sorted(result.all_lines or [], key=lambda item: item.multipv)[:3]:
        uci = line.pv[0] if line.pv else None
        if uci and len(uci) >= 4:
            best_lines.append({
                "uci": uci, "cp": line.score_cp, "mate": line.score_mate,
            })
    threat = None
    if board.outcome(claim_draw=False) is None:
        try:
            threat = find_threat(engine, board, depth)
        except (ReviewCancelled, AnalysisCancelled):
            threat = None
        except Exception:
            threat = None
    return {"bestLines": best_lines, "threat": threat}


def _compute_arrows(
    engine: StockfishEngine,
    boards: List[chess.Board],
    analyses: List[Optional[PositionEvidence]],
    terminals: List[Optional[str]],
    depth: int,
    cancel_event: Optional[threading.Event] = None,
) -> List[Dict[str, Any]]:
    """Per position: top 3 best moves and one dangerous threat arrow."""
    result: List[Dict[str, Any]] = []
    for index, position_board in enumerate(boards):
        evidence = analyses[index]
        best_lines: List[Dict[str, Any]] = []
        if evidence is not None and terminals[index] is None:
            for line in sorted(evidence.lines, key=lambda item: item.multipv)[:3]:
                if line.uci and len(line.uci) >= 4:
                    best_lines.append({
                        "uci": line.uci, "cp": line.cp, "mate": line.mate,
                    })
        threat: Optional[Dict[str, Any]] = None
        # No threat arrow at the starting position: the opponent has not moved yet.
        if index > 0 and evidence is not None and terminals[index] is None:
            threat = find_threat(engine, position_board, depth, cancel_event)
        result.append({"bestLines": best_lines, "threat": threat})
    return result


def _raw_loss(before: Optional[PositionEvidence], after: Optional[PositionEvidence],
              side: str, terminal_after: Optional[str]) -> Optional[float]:
    if before is None:
        return None
    values = _mover_values(before, after, side, terminal_after)
    return values.get("loss_win")


def _evaluation_label(evidence: Optional[PositionEvidence], side_to_move: str) -> str:
    if evidence is None:
        return "Unavailable"
    if evidence.terminal == "checkmate":
        return "Checkmate"
    if evidence.terminal in ("stalemate", "draw"):
        return "Draw"
    if evidence.mate is not None:
        return f"Mate {evidence.mate}"
    return f"{(evidence.cp or 0) / 100:.2f}"


def _white_eval_fields(evidence: Optional[PositionEvidence], side_to_move: str,
                       terminal_after: Optional[str]) -> Dict[str, Any]:
    if evidence is None:
        return {
            "evaluation": "Unavailable", "whiteEvaluation": "Unavailable",
            "whiteEval": None, "whiteMate": None, "whiteExpectedScore": 0.5,
        }
    if terminal_after == "checkmate":
        # side_to_move is the side to move AFTER the game ended.
        white_won = side_to_move == "black"
        return {
            "evaluation": "Checkmate",
            "whiteEvaluation": "+M0" if white_won else "-M0",
            "whiteEval": 1000 if white_won else -1000,
            "whiteMate": 1 if white_won else -1,
            "whiteExpectedScore": 1.0 if white_won else 0.0,
        }
    if terminal_after in ("stalemate", "draw"):
        return {
            "evaluation": "Draw", "whiteEvaluation": "0.00",
            "whiteEval": 0, "whiteMate": None, "whiteExpectedScore": 0.5,
        }
    white_to_move = side_to_move == "white"
    cp_white = evidence.cp if white_to_move else (None if evidence.cp is None else -evidence.cp)
    mate_white = evidence.mate if white_to_move else (None if evidence.mate is None else -evidence.mate)
    win_white = win_percent(cp_white, mate_white)
    if mate_white is not None:
        white_eval_text = f"{'+' if mate_white > 0 else '-'}M{abs(mate_white)}"
    else:
        white_eval_text = f"{(cp_white or 0) / 100:+.2f}"
    return {
        "evaluation": _evaluation_label(evidence, side_to_move),
        "whiteEvaluation": white_eval_text,
        "whiteEval": cp_white,
        "whiteMate": mate_white,
        "whiteExpectedScore": (win_white / 100.0) if win_white is not None else 0.5,
    }


def review_pgn_game(
    pgn: str,
    depth: int,
    engine: StockfishEngine,
    progress: Optional[Callable[[Dict[str, Any]], None]] = None,
    cancel_event: Optional[threading.Event] = None,
) -> Dict[str, Any]:
    """Analyse and classify a complete PGN mainline.  Returns the final payload."""
    if not isinstance(pgn, str) or not pgn.strip():
        raise ValueError("Paste a PGN game first.")
    try:
        game = chess.pgn.read_game(io.StringIO(pgn))
    except Exception as exc:
        raise ValueError(f"Could not read this PGN: {exc}") from exc
    if game is None:
        raise ValueError("Could not find a game in this PGN.")
    if game.errors:
        details = "; ".join(str(err) for err in game.errors[:3])
        raise ValueError(f"This PGN contains an illegal or unreadable move. {details}".strip())
    depth = max(1, min(99, int(depth)))
    headers = {str(k): str(v) for k, v in game.headers.items()}
    start_board = game.board()
    start_fen = start_board.fen()

    book_classifier = BookClassifier()

    moves: List[Dict[str, Any]] = []
    boards: List[chess.Board] = [start_board.copy()]
    board = start_board.copy()
    for node in game.mainline():
        move = node.move
        if move is None or move not in board.legal_moves:
            details = "; ".join(str(err) for err in game.errors[:3]) if game.errors else ""
            raise ValueError(
                f"This PGN contains an illegal or unreadable move at ply {len(moves) + 1}."
                + (f" {details}" if details else "")
            )
        before = board.copy()
        san = before.san(move)
        book_info = book_classifier.classify(before, move, len(moves) + 1)
        moves.append({
            "board_before": before,
            "move": move,
            "san": san,
            "uci": move.uci(),
            "move_number": before.fullmove_number,
            "side": "white" if before.turn == chess.WHITE else "black",
            "is_book": bool(book_info.get("is_book")),
            "book": book_info,
        })
        board.push(move)
        boards.append(board.copy())

    if not moves:
        details = "; ".join(str(err) for err in game.errors[:3]) if game.errors else ""
        raise ValueError("This PGN contains no legal moves." + (f" {details}" if details else ""))

    total_plies = len(moves)
    white_plies = sum(1 for item in moves if item["side"] == "white")
    black_plies = total_plies - white_plies
    start_color = "white" if start_board.turn == chess.WHITE else "black"
    # Count move numbers that the game actually covers, including a custom
    # FEN starting from a later move number or from Black to move.
    start_fullmove = max(1, start_board.fullmove_number)
    lead_plies = 0 if start_color == "white" else 1
    total_moves = (start_fullmove - 1) + (total_plies + lead_plies + 1) // 2
    terminals = [
        ("checkmate" if b.is_checkmate() else "stalemate" if b.is_stalemate() else "draw")
        if b.outcome(claim_draw=False) is not None else None
        for b in boards
    ]

    if progress:
        progress({
            "type": "start",
            "totalPlies": total_plies,
            "whitePlies": white_plies,
            "blackPlies": black_plies,
            "totalMoves": total_moves,
            "totalPositions": total_plies + 1,
            "depth": depth,
        })

    analyses: List[Optional[PositionEvidence]] = []
    failures: Dict[int, str] = {}
    for index, position_board in enumerate(boards):
        if cancel_event is not None and cancel_event.is_set():
            raise ReviewCancelled("Game review cancelled")
        try:
            evidence = _analyse_position(
                engine, position_board, depth, cancel_event=cancel_event,
            )
            analyses.append(evidence)
        except (ReviewCancelled, AnalysisCancelled):
            raise ReviewCancelled("Game review cancelled")
        except Exception as exc:
            analyses.append(None)
            failures[index] = str(exc)
        if progress:
            # Count completed plies, not full moves.  Position index k gives
            # both the before and after evidence for plies 1..k.
            progress({
                "type": "progress",
                "phase": "analysing",
                "position": index + 1,
                "totalPositions": total_plies + 1,
                "moveCurrent": min(total_plies, index),
                "moveTotal": total_plies,
            })

    def _previous_move_info(index: int) -> Tuple[Optional[str], Optional[bool]]:
        """UCI and capture flag of the move immediately before `index`."""
        if index <= 0:
            return None, None
        prev_item = moves[index - 1]
        prev_board = prev_item["board_before"]
        prev_move = prev_item["move"]
        prev_was_capture = bool(
            prev_board.is_capture(prev_move) or prev_board.is_en_passant(prev_move)
        )
        return prev_item["uci"], prev_was_capture

    def preliminary_records() -> List[MoveClassification]:
        records: List[MoveClassification] = []
        previous_loss: Optional[float] = None
        for i, item in enumerate(moves):
            before_ev = analyses[i]
            after_ev = analyses[i + 1]
            prev_uci, prev_was_capture = _previous_move_info(i)
            record = classify_move(
                board_before=item["board_before"], move=item["move"],
                played_uci=item["uci"], ply=i + 1, side=item["side"],
                move_number=item["move_number"], before=before_ev, after=after_ev,
                is_book=item["is_book"], book_info=item.get("book"),
                terminal_after=terminals[i + 1],
                previous_move_loss_win=previous_loss,
                previous_move_uci=prev_uci,
                previous_move_was_capture=prev_was_capture,
                analysis_depth=depth,
                verified=False,
            )
            records.append(record)
            previous_loss = _raw_loss(before_ev, after_ev, item["side"], terminals[i + 1])
        return records

    provisional = preliminary_records()
    candidate_moves = {i for i, record in enumerate(provisional) if record.needs_verification}
    # Candidate labels get a deeper look: Brilliant checks both sides of the
    # sacrifice at depth+4; Great/Miss and boundary moves check the position
    # before the move at depth+2.  Long games are capped to bound latency.
    verify_depth = min(99, depth + 2)
    brilliant_depth = min(99, depth + 4)
    priority = sorted(
        candidate_moves,
        key=lambda i: (0 if provisional[i].evidence.get("candidateLabel") == "Brilliant" else
                       1 if provisional[i].evidence.get("candidateLabel") in ("Great", "Miss") else 2, i),
    )[:MAX_VERIFY_CANDIDATES]
    candidate_moves = set(priority)
    verified_at_depth: Dict[int, int] = {}
    position_targets: Dict[int, int] = {}
    for i in priority:
        record = provisional[i]
        candidate = record.evidence.get("candidateLabel")
        if candidate == "Brilliant":
            target = brilliant_depth
            positions = {i, i + 1}
        else:
            target = verify_depth
            positions = {i}
        if target <= depth:
            for pos in positions:
                verified_at_depth.setdefault(pos, depth)
            continue
        for pos in positions:
            position_targets[pos] = max(position_targets.get(pos, 0), target)

    if position_targets:
        ordered = sorted(position_targets.keys())
        verify_total = len(ordered)
        if progress:
            # Verifying starts at 0.  Each count below is sent only after the
            # position is finished, so the count always shows real progress.
            progress({
                "type": "progress",
                "phase": "verifying",
                "position": 0,
                "totalPositions": verify_total,
                "moveCurrent": 0,
                "moveTotal": verify_total,
                "depth": verify_depth,
            })
        for done, index in enumerate(ordered):
            if cancel_event is not None and cancel_event.is_set():
                raise ReviewCancelled("Game review cancelled")
            target = position_targets[index]
            if terminals[index] is not None:
                verified_at_depth[index] = depth
            else:
                try:
                    analyses[index] = _analyse_position(
                        engine, boards[index], target, cancel_event=cancel_event,
                    )
                    verified_at_depth[index] = target
                except (ReviewCancelled, AnalysisCancelled):
                    raise ReviewCancelled("Game review cancelled")
                except Exception as exc:
                    # Keep the shallower evidence.  The candidate stays provisional
                    # instead of publishing an unverified contextual label.
                    failures[index] = str(exc)
            if progress:
                progress({
                    "type": "progress",
                    "phase": "verifying",
                    "position": done + 1,
                    "totalPositions": verify_total,
                    "moveCurrent": done + 1,
                    "moveTotal": verify_total,
                    "depth": target,
                })

    # Final pass uses the verified evidence and the final evaluation losses.
    # Verification of a neighbouring position can change a move's loss enough
    # to put it on a band boundary even when it was not a preliminary
    # candidate.  Such moves get the same deeper look before the final pass so
    # no move is left "provisional" only because its neighbour was verified.
    extra_verified: Dict[int, int] = {}
    attempted_late: set = set()
    late_failures: Dict[int, str] = {}

    def build_final_records() -> Tuple[List[MoveClassification], List[Optional[float]]]:
        final_losses: List[Optional[float]] = [
            _raw_loss(analyses[i], analyses[i + 1], item["side"], terminals[i + 1])
            for i, item in enumerate(moves)
        ]
        built: List[MoveClassification] = []
        previous_loss: Optional[float] = None
        for i, item in enumerate(moves):
            before_ev = analyses[i]
            after_ev = analyses[i + 1]
            candidate_label = provisional[i].evidence.get("candidateLabel")
            if i in extra_verified:
                is_verified = True
                record_depth = extra_verified[i]
            elif i not in candidate_moves:
                is_verified = False
                record_depth = depth
            elif candidate_label == "Brilliant":
                is_verified = i in verified_at_depth and (i + 1) in verified_at_depth
                record_depth = max(verified_at_depth.get(i, depth), verified_at_depth.get(i + 1, depth))
            else:
                is_verified = i in verified_at_depth
                record_depth = verified_at_depth.get(i, depth)
            prev_uci, prev_was_capture = _previous_move_info(i)
            record = classify_move(
                board_before=item["board_before"], move=item["move"],
                played_uci=item["uci"], ply=i + 1, side=item["side"],
                move_number=item["move_number"], before=before_ev, after=after_ev,
                is_book=item["is_book"], book_info=item.get("book"),
                terminal_after=terminals[i + 1],
                previous_move_loss_win=previous_loss,
                previous_move_uci=prev_uci,
                previous_move_was_capture=prev_was_capture,
                analysis_depth=record_depth,
                verified=is_verified,
            )
            if provisional[i].needs_verification and i not in candidate_moves and i not in extra_verified:
                # Cut by MAX_VERIFY_CANDIDATES: keep the label but record that
                # the deeper verification never ran.
                if record.evidence is not None:
                    record.evidence["verificationSkipped"] = "candidate limit"
            # If evidence was missing, keep the original failure visible.
            if before_ev is None or after_ev is None:
                record.status = "failed"
                record.label = None
                record.confidence = "low"
                record.explanation = "Stockfish analysis failed for this move. Retry failed moves to analyse it again."
            else:
                detail = late_failures.get(i) or failures.get(i) or failures.get(i + 1)
                if detail and not is_verified and (candidate_moves or i in late_failures):
                    if record.evidence is not None:
                        record.evidence["verificationFailure"] = detail
            built.append(record)
            previous_loss = final_losses[i]
        return built, final_losses

    records: List[MoveClassification] = []
    final_losses: List[Optional[float]] = []
    for _attempt in range(3):
        records, final_losses = build_final_records()
        late = [
            i for i, rec in enumerate(records)
            if rec.status == "provisional" and i not in candidate_moves
            and i not in extra_verified and i not in attempted_late
        ]
        if not late:
            break
        for i in late:
            attempted_late.add(i)
            if terminals[i] is not None:
                continue
            rec_label = records[i].label
            target = brilliant_depth if rec_label == "Brilliant" else verify_depth
            positions = (i, i + 1) if rec_label == "Brilliant" else (i,)
            try:
                refreshed = {}
                for pos in positions:
                    if terminals[pos] is not None:
                        refreshed[pos] = depth
                    else:
                        refreshed[pos] = target
                        analyses[pos] = _analyse_position(
                            engine, boards[pos], target, cancel_event=cancel_event,
                        )
                extra_verified[i] = target
            except (ReviewCancelled, AnalysisCancelled):
                raise ReviewCancelled("Game review cancelled")
            except Exception as exc:
                late_failures[i] = str(exc)

    # Best-move and threat arrows at the review depth (top 3 lines per position).
    arrows = _compute_arrows(engine, boards, analyses, terminals, depth, cancel_event)

    evals: List[Tuple[Optional[int], Optional[int]]] = []
    for index, evidence in enumerate(analyses):
        side_to_move = "white" if boards[index].turn == chess.WHITE else "black"
        if terminals[index] == "checkmate":
            white_won = side_to_move == "black"
            evals.append((None, 1 if white_won else -1))
        elif terminals[index] in ("stalemate", "draw"):
            evals.append((0, None))
        elif evidence is None:
            evals.append((None, None))
        elif side_to_move == "white":
            evals.append((evidence.cp, evidence.mate))
        else:
            evals.append((None if evidence.cp is None else -evidence.cp,
                          None if evidence.mate is None else -evidence.mate))
    accuracy = game_accuracy(evals, start_color)
    phase_middle, phase_end = division_from_boards(boards)
    phases = phase_accuracies(evals, start_color, phase_middle, phase_end)

    items: List[Dict[str, Any]] = []
    # Position 0 / starting position record.
    start_side = "white" if boards[0].turn == chess.WHITE else "black"
    start_eval = _white_eval_fields(analyses[0], start_side, terminals[0])
    items.append({
        "id": f"ply-0", "ply": 0, "moveNumber": 0, "side": None,
        "fen": boards[0].fen(), "san": "Starting position", "uci": None,
        "evaluation": start_eval["evaluation"],
        "whiteEvaluation": start_eval["whiteEvaluation"],
        "recommendedMove": analyses[0].best_move_san if analyses[0] else None,
        "bestLines": arrows[0]["bestLines"], "threat": arrows[0]["threat"],
        "label": None, "status": "start", "confidence": None,
        "explanation": "Starting position.", "analysisDepth": depth,
        "whiteEval": start_eval["whiteEval"], "whiteMate": start_eval["whiteMate"],
        "whiteExpectedScore": start_eval["whiteExpectedScore"],
        "whiteExpectedPoints": start_eval["whiteExpectedScore"],
        "expectedPointLoss": None,
    })

    for i, item in enumerate(moves):
        position_index = i + 1
        side_to_move_after = "white" if boards[position_index].turn == chess.WHITE else "black"
        eval_fields = _white_eval_fields(analyses[position_index], side_to_move_after, terminals[position_index])
        record = records[i]
        recommended = analyses[i].best_move_san if analyses[i] else None
        items.append({
            "id": f"ply-{i + 1}",
            "ply": i + 1,
            "moveNumber": item["move_number"],
            "side": item["side"],
            "uci": item["uci"],
            "san": item["san"],
            "fenBefore": boards[i].fen(),
            "fen": boards[position_index].fen(),
            "evaluation": eval_fields["evaluation"],
            "whiteEvaluation": eval_fields["whiteEvaluation"],
            "recommendedMove": recommended,
            "bestLines": arrows[position_index]["bestLines"],
            "threat": arrows[position_index]["threat"],
            "label": record.label,
            "status": record.status,
            "confidence": record.confidence,
            "explanation": record.explanation,
            "analysisDepth": record.analysis_depth,
            "moveAccuracy": accuracy.moves[i] if i < len(accuracy.moves) else None,
            "whiteEval": eval_fields["whiteEval"],
            "whiteMate": eval_fields["whiteMate"],
            "whiteExpectedScore": eval_fields["whiteExpectedScore"],
            "whiteExpectedPoints": eval_fields["whiteExpectedScore"],
            "expectedPointLoss": final_losses[i],
            "evidence": record.evidence,
            "evidenceBefore": analyses[i].to_dict() if analyses[i] else None,
            "evidenceAfter": analyses[position_index].to_dict() if analyses[position_index] else None,
        })

    # Attach deterministic brain output to each move item.  The frontend uses
    # these fields first and falls back to item.explanation if they are missing.
    for item in items:
        if not item.get("ply"):
            continue
        try:
            level = item.get("playerLevel") or "intermediate"
            fact = build_fact_sheet(item, level)
            brain = explain(fact)
            item["brainSummary"] = brain.get("summary")
            item["brainConcepts"] = brain.get("concepts")
            item["brainWhy"] = brain.get("why")
            item["brainBetterMove"] = brain.get("betterMove")
            item["brainConfidence"] = brain.get("confidence")
            item["brainVerified"] = brain.get("verified")
        except Exception:
            item["brainSummary"] = None
            item["brainConcepts"] = []
            item["brainWhy"] = None
            item["brainBetterMove"] = None
            item["brainConfidence"] = None
            item["brainVerified"] = None

    counts = count_classifications(items, white_plies, black_plies, start_color)
    failed_plies = [record.ply for record in records if record.label is None]
    payload = {
        "type": "final",
        "headers": headers,
        "startFen": start_fen,
        "startColor": start_color,
        "depth": depth,
        "verifiedDepth": verify_depth,
        "totalPlies": total_plies,
        "whitePlies": white_plies,
        "blackPlies": black_plies,
        "totalMoves": total_moves,
        "items": items,
        "accuracy": {
            "white": accuracy.white,
            "black": accuracy.black,
            "moves": accuracy.moves,
            "white_win_percent": accuracy.white_win_percent,
            "phases": phases,
        },
        "counts": counts,
        "integrity": {
            "valid": counts["valid"],
            "totalPlies": counts["totalPlies"],
            "whitePlies": counts["whitePlies"],
            "blackPlies": counts["blackPlies"],
            "whiteClassified": counts["whiteClassified"],
            "blackClassified": counts["blackClassified"],
            "totalClassified": counts["totalClassified"],
            "uniquePlyRecords": counts["uniquePlyRecords"],
            "duplicatePlies": counts["duplicates"],
            "unclassifiedPlies": failed_plies,
            "provisionalPlies": counts["provisional"],
            "failedPositions": failures,
            "complete": bool(
                counts["valid"] and not counts["provisional"] and not failures
            ),
        },
    }
    if progress:
        progress(payload)
    return payload
