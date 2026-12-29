"""Regression tests for piece identity, bishop square color, and blocked rays."""

import chess

from app.services import board_facts, coach_guard, fact_sheet


def test_bishop_square_color_labels():
    assert board_facts._square_color_name(chess.E3) == "dark"
    assert board_facts._square_color_name(chess.F1) == "light"
    assert board_facts._square_color_name(chess.C1) == "dark"
    assert board_facts._square_color_name(chess.C8) == "light"
    assert board_facts._square_color_name(chess.F8) == "dark"
    assert board_facts._bishop_color_label(chess.E3) == "dark-squared bishop"
    assert board_facts._bishop_color_label(chess.F1) == "light-squared bishop"


def test_blocked_ray_detects_pawn_blocking_light_squared_bishop():
    # Black light-squared bishop on h5 eyes White's king on e2 along h5-g4-f3-e2.
    before = chess.Board("4k3/8/8/7b/8/8/4KP2/8 w - - 0 1")
    move = chess.Move.from_uci("f2f3")
    after = before.copy()
    after.push(move)

    rays = board_facts._blocked_rays(before, after, chess.WHITE, move, chess.WHITE)
    assert len(rays) == 1
    ray = rays[0]
    assert ray["slider"]["piece"] == "bishop"
    assert ray["slider"]["square"] == "h5"
    assert ray["slider"]["color"] == "light"
    assert ray["target"]["piece"] == "king"
    assert ray["direction"] == "diagonal"
    assert "light-squared bishop on h5" in ray["text"]
    assert "knight" not in ray["text"]


def test_blocked_ray_ignores_knight():
    # Knight cannot be blocked even if a pawn moves near its attack square.
    before = chess.Board("4k3/8/8/7n/8/8/4KP2/8 w - - 0 1")
    move = chess.Move.from_uci("f2f3")
    after = before.copy()
    after.push(move)
    assert board_facts._blocked_rays(before, after, chess.WHITE, move, chess.WHITE) == []


def test_board_map_and_bishop_colors_include_both_sides():
    fen = "4k3/8/8/7b/8/4B3/4K3/8 w - - 0 1"
    bmap = fact_sheet._board_map(fen, "white")
    assert "dark-squared bishop e3" in bmap["you"]
    assert "light-squared bishop h5" in bmap["opponent"]

    bcolors = fact_sheet._bishop_colors(fen, "white")
    assert bcolors == {
        "you": {"light": [], "dark": ["e3"]},
        "opponent": {"light": ["h5"], "dark": []},
    }


def _sample_facts():
    fen_before = "4k3/8/8/7b/8/4B3/4KP2/8 w - - 0 1"
    board_after = chess.Board(fen_before)
    board_after.push(chess.Move.from_uci("f2f3"))
    return {
        "side": "white",
        "validPieces": sorted(fact_sheet._board_fingerprints([fen_before, board_after.fen()])),
        "fromSquare": "f2",
        "toSquare": "f3",
        "blockedRays": [
            "your pawn on f3 blocks the opponent's light-squared bishop on h5 from your king on e2 along the diagonal"
        ],
    }


def test_guard_rejects_impossible_knight_ray_and_blocking_claims():
    facts = _sample_facts()
    assert coach_guard.validate_coach_text(
        "Your pawn on f3 blocks the path of the knight.", facts
    ) == ""
    assert coach_guard.validate_coach_text(
        "The opponent's knight pins your bishop on e3.", facts
    ) == ""
    assert coach_guard.validate_coach_text(
        "The opponent's knight stands behind the king.", facts
    ) == ""


def test_guard_rejects_wrong_bishop_square_color():
    facts = _sample_facts()
    # e3 is a dark square, not light.
    assert coach_guard.validate_coach_text(
        "Your light-squared bishop on e3 controls the center.", facts
    ) == ""
    # White has no light-squared bishop at all.
    assert coach_guard.validate_coach_text(
        "Your light-squared bishop controls the diagonal.", facts
    ) == ""
    # Opponent only has a light-squared bishop on h5.
    assert coach_guard.validate_coach_text(
        "The opponent's dark-squared bishop eyes your king.", facts
    ) == ""


def test_guard_accepts_accurate_bishop_color_and_blocked_ray():
    facts = _sample_facts()
    text = (
        "Your pawn on f3 blocks the opponent's light-squared bishop on h5 "
        "from your king on e2."
    )
    assert coach_guard.validate_coach_text(text, facts) == text


def _full_pipeline_item(fen_before: str, uci: str, label: str = "Best"):
    board_before = chess.Board(fen_before)
    move = chess.Move.from_uci(uci)
    san = board_before.san(move)
    board_after = board_before.copy()
    board_after.push(move)
    return {
        "fenBefore": fen_before,
        "fen": board_after.fen(),
        "fenAfter": board_after.fen(),
        "uci": uci,
        "san": san,
        "side": "white" if board_before.turn == chess.WHITE else "black",
        "ply": 1,
        "label": label,
        "evidenceBefore": {"lines": [{"uci": uci, "pv": [uci], "score": {"cp": 50}}]},
        "evidenceAfter": {"lines": []},
    }


def test_pipeline_bishop_on_e3_dark_squared_and_strict_current_board():
    from app.services import chess_brain

    # White plays d2-e3 (dark-squared bishop from c1? No, Bd2-e3!).
    # Wait: c1 is dark (0,0=a1 dark, c1=2,0 dark), d2 is dark (3,1=4 dark), e3 is dark (4,2=6 dark)!
    item = _full_pipeline_item("4k3/8/8/8/8/8/3BK3/8 w - - 0 1", "d2e3", label="Good")
    fs = fact_sheet.build_fact_sheet(item, "intermediate")
    assert fs["bishopColors"]["you"]["dark"] == ["e3"]
    assert "dark-squared bishop e3" in fs["boardMap"]["you"]
    assert any(e == "bishop|e3|white" for e in fs["validPiecesAfter"])

    brain = chess_brain.explain(fs)
    assert "dark-squared bishop" in brain["why"].lower()
    assert "knight" not in brain["why"].lower()

    # Guard must reject present-tense stale square d2 (where the bishop moved from)
    assert coach_guard.validate_coach_text(
        "Your dark-squared bishop on d2 controls the diagonal.", fs
    ) == ""
    # Guard must reject calling e3 a knight or a light-squared bishop
    assert coach_guard.validate_coach_text(
        "Your knight on e3 controls the center.", fs
    ) == ""
    assert coach_guard.validate_coach_text(
        "Your light-squared bishop on e3 controls the center.", fs
    ) == ""


def test_pipeline_bishop_and_rook_behind_king_skewers():
    # 1) Diagonal skewer: White light-squared bishop moves g4-f5 checking Black king on e6,
    #    with Black rook on d7 behind it along f5-e6-d7? Check parity:
    #    f5=(5,4)=9 light, e6=(4,5)=9 light, d7=(3,6)=9 light!
    diag_item = _full_pipeline_item("8/3r4/4k3/8/6B1/8/8/4K3 w - - 0 1", "g4f5", label="Great")
    diag_fs = fact_sheet.build_fact_sheet(diag_item, "intermediate")
    assert any("bishop" in t.lower() and "behind" in t.lower() for t in diag_fs.get("motifsCreated") or [])
    assert coach_guard.validate_coach_text(
        "Your knight stands behind the king.", diag_fs
    ) == ""

    # 2) Straight file skewer: White rook moves a1-e1? Put rook on d1->e1 checking Black king e6 with rook e8 behind.
    file_item = _full_pipeline_item("4r3/8/4k3/8/8/8/8/3R2K1 w - - 0 1", "d1e1", label="Great")
    file_fs = fact_sheet.build_fact_sheet(file_item, "intermediate")
    assert any("rook" in t.lower() and "behind" in t.lower() for t in file_fs.get("motifsCreated") or [])


def test_pipeline_pawn_blocking_bishop_check():
    from app.services import chess_brain

    # White king e2 is in check from Black light-squared bishop on h5 (h5-g4-f3-e2).
    # White plays f2-f3 to block the check.
    item = _full_pipeline_item("4k3/8/8/7b/8/8/4KP2/8 w - - 0 1", "f2f3", label="Best")
    fs = fact_sheet.build_fact_sheet(item, "intermediate")
    assert fs["blockedRays"]
    assert "light-squared bishop on h5" in fs["blockedRays"][0]
    assert "light-squared bishop" in (fs.get("gradeVerdict") or {}).get("credit", "")

    brain = chess_brain.explain(fs)
    assert "light-squared bishop" in brain["why"].lower()
    assert "knight" not in brain["why"].lower()
    # Guard rejects calling the blocked piece a knight
    assert coach_guard.validate_coach_text(
        "Your pawn on f3 blocks the path of the knight.", fs
    ) == ""
    # Guard rejects claiming pawn is still on f2 in present tense
    assert coach_guard.validate_coach_text(
        "Your pawn on f2 blocks the opponent's light-squared bishop on h5.", fs
    ) == ""
    # Guard accepts accurate explanation
    good = "Your pawn on f3 blocks the opponent's light-squared bishop on h5 from your king on e2."
    assert coach_guard.validate_coach_text(good, fs) == good


def test_guard_checks_side_name_owners_and_slider_geometry():
    item = _full_pipeline_item("4k3/8/8/8/8/8/3BK3/8 w - - 0 1", "d2e3", label="Good")
    fs = fact_sheet.build_fact_sheet(item, "intermediate")

    # Wrong named owner ("Black's" when the bishop belongs to White).
    assert coach_guard.validate_coach_text(
        "Black's dark-squared bishop on e3 controls the center.", fs
    ) == ""
    assert coach_guard.validate_coach_text(
        "White's dark-squared bishop on e3 controls the center.", fs
    ) != ""

    # Impossible slider geometry.
    assert coach_guard.validate_coach_text(
        "Your bishop on e3 attacks along the file.", fs
    ) == ""
    assert coach_guard.validate_coach_text(
        "Your rook attacks along the diagonal.", fs
    ) == ""

    # Invented block claim when no blocked ray exists.
    assert coach_guard.validate_coach_text(
        "Your pawn blocks the bishop.", fs
    ) == ""


def test_prompt_keeps_exact_squares_and_bishop_color_in_tactic_facts():
    from app.services import chess_brain, llm_explainer

    item = _full_pipeline_item("4k3/8/8/7b/8/8/4KP2/8 w - - 0 1", "f2f3", label="Best")
    fs = fact_sheet.build_fact_sheet(item, "intermediate")
    brain = chess_brain.explain(fs)
    prompt = llm_explainer.build_prompt(fs, brain, "intermediate", deep=True)
    assert "light-squared bishop on h5" in prompt
    assert "Blocked attack line:" in prompt
    assert "Never swap bishop and knight" in prompt
