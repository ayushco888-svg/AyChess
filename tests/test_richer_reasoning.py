"""Regression tests for richer reasoning: move descriptions, evaluation
trend, king pressure, mobility/center facts, and stricter guard geometry."""

import chess

from app.services import board_facts, chess_brain, coach_guard, fact_sheet, llm_explainer


def _item(fen_before, uci, best_uci=None, reply_uci=None, label="Good"):
    board = chess.Board(fen_before)
    move = chess.Move.from_uci(uci)
    san = board.san(move)
    after = board.copy()
    after.push(move)
    best_uci = best_uci or uci
    return {
        "ply": 1,
        "side": "white" if board.turn == chess.WHITE else "black",
        "san": san,
        "uci": uci,
        "fenBefore": fen_before,
        "fen": after.fen(),
        "label": label,
        "recommendedMove": board.san(chess.Move.from_uci(best_uci)),
        "evidence": {
            "bestMoveUci": best_uci,
            "playedBestMove": uci == best_uci,
            "evaluation": {
                "winPercentBefore": 62.0,
                "winPercentAfter": 61.0,
                "winPercentLoss": 1.0,
                "centipawnLoss": 10,
            },
            "verified": True,
        },
        "evidenceBefore": {"lines": [{"uci": uci, "pv": [uci]}]},
        "evidenceAfter": {"lines": [{"uci": reply_uci}] if reply_uci else []},
    }


def test_won_material_uses_net_gain_for_defended_capture():
    # White pawn e4 takes a black bishop on d5 defended by a black pawn c6.
    # Net gain is two points (bishop for pawn), so it counts as winning material.
    result = board_facts.analyze(
        "4k3/8/2p5/3b4/4P3/8/8/4K3 w - - 0 1", "e4d5", move_number=20
    )
    assert result["available"]
    assert result["wonMaterial"] is True


def test_pawn_cannot_win_material_when_recaptured_by_cheaper_piece():
    # White knight takes a defended pawn: the pawn recaptures the knight.
    result = board_facts.analyze(
        "4k3/8/3p4/4N3/8/8/8/4K3 w - - 0 1", "e5d7", move_number=20
    )
    assert result["available"]
    assert result["wonMaterial"] is False


def test_activity_reports_mobility_and_center_control():
    board = chess.Board("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1")
    act = board_facts._activity(board, chess.BLACK)
    assert act["mobility"] > 0
    assert 0 <= act["centerControl"] <= 4


def test_move_summary_describes_best_and_reply():
    item = _item(
        "4k3/8/8/7b/8/8/4KP2/8 w - - 0 1", "f2f3", best_uci="f2f3", label="Best"
    )
    fs = fact_sheet.build_fact_sheet(item, "intermediate")
    assert fs["bestMoveDescription"].startswith("f3")
    assert "pawn" in fs["bestMoveDescription"]


def test_eval_words_and_king_facts_land_in_fact_sheet():
    item = _item(
        "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1", "d1d8", best_uci="d1d8", label="Best"
    )
    fs = fact_sheet.build_fact_sheet(item, "intermediate")
    assert fs["evalBeforeWord"] == "better"
    assert fs["evalAfterWord"] == "better"
    assert isinstance(fs["opponentKingAttackers"], int)
    assert isinstance(fs["ownKingShield"], int)


def test_local_prompt_is_deep_and_contains_new_facts():
    item = _item(
        "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1", "d1d8", best_uci="d1d8", label="Best"
    )
    fs = fact_sheet.build_fact_sheet(item, "intermediate")
    prompt = llm_explainer.build_prompt(fs, {"why": "draft"}, "intermediate", deep=True)
    assert "Two to five sentences" in prompt
    assert "Evaluation trend for the player" in prompt
    assert "Game phase:" in prompt
    assert "compare it with the played move" in prompt


def test_guard_rejects_wrong_piece_target_geometry_and_accepts_right():
    item = _item(
        "4k3/8/8/8/8/8/3BK3/8 w - - 0 1", "d2e3", label="Good"
    )
    fs = fact_sheet.build_fact_sheet(item, "intermediate")
    # e3 is the bishop's square; c6 is not on its diagonal (c5 is).
    assert coach_guard.validate_coach_text(
        "Your dark-squared bishop on e3 attacks the square c6.", fs
    ) == ""
    # c5 is on the e3 bishop's diagonal, so the geometry is fine.
    assert coach_guard.validate_coach_text(
        "Your dark-squared bishop on e3 attacks the square c5.", fs
    ) != ""
    # A rook standing on e3 would be the wrong piece there.
    assert coach_guard.validate_coach_text(
        "Your rook on e3 attacks the bishop on c5.", fs
    ) == ""


def test_guard_rejects_claim_of_off_diagonal_bishop_target():
    # Bishop on c1 can only reach d2/e3/f4/g5/h6 along its diagonal.
    fs = {
        "side": "white",
        "validPiecesAfter": [
            "bishop|c1|white", "knight|f5|black", "knight|f4|black",
            "knight|h6|black", "king|e1|white", "king|e8|black"
        ],
        "validPieces": [
            "bishop|c1|white", "knight|f5|black", "knight|f4|black",
            "knight|h6|black", "king|e1|white", "king|e8|black"
        ],
    }
    # f5 is not on the c1 bishop's diagonal.
    assert coach_guard.validate_coach_text(
        "Your bishop on c1 attacks the knight on f5.", fs
    ) == ""
    # f4 IS on the c1 bishop's diagonal, so the geometry passes.
    assert coach_guard.validate_coach_text(
        "Your bishop on c1 attacks the square f4.", fs
    ) != ""
    # Real diagonal target (h6, with a piece on it) accepted.
    assert coach_guard.validate_coach_text(
        "Your bishop on c1 attacks the knight on h6.", fs
    ) != ""


def test_guard_owner_check_uses_current_board():
    fs = {
        "side": "white",
        "validPiecesAfter": ["king|g1|white", "knight|f3|white", "king|e8|black"],
        "validPieces": ["king|g1|white", "knight|f3|white", "queen|d1|white", "king|e8|black"],
    }
    # The white queen is gone from the current board, so a present-tense claim
    # about "your queen" is rejected even though it existed earlier.
    assert coach_guard.validate_coach_text(
        "Your queen is very active here.", fs
    ) == ""
    assert coach_guard.validate_coach_text(
        "Your knight is very active here.", fs
    ) != ""


def test_brain_mentions_outpost_on_good_move():
    fs = {
        "label": "Best",
        "ply": 1,
        "san": "Nf3",
        "movedPiece": "knight",
        "toSquare": "f3",
        "movedDevelops": True,
        "outposts": ["f3"],
        "playerLevel": "intermediate",
        "confidence": "high",
        "verified": True,
    }
    out = chess_brain.explain(fs)
    assert "outpost" in out["why"].lower()
